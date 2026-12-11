"""Every media deletion lives here, each one bounded to the media root."""

import logging
import shutil
from pathlib import Path

from app.storage import media_root, project_dir

logger = logging.getLogger("animind.media")


def sweep_temp_artifacts(root: Path | None = None) -> int:
    """Remove leftovers of interrupted renders/stitches. Only safe when no job runs."""
    root = root or media_root()
    removed = 0
    for tmp_dir in root.glob("*/scenes/*/.render-*"):
        shutil.rmtree(tmp_dir, ignore_errors=True)
        removed += 1
    for partial in root.glob("*/.final-*.mp4"):
        partial.unlink(missing_ok=True)
        removed += 1
    if removed:
        logger.info("removed %d interrupted render/stitch leftovers", removed)
    return removed


_SCENE_TEMP_DIRS = ("render", "__pycache__")


def prune_scene_intermediates(scene_dir: Path) -> None:
    """After a scene is accepted only scene_final.mp4 (+ audio.wav, scene.py)
    are needed; drop the raw render and build leftovers."""
    if not (scene_dir / "scene_final.mp4").is_file():
        return
    (scene_dir / "scene.mp4").unlink(missing_ok=True)
    for name in _SCENE_TEMP_DIRS:
        shutil.rmtree(scene_dir / name, ignore_errors=True)
    for tmp_dir in scene_dir.glob(".render-*"):
        shutil.rmtree(tmp_dir, ignore_errors=True)


def delete_project_media(project_id: str) -> None:
    root = media_root()
    target = project_dir(project_id).resolve() if project_id else root
    if target == root or root not in target.parents or target.parent != root:
        raise ValueError(f"refusing to delete {target}: not a project folder under {root}")
    shutil.rmtree(target, ignore_errors=True)
