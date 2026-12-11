"""Report (default) or delete (--apply) media files that nothing references.

    uv run python scripts/cleanup_media.py          # dry run: what would be removed
    uv run python scripts/cleanup_media.py --apply  # actually delete

Run it only while the backend is stopped or idle.
"""

import argparse
import shutil
import sys
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class SceneRef(NamedTuple):
    project_id: str
    status: str
    audio_path: str | None


def plan_cleanup(root: Path, projects: dict[str, str], scenes: dict[str, SceneRef]) -> list[tuple[Path, str]]:
    items: list[tuple[Path, str]] = []
    if not root.is_dir():
        return items
    for entry in sorted(root.iterdir()):
        if entry.name not in projects:
            items.append((entry, "not a project"))
            continue
        if not entry.is_dir():
            continue
        status = projects[entry.name]
        items.extend((p, "interrupted stitch") for p in sorted(entry.glob(".final-*.mp4")))
        final = entry / "final_video.mp4"
        if final.is_file() and status != "ready":
            items.append((final, "final video of a project that is not ready"))
        scenes_dir = entry / "scenes"
        if not scenes_dir.is_dir():
            continue
        for scene_dir in sorted(p for p in scenes_dir.iterdir() if p.is_dir()):
            ref = scenes.get(scene_dir.name)
            if ref is None or ref.project_id != entry.name:
                items.append((scene_dir, "scene no longer exists"))
                continue
            for child in sorted(scene_dir.iterdir()):
                if child.name.startswith(".render-") or child.name in ("render", "__pycache__"):
                    items.append((child, "render leftovers"))
                elif child.name == "scene.mp4" and (scene_dir / "scene_final.mp4").is_file():
                    items.append((child, "raw render superseded by scene_final.mp4"))
                elif child.name == "audio.wav" and ref.audio_path is None:
                    items.append((child, "audio not referenced by the scene"))
                elif child.name == "scene_final.mp4" and ref.status != "ready":
                    items.append((child, "video of a scene that is not ready"))
    return items


IN_FLIGHT_PROJECT_STATUSES = ("producing", "stitching")
IN_FLIGHT_SCENE_STATUSES = ("tts", "coding", "rendering", "merging")


def check_safety(
    root: Path,
    projects: dict[str, str],
    scenes: dict[str, SceneRef],
    items: list[tuple[Path, str]],
    apply: bool,
) -> str | None:
    """Return why the plan must not be produced/applied, or None if it is safe."""
    if not projects:
        return "no projects in the database; refusing to treat all media as orphaned"
    top_level = list(root.iterdir()) if root.is_dir() else []
    if top_level and {p for p, _ in items} >= set(top_level):
        return f"plan would remove every top-level entry under {root}; refusing"
    if apply:
        busy = [pid for pid, st in projects.items() if st in IN_FLIGHT_PROJECT_STATUSES]
        busy += [sid for sid, ref in scenes.items() if ref.status in IN_FLIGHT_SCENE_STATUSES]
        if busy:
            return f"a render is in flight ({', '.join(sorted(busy))}); refusing --apply"
    return None


class MissingDatabase(Exception):
    pass


def _size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def apply_cleanup(items: list[tuple[Path, str]], root: Path) -> int:
    root = root.resolve()
    for path, _reason in items:
        resolved = path.resolve()
        if root not in resolved.parents:
            raise ValueError(f"refusing to delete {resolved}: outside {root}")
    for path, _reason in items:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
    return len(items)


def _load_db() -> tuple[dict[str, str], dict[str, SceneRef]]:
    from sqlalchemy import select

    from app.db.models import Project, Scene
    from sqlalchemy.engine import make_url

    from app.db.session import _engine_url, make_session

    url = make_url(_engine_url())
    if url.get_backend_name() == "sqlite" and url.database not in (None, "", ":memory:"):
        if not Path(url.database).is_file():
            raise MissingDatabase(f"database not found: {url.database}")
    with make_session() as s:
        projects = {pid: status for pid, status in s.execute(select(Project.id, Project.status))}
        scenes = {
            sid: SceneRef(pid, status, audio)
            for sid, pid, status, audio in s.execute(select(Scene.id, Scene.project_id, Scene.status, Scene.audio_path))
        }
    return projects, scenes


def main() -> int:
    from app.storage import media_root

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="delete instead of only reporting")
    args = parser.parse_args()

    root = media_root()
    try:
        projects, scenes = _load_db()
    except MissingDatabase as exc:
        print(f"error: {exc}; nothing deleted.", file=sys.stderr)
        return 2
    items = plan_cleanup(root, projects, scenes)
    problem = check_safety(root, projects, scenes, items, args.apply)
    if problem:
        print(f"error: {problem}; nothing deleted.", file=sys.stderr)
        return 2
    totals: dict[str, list[int]] = {}
    for path, reason in items:
        bucket = totals.setdefault(reason, [0, 0])
        bucket[0] += 1
        bucket[1] += _size(path)
    for reason, (count, size) in sorted(totals.items(), key=lambda kv: -kv[1][1]):
        print(f"{size / 1e6:9.1f} MB  {count:4d}  {reason}")
    total = sum(size for _, size in totals.values())
    print(f"{total / 1e6:9.1f} MB  {len(items):4d}  TOTAL under {root}")
    if args.apply:
        apply_cleanup(items, root)
        print("deleted.")
    else:
        print("dry run — re-run with --apply to delete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
