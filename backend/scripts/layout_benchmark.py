"""Build verified position-repair cases and evaluate a repair strategy offline."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from statistics import median
from time import monotonic

from app.pipeline.layout_checks import Defect
from app.pipeline.layout_patch import LayoutPatch, apply_layout_patch, editable_positions, layout_patch_improves
from app.pipeline.spec_compiler import compile_spec
from app.pipeline.telemetry import call_history
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes._layout_patch import layout_patch_messages, try_layout_patch
from app.workflow.nodes.layout_check import _measure
from app.workflow.types import NodeContext
from scripts.replay_layout_patches import BACKEND, load_cases

ARCHIVE_FAMILIES = {
    "001a7ad1730e": "electromagnetism",
    "2a25da0164d4": "signals",
    "bad5e75b65b7": "signals",
    "492e8ddba372": "series",
    "5d4de8f84e32": "vectors",
    "8933f90574f1": "finance",
    "e783e49b82c8": "mechanics",
}
VARIANTS = ("overlap", "off-frame", "combined")


def clean_spec(lesson: list[str], index: int) -> SceneSpecV2:
    _, _, title, label, tex, takeaway = lesson
    mirror = -1 if index % 2 else 1
    spread = round(3.2 + (index % 4) * 0.25, 2)
    headroom = round(0.6 + (index % 3) * 0.3, 2)
    bottom = round(-1.45 - (index % 5) * 0.13, 2)
    return SceneSpecV2.model_validate({
        "title": title,
        "beats": [{
            "description": "Introduce the quantity, then reveal the relationship and takeaway.",
            "actions": [
                {"op": "add_text", "id": "quantity", "text": label, "at": [spread * mirror, headroom]},
                {"op": "add_equation", "id": "equation", "tex": tex, "at": [-spread * mirror, 0.2]},
                {"op": "add_text", "id": "takeaway", "text": takeaway, "at": [0, bottom]},
            ],
        }],
    })


def perturb(clean: SceneSpecV2, variant: str) -> tuple[SceneSpecV2, LayoutPatch]:
    broken = clean.model_copy(deep=True)
    quantity, equation, takeaway = broken.beats[0].actions
    changes = {
        "overlap": [(quantity, takeaway.at)],
        "off-frame": [(takeaway, [0, -3.15])],
        "combined": [(quantity, takeaway.at), (equation, [0, -3.15])],
    }[variant]
    edits = []
    for action, position in changes:
        edits.append({"id": action.id, "at": action.at})
        action.at = list(position)
    return broken, LayoutPatch.model_validate({"edits": edits})


async def probe(spec: SceneSpecV2, mode: str, duration: float | None) -> list[Defect]:
    code = compile_spec(spec, duration, mode="v1_tags" if mode == "v1" else "v2")
    return await _measure(code, spec, NodeContext(graph_node_id="benchmark", visit=1))


def probe_failed(defects: list[Defect]) -> bool:
    return any(defect.check == "coverage" and not defect.object_ids for defect in defects)


def make_case(
    case_id: str, family: str, split: str, source: str, variant: str, mode: str,
    duration: float | None, spec: SceneSpecV2, defects: list[Defect],
) -> dict:
    return {
        "id": case_id, "family": family, "split": split, "source": source, "variant": variant,
        "mode": mode, "duration_s": duration,
        "scene": spec.model_dump(by_alias=True, exclude_none=True),
        "evidence": [defect.model_dump(exclude_none=True) for defect in defects],
        "blocking": sum(defect.severity == "blocking" for defect in defects),
        "editable_ids": sorted(editable_positions(spec, defects)),
    }


async def author_cases(lesson: list[str], index: int) -> list[tuple[dict, LayoutPatch]]:
    family, split, *_ = lesson
    clean = clean_spec(lesson, index)
    clean_defects = await probe(clean, "v2", None)
    if any(defect.severity == "blocking" for defect in clean_defects):
        raise ValueError(f"authored clean seed {index} has blocking defects: {clean_defects}")
    prefix = f"authored-{index:02}"
    output = [(make_case(f"{prefix}-clean", family, split, "synthetic", "clean", "v2",
                         None, clean, clean_defects), LayoutPatch(edits=[]))]
    for variant in VARIANTS:
        broken, gold = perturb(clean, variant)
        defects = await probe(broken, "v2", None)
        if probe_failed(defects) or not layout_patch_improves(defects, clean_defects):
            raise ValueError(f"{prefix}-{variant} did not produce a verifiable layout defect")
        if apply_layout_patch(broken, defects, gold) != clean:
            raise ValueError(f"{prefix}-{variant} did not reconstruct the measured clean seed")
        output.append((make_case(f"{prefix}-{variant}", family, split, "synthetic", variant, "v2",
                                 None, broken, defects), gold))
    return output


async def archive_case(row, media: Path) -> dict:
    case_id = f"archive-{row['scene_id']}-{row['run_id']}"
    family = ARCHIVE_FAMILIES[row["project_id"]]
    spec_path = (media / (row["spec_path"] or "")).resolve()
    if not spec_path.is_relative_to(media):
        raise ValueError(f"{case_id}: spec path outside media")
    spec = SceneSpecV2.model_validate_json(spec_path.read_text(encoding="utf-8"))
    duration = row["duration_s"]
    defects = await probe(spec, "v1", duration)
    if probe_failed(defects):
        raise ValueError(f"{case_id}: probe failed")
    return make_case(case_id, family, "test", "archive", "original", "v1", duration, spec, defects)


def supervision(case: dict, gold: LayoutPatch) -> dict:
    spec = SceneSpecV2.model_validate(case["scene"])
    defects = [Defect.model_validate(item) for item in case["evidence"]]
    messages = layout_patch_messages(spec, defects, editable_positions(spec, defects))
    roles = {"system": "system", "human": "user"}
    return {"messages": [
        *({"role": roles[role], "content": content} for role, content in messages),
        {"role": "assistant", "content": gold.model_dump_json()},
    ]}


def write_jsonl(path: Path, rows: Iterable[dict]) -> None:
    payload = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(path)


async def build(args: argparse.Namespace) -> None:
    lessons = json.loads(args.lessons.read_text(encoding="utf-8"))
    family_splits = {family: "test" for family in ARCHIVE_FAMILIES.values()} if not args.synthetic_only else {}
    for family, split, *_ in lessons:
        if split not in {"train", "validation", "test"} or family_splits.setdefault(family, split) != split:
            raise ValueError(f"conflicting split for {family}")
    rows = [] if args.synthetic_only else load_cases(args.db, None)
    media = args.media.resolve()
    limit = asyncio.Semaphore(args.jobs)

    async def bounded(fn, *inputs):
        async with limit:
            return await fn(*inputs)

    authored = await asyncio.gather(*(bounded(author_cases, lesson, i) for i, lesson in enumerate(lessons, 1)))
    archived = await asyncio.gather(*(
        bounded(archive_case, row, media) for row in rows if row["project_id"] in ARCHIVE_FAMILIES
    ), return_exceptions=True)
    pairs = [pair for group in authored for pair in group]
    cases = [case for case, _ in pairs] + [case for case in archived if isinstance(case, dict)]
    failures = [str(result) for result in archived if isinstance(result, Exception)]
    args.out.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.out / "cases.jsonl", cases)
    training = [supervision(case, gold) for case, gold in pairs if case["split"] == "train" and case["editable_ids"]]
    write_jsonl(args.out / "train.jsonl", training)
    write_jsonl(args.out / "references.jsonl", (
        {"id": case["id"], "split": case["split"], "patch": gold.model_dump(mode="json")}
        for case, gold in pairs
    ))
    counts = Counter(f"{case['split']}/{case['source']}" for case in cases)
    manifest = {
        "schema_version": 1, "cases": dict(counts), "training_records": len(training),
        "family_splits": family_splits, "archive_errors": failures,
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


def compact_evidence(case: dict, limit: int) -> list[Defect]:
    """Keep one blocking observation per editable conflict for model input."""
    eligible = set(case["editable_ids"])
    conflicts: dict[tuple, Defect] = {}
    for item in case["evidence"]:
        defect = Defect.model_validate(item)
        if defect.severity != "blocking" or not eligible.intersection(defect.object_ids):
            continue
        key = defect.check, tuple(sorted(defect.object_ids))
        conflicts.setdefault(key, defect)
    return list(conflicts.values())[:limit]


async def evaluate(args: argparse.Namespace) -> None:
    cases = [json.loads(line) for line in args.cases.read_text(encoding="utf-8").splitlines() if line]
    selected = [case for case in cases if case["split"] == args.split]
    if not selected:
        raise ValueError(f"no cases for {args.split}")
    limit = asyncio.Semaphore(args.jobs)
    request_lock = asyncio.Lock()
    next_request = monotonic()

    async def evaluate_case(case):
        nonlocal next_request
        async with limit:
            spec = SceneSpecV2.model_validate(case["scene"])
            state = {"layout_defects": case["evidence"], "audio_duration": case["duration_s"],
                     "spec_mode": case["mode"]}
            ctx = NodeContext(graph_node_id="benchmark", visit=1, project_id=case["id"])
            prompt_defects = compact_evidence(case, args.max_evidence) if args.max_evidence else None
            if args.strategy == "patch_model" and case["editable_ids"]:
                async with request_lock:
                    await asyncio.sleep(max(0, next_request - monotonic()))
                    next_request = monotonic() + args.request_interval
            started = monotonic()
            result = await try_layout_patch(
                spec, state, ctx, case["mode"], args.strategy,
                prompt_defects=prompt_defects, request_retries=args.request_retries,
            )
            calls = [call for call in call_history() if call["project_id"] == case["id"]]
            return {
                "id": case["id"], "family": case["family"], "source": case["source"],
                "variant": case["variant"], "before_blocking": case["blocking"],
                "eligible": bool(case["editable_ids"]), "status": result["layout_patch_result"],
                "seconds": round(monotonic() - started, 3), **result.get("layout_patch_metrics", {}),
                **({"model_call": {key: calls[-1][key] for key in (
                    "model", "reported_model", "tokens_in", "tokens_out", "latency_ms",
                )}} if calls else {}),
            }

    tasks = [asyncio.create_task(evaluate_case(case)) for case in selected]
    rows = []
    for completed in asyncio.as_completed(tasks):
        row = await completed
        rows.append(row)
        print(json.dumps(row), flush=True)
    counts = Counter((row["source"], row["status"]) for row in rows)
    summary = {
        "split": args.split, "strategy": args.strategy, "n": len(rows),
        "blocked": sum(row["before_blocking"] > 0 for row in rows),
        "eligible": sum(row["eligible"] for row in rows),
        "fully_repaired": sum(row["status"] == "accepted" and row["after_blocking"] == 0 for row in rows),
        "results": {f"{source}/{status}": n for (source, status), n in sorted(counts.items())},
    }
    print(json.dumps(summary), file=sys.stderr)


def compare(baseline_path: Path, candidate_path: Path) -> dict:
    def indexed(path: Path) -> dict:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
        by_id = {row["id"]: row for row in rows}
        if len(by_id) != len(rows):
            raise ValueError(f"duplicate case IDs in {path}")
        return by_id

    def full(row: dict) -> bool:
        return row["status"] == "accepted" and row.get("after_blocking") == 0

    baseline, candidate = indexed(baseline_path), indexed(candidate_path)
    if not baseline or baseline.keys() != candidate.keys():
        raise ValueError("the two runs must cover the same nonempty set of case IDs")
    groups: dict[str, Counter] = {}
    statuses: dict[str, Counter] = {}
    for case_id, old in baseline.items():
        new = candidate[case_id]
        if any(old[key] != new[key] for key in ("source", "family", "variant", "before_blocking", "eligible")):
            raise ValueError(f"mismatched case metadata: {case_id}")
        source = old["source"]
        stats = groups.setdefault(source, Counter())
        if old["before_blocking"] == 0:
            stats["clean"] += 1
            stats["clean_candidate_skipped"] += new["status"] in {"ineligible", "abstained"}
            continue
        stats["blocked"] += 1
        stats["baseline_full"] += full(old)
        stats["candidate_full"] += full(new)
        stats["both_full"] += full(old) and full(new)
        stats["baseline_only_full"] += full(old) and not full(new)
        stats["candidate_only_full"] += full(new) and not full(old)
        stats["candidate_partial"] += new["status"] == "accepted" and not full(new)
        statuses.setdefault(source, Counter())[new["status"]] += 1

    calls = [row["model_call"] for row in candidate.values() if row.get("model_call")]
    usage = [call for call in calls if call["tokens_in"] is not None and call["tokens_out"] is not None]
    return {
        "cases": len(candidate), "by_source": groups, "candidate_outcomes_on_blocked_cases": statuses,
        "model_calls": len(calls),
        "reported_models": sorted({call["reported_model"] for call in calls if call.get("reported_model")}),
        "usage_reported_calls": len(usage),
        "input_tokens": sum(call["tokens_in"] for call in usage) if usage else None,
        "output_tokens": sum(call["tokens_out"] for call in usage) if usage else None,
        "median_model_latency_ms": median(call["latency_ms"] for call in calls) if calls else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    builder = commands.add_parser("build")
    builder.add_argument("--out", type=Path, required=True)
    builder.add_argument("--db", type=Path, default=BACKEND / "animind.db")
    builder.add_argument("--media", type=Path, default=BACKEND / "media")
    builder.add_argument("--lessons", type=Path, default=BACKEND / "benchmarks/layout_lessons.json")
    builder.add_argument("--synthetic-only", action="store_true")
    builder.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
    evaluator = commands.add_parser("evaluate")
    evaluator.add_argument("--cases", type=Path, required=True)
    evaluator.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    evaluator.add_argument("--split", choices=["train", "validation", "test"], default="test")
    evaluator.add_argument("--max-evidence", type=int, default=0, metavar="N",
                           help="cap distinct blocking conflicts sent to the model; 0 sends all evidence")
    evaluator.add_argument("--request-interval", type=float, default=0, metavar="SECONDS")
    evaluator.add_argument("--request-retries", type=int, default=0, choices=range(4))
    evaluator.add_argument("--strategy", choices=["suggestions_first", "patch_model"], default="suggestions_first")
    comparator = commands.add_parser("compare")
    comparator.add_argument("--baseline", type=Path, required=True)
    comparator.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "compare":
        print(json.dumps(compare(args.baseline, args.candidate), indent=2))
        return
    if args.command == "evaluate" and (args.max_evidence < 0 or args.request_interval < 0):
        parser.error("evidence cap and request interval must be nonnegative")
    asyncio.run(build(args) if args.command == "build" else evaluate(args))


if __name__ == "__main__":
    main()
