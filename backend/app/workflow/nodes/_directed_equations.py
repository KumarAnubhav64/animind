"""Compile and verify a Director's equation shots before scene rendering."""

import logging
from pathlib import Path
from tempfile import TemporaryDirectory

from app.pipeline.geometry_probe import ProbeError, probe_scene
from app.pipeline.kits.draft import KitDraft
from app.pipeline.layout_checks import check_layout, relations_from_spec
from app.pipeline.pacing import pace_spec
from app.pipeline.spec_compiler import compile_spec
from app.pipeline.treatment import generate_treatment
from app.workflow.types import NodeContext

logger = logging.getLogger(__name__)


async def compile_directed_equations(state: dict, ctx: NodeContext) -> dict | None:
    shots = state.get("equation_shots")
    if not shots:
        return None
    duration = state.get("audio_duration")
    cues = state.get("narration_cues") or []
    title = state.get("title") or "Worked example"
    cue_order = list(range(1, len(shots) + 1)) if len(cues) == len(shots) else None
    try:
        draft = KitDraft(kit="equations", slots={"shots": shots}, cue_order=cue_order)
        spec = pace_spec(draft.to_spec(title, duration), cues, duration)
        if issues := spec.validate_ids():
            raise ValueError("; ".join(issues))
        code = compile_spec(spec, duration, "v2")
        if ctx.workdir is not None:
            probe = await probe_scene(code, ctx.workdir / "runs" / f"{ctx.graph_node_id}-{ctx.visit}-framing")
        else:
            with TemporaryDirectory(prefix="animind-equations-") as directory:
                probe = await probe_scene(code, Path(directory))
        defects = check_layout(probe, relations_from_spec(spec))
        if blockers := [defect.detail for defect in defects if defect.severity == "blocking"]:
            raise ValueError("; ".join(blockers))
    except (ValueError, OSError, ProbeError) as error:
        logger.warning("Director equations for scene %s fell back to spec coding: %s",
                       state.get("scene_id"), str(error)[:500])
        return None

    spec_json = spec.dump_clean_json()
    treatment = generate_treatment(title, state.get("narration") or "",
                                   state.get("visual_description") or "", spec_json, duration)
    return {
        "spec_json": spec_json, "code": code, "spec_path": True, "spec_mode": "v2",
        "spec_failed": False, "status": "rendering", "attempts": 1, "treatment_md": treatment,
    }
