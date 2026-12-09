"""Keep the lowest-scoring layout and render candidates for a scene."""

from app.pipeline.spec_compiler import compile_spec
from app.schemas.spec import SceneSpecV2


def keep_best_layout(state: dict, spec_json: str, score: int) -> dict:
    previous_score = state.get("best_layout_score")
    if not state.get("best_spec_json") or previous_score is None or score < previous_score:
        return {"best_spec_json": spec_json, "best_layout_score": score}
    return {}


def keep_best_render(state: dict, video_path: str, qa_score: float) -> dict:
    previous_score = state.get("best_qa_score")
    if not state.get("best_video_path") or previous_score is None or qa_score < previous_score:
        return {"best_video_path": video_path, "best_qa_score": qa_score}
    return {}


def revert_to_best_layout(state: dict, audio_duration: float | None) -> dict:
    spec_json = state.get("best_spec_json")
    if not spec_json:
        return {}
    spec = SceneSpecV2.model_validate_json(spec_json)
    return {"spec_json": spec_json, "code": compile_spec(spec, audio_duration, mode="v2")}
