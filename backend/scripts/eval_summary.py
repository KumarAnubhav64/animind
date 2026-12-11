"""Summarise evaluation CSVs as one markdown table.

    python scripts/eval_summary.py --label "Direct code" a.csv --label "Default" b.csv
"""
from __future__ import annotations

import argparse
import csv
from itertools import combinations
import json
import math
import statistics
import sys

HEADER = [
    "Workflow", "Topics", "Scenes", "Scene pass rate", "Produced-video rate",
    "Mean renders/scene", "Mean final blocking defects/scene", "Mean final warnings/scene",
    "Mean vision-check fails/scene", "Mean seconds/scene",
    "Fallback rate", "Mean unlabelled objects/scene", "Layout similarity", "Mean repairs/scene",
]


def _nums(rows: list[dict], col: str) -> list[float]:
    out = []
    for r in rows:
        try:
            out.append(float(r.get(col, "")))
        except (TypeError, ValueError):
            continue
    return out


def _mean(values: list[float], fmt: str) -> str:
    return format(statistics.fmean(values), fmt) if values else "n/a"


def _rate(rows: list[dict], col: str) -> str:
    if not rows:
        return "n/a"
    return f"{sum(1 for r in rows if (r.get(col) or '').lower() == 'true') / len(rows):.0%}"


def _fallback_rate(scenes: list[dict]) -> str:
    flagged = sum(
        any(value > 0 for column in ("fallback_visits", "safe_kit_visits") for value in _nums([row], column))
        or (row.get("spec_failed") or "").lower() == "true"
        for row in scenes
    )
    return f"{flagged / len(scenes):.0%}" if scenes else "n/a"


def _similarity(scenes: list[dict]) -> str:
    normalised = []
    for row in scenes:
        if (row.get("produced_video") or "").lower() != "true":
            continue
        try:
            vector = [float(value) for value in json.loads(row.get("occupancy") or "[]")]
        except (TypeError, ValueError):
            continue
        if len(vector) != 12 or not all(math.isfinite(value) for value in vector):
            continue
        length = math.hypot(*vector)
        normalised.append([value / length for value in vector] if length else vector)
    return _mean([sum(a * b for a, b in zip(left, right))
                  for left, right in combinations(normalised, 2)], ".2f")


def summarize(label: str, path: str) -> list[str]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    scenes = [r for r in rows if (r.get("scene_idx") or "") != ""]
    topics = {r.get("topic", "") for r in rows}
    return [
        label, str(len(topics)), str(len(scenes)),
        _rate(scenes, "scene_pass"), _rate(scenes, "produced_video"),
        _mean(_nums(scenes, "render_visits"), ".2f"),
        _mean(_nums(scenes, "final_blocking_defects"), ".2f"),
        _mean(_nums(scenes, "final_warnings"), ".2f"),
        _mean(_nums(scenes, "vision_check_fails"), ".2f"),
        _mean(_nums(scenes, "seconds_total"), ".1f"),
        _fallback_rate(scenes), _mean(_nums(scenes, "unlabelled_objects"), ".2f"),
        _similarity(scenes), _mean(_nums(scenes, "spec_repairs"), ".2f"),
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--label", nargs=2, action="append", metavar=("LABEL", "CSV"), required=True,
                   help="a label followed by its CSV; repeat per workflow")
    args = p.parse_args(argv)
    lines = ["| " + " | ".join(HEADER) + " |", "|" + "|".join(["---"] * len(HEADER)) + "|"]
    for label, path in args.label:
        lines.append("| " + " | ".join(summarize(label, path)) + " |")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
