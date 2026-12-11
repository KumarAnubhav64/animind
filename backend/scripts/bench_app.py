"""Run the workflow benchmark through the running AniMind app.

Each topic x workflow becomes a normal project (visible in the app's sidebar,
with live logs), produced one at a time because the app runs one production
job at a time. Finished projects are scored with the same metrics as
``python -m app.workflow.evaluate`` and written to <out>/<workflow>/eval.csv.

    uv run python scripts/bench_app.py --topics media/bench-luna/topics.txt --out media/bench-luna
"""
import argparse
import asyncio
import csv
import json
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from app.workflow.evaluate import COLUMNS, _rows_for_project

DONE = {"ready", "failed"}


def _api(base: str, method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read() or b"{}")


def _log(out: Path, message: str) -> None:
    line = f"{datetime.now(timezone.utc):%H:%M} {message}"
    print(line, flush=True)
    with (out / "progress.log").open("a") as log:
        log.write(line + "\n")


def run(base: str, topics: list[str], workflows: list[str], out: Path, timeout_min: float, poll_s: float) -> None:
    ids = {w["name"]: w["id"] for w in _api(base, "GET", "/api/workflows")}
    for name in workflows:
        directory = out / name.lower().replace(" ", "-")
        directory.mkdir(parents=True, exist_ok=True)
        _log(out, f"start {name}")
        with (directory / "eval.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            for index, topic in enumerate(topics, 1):
                started = time.monotonic()
                project = _api(base, "POST", "/api/projects",
                               {"topic": topic, "audience_level": "beginner", "workflow_id": ids[name]})
                pid = project["id"]
                _api(base, "POST", f"/api/projects/{pid}/produce")
                status, error = project.get("status"), None
                while time.monotonic() - started < timeout_min * 60:
                    time.sleep(poll_s)
                    current = _api(base, "GET", f"/api/projects/{pid}")
                    status, error = current.get("status"), current.get("error")
                    if status in DONE or str(error or "").startswith("Interrupted"):
                        break
                else:
                    error = f"benchmark timeout after {timeout_min:g} min (status {status})"
                rows = asyncio.run(_rows_for_project(topic, pid, error if status != "ready" else None))
                writer.writerows(rows)
                f.flush()
                minutes = (time.monotonic() - started) / 60
                _log(out, f"  [{index}/{len(topics)}] {name} {pid} {status} in {minutes:.0f} min"
                          + (f" — {str(error)[:120]}" if status != "ready" and error else ""))
        _log(out, f"done {name}")
    _log(out, "ALL DONE")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--topics", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--base", default="http://localhost:8000")
    parser.add_argument("--workflows", default="Kits,Quality v2,Default,Direct code")
    parser.add_argument("--timeout-min", type=float, default=75)
    parser.add_argument("--poll-s", type=float, default=20)
    args = parser.parse_args()
    topics = [line.strip() for line in Path(args.topics).read_text().splitlines() if line.strip()]
    run(args.base, topics, [w.strip() for w in args.workflows.split(",")], Path(args.out),
        args.timeout_min, args.poll_s)


if __name__ == "__main__":
    main()
