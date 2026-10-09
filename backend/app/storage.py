"""Media storage paths.

The database stores media paths relative to the media root, so the data
directory can move between machines and launch directories. Every read and
write of a stored path goes through this module.
"""

from pathlib import Path

from app.config import get_settings


def media_root() -> Path:
    return Path(get_settings().media_dir).resolve()


def project_dir(project_id: str) -> Path:
    return media_root() / project_id


def to_stored(path: str | Path | None) -> str | None:
    if path is None:
        return None
    resolved = Path(path).resolve()
    root = media_root()
    try:
        return resolved.relative_to(root).as_posix()
    except ValueError as exc:
        raise ValueError(f"{resolved} is outside the media root {root}") from exc


def resolve_stored(value: str | None) -> Path | None:
    if not value:
        return None
    path = Path(value)
    # Absolute values are rows written before migration 0003 that pointed
    # outside the media root; keep honoring them.
    return path if path.is_absolute() else media_root() / path


def normalize_legacy(value: str, root: Path, base_dir: Path) -> str:
    """Rewrite a pre-0003 stored path relative to `root` when it lives under it.

    Absolute paths and paths relative to `base_dir` (the old launch directory)
    become root-relative; anything already root-relative or outside the root is
    returned unchanged.
    """
    path = Path(value)
    candidates = [path] if path.is_absolute() else [base_dir / path]
    for candidate in candidates:
        try:
            return candidate.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            continue
    return value
