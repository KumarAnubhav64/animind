"""Keep the lowest-scoring layout and render candidates for a scene."""


def keep_best_layout(state: dict, spec_json: str, code: str, score: int) -> dict:
    previous_score = state.get("best_layout_score")
    if not state.get("best_spec_json") or previous_score is None or score < previous_score:
        return {"best_spec_json": spec_json, "best_layout_code": code, "best_layout_score": score}
    return {}


def keep_best_render(state: dict, video_path: str, qa_score: float) -> dict:
    previous_score = state.get("best_qa_score")
    if not state.get("best_video_path") or previous_score is None or qa_score < previous_score:
        return {"best_video_path": video_path, "best_qa_score": qa_score}
    return {}


def revert_to_best_layout(state: dict) -> dict:
    spec_json = state.get("best_spec_json")
    code = state.get("best_layout_code")
    if not spec_json or code is None:
        return {}
    return {"spec_json": spec_json, "code": code}
