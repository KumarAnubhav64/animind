"""Every media deletion lives here, each one bounded to the media root."""

import logging
import shutil
from pathlib import Path

from app.storage import media_root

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
