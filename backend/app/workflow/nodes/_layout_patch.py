"""Run a bounded layout patch experiment using the scene's existing geometry checks."""

from __future__ import annotations

import json
from time import monotonic

from langchain_openai import ChatOpenAI

from app.config import get_settings
from app.pipeline.layout_checks import Defect
from app.pipeline.layout_patch import (
    LayoutPatch, apply_layout_patch, editable_positions, layout_patch_improves, suggested_layout_patch,
)
from app.pipeline.spec_compiler import compile_spec
from app.pipeline.telemetry import record
from app.schemas.spec import SceneSpecV2
from app.workflow.nodes.layout_check import _measure, _tagged_v1
from app.workflow.types import NodeContext

LAYOUT_PATCH_PROMPT = """Fix measured overlap or out-of-frame issues in an educational animation.
Change only positions of eligible object IDs. Use Manim coordinates, preserve spatial relationships,
and return only JSON in the form {"edits":[{"id":"object_id","at":[0.0,0.0]}]}.
An empty edits list abstains. Use at most eight edits, each for a different object."""


def layout_patch_messages(spec: SceneSpecV2, defects: list[Defect], positions: dict) -> list[tuple[str, str]]:
    request = {
        "editable_ids": sorted(positions),
        "scene": spec.model_dump(by_alias=True, exclude_none=True),
        "evidence": [defect.model_dump(exclude_none=True) for defect in defects],
    }
    return [("system", LAYOUT_PATCH_PROMPT), ("human", json.dumps(request, ensure_ascii=False))]


async def request_layout_patch(
    spec: SceneSpecV2, defects: list[Defect], positions: dict, project_id: str | None,
    *, request_retries: int = 0,
) -> LayoutPatch:
    settings = get_settings()
    if not settings.layout_patch_model or not settings.layout_patch_base_url:
        raise ValueError("layout patch endpoint and model are required")
    client = ChatOpenAI(
        model=settings.layout_patch_model,
        base_url=settings.layout_patch_base_url,
        api_key=settings.layout_patch_api_key or "unused",
        temperature=0,
        reasoning_effort=settings.layout_patch_reasoning_effort,
        max_tokens=1024,
        max_retries=request_retries,
        timeout=60,
    )
    started = monotonic()
    reply = await client.with_structured_output(LayoutPatch, method="json_mode", include_raw=True).ainvoke(
        layout_patch_messages(spec, defects, positions),
    )
    record(model=settings.layout_patch_model, result=reply["raw"],
           latency_ms=int((monotonic() - started) * 1000), project_id=project_id, note="layout patch")
    if reply["parsing_error"]:
        raise ValueError("layout patch model returned invalid output")
    return reply["parsed"]


async def try_layout_patch(
    current: SceneSpecV2, state: dict, ctx: NodeContext, mode: str, strategy: str,
    *, prompt_defects: list[Defect] | None = None, request_retries: int = 0,
) -> dict:
    try:
        before = [Defect.model_validate(defect) for defect in state["layout_defects"]]
        positions = editable_positions(current, before)
        if not positions:
            return {"layout_patch_result": "ineligible"}
        if strategy == "patch_model":
            request_options = {"request_retries": request_retries} if request_retries else {}
            patch = await request_layout_patch(
                current, before if prompt_defects is None else prompt_defects, positions,
                state.get("project_id") or ctx.project_id, **request_options,
            )
        else:
            patch = suggested_layout_patch(before, set(positions))
        if not patch.edits:
            return {"layout_patch_result": "abstained"}
        candidate = apply_layout_patch(current, before, patch)
        code = compile_spec(candidate, state.get("audio_duration"), mode=mode)
    except (TypeError, ValueError):
        return {"layout_patch_result": "invalid"}
    except Exception as exc:
        if getattr(exc, "code", None) == "json_validate_failed":
            return {"layout_patch_result": "invalid"}
        status = getattr(exc, "status_code", None)
        metrics = {"api_status": status} if isinstance(status, int) else {}
        return {"layout_patch_result": "model_error", "layout_patch_metrics": metrics}

    after = await _measure(
        _tagged_v1(code, candidate, state), candidate, ctx,
        check_unlabelled=state.get("layout_check_unlabelled", False),
    )
    metrics = {"after_blocking": sum(defect.severity == "blocking" for defect in after)}
    if not layout_patch_improves(before, after):
        return {"layout_patch_result": "geometry_rejected", "layout_patch_metrics": metrics}
    return {
        "layout_patch_result": "accepted", "layout_patch_metrics": metrics,
        "spec_json": candidate.dump_clean_json(), "code": code,
    }
