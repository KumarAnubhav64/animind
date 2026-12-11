"""Deterministic final render candidate for the Kits studio."""
from app.pipeline.safe_kit import build_safe_kit_spec
from app.pipeline.pacing import pace_spec
from app.pipeline.spec_compiler import compile_spec
from app.pipeline.treatment import generate_treatment
from app.workflow.nodes._scene_common import code_artifacts, write_run_file
from app.workflow.registry import register
from app.workflow.types import NodeContext, NodeType


@register
class SafeKitNode(NodeType):
    type = "safe_kit"
    label = "Safe Kit"
    category = "Scene"
    scope = "scene"
    legacy_name = "fallback_codegen"
    agent_label = "Safe Kit"
    requires = ("narration",)
    produces = ("spec_json", "code", "fell_back")
    branches = ("next", "failed")

    async def run(self, state: dict, params: dict, ctx: NodeContext) -> dict:
        if state.get("safe_kit"):
            return {"safe_kit_exhausted": True}
        title = state.get("title") or ""
        narration = state.get("narration") or ""
        visual = state.get("visual_description") or ""
        duration = state.get("audio_duration")
        spec = build_safe_kit_spec(title, narration, visual)
        spec = pace_spec(spec, state.get("narration_cues", []), duration)
        spec_json = spec.dump_clean_json()
        return {
            "spec_json": spec_json, "code": compile_spec(spec, duration, mode="v2"),
            "treatment_md": generate_treatment(title, narration, visual, spec_json, duration),
            "spec_path": True, "spec_mode": "v2", "safe_kit": True, "fell_back": True,
            "layout_defects": [], "qa_failures": [], "best_spec_json": None,
            "best_layout_score": None, "best_layout_defects": [],
            "best_video_path": None, "best_qa_score": None,
        }

    def choose_branch(self, merged: dict, params: dict, ctx: NodeContext) -> str:
        return "failed" if merged.get("safe_kit_exhausted") else "next"

    def artifacts(self, merged: dict, ctx: NodeContext) -> dict[str, str]:
        if merged.get("safe_kit_exhausted"):
            return {}
        out = code_artifacts(merged, ctx)
        spec = write_run_file(ctx, ".spec.json", merged.get("spec_json"))
        if spec:
            out["spec"] = spec
        return out
