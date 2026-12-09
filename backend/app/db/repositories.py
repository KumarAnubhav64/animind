"""Repository layer: all SQL lives here. Services never touch sessions directly."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import case, delete, func, select, update

from app.db.models import Message, NodeRun, Project, Scene, WorkflowRow
from app.db.session import make_session
from app.workflow.types import NodeRunRecord

IN_FLIGHT_SCENE_STATUSES = ("tts", "coding", "rendering", "merging")


class ProjectRepository:
    def list(self) -> list[Project]:
        with make_session() as s:
            return s.scalars(select(Project).order_by(Project.created_at)).all()

    def get(self, project_id: str) -> Project | None:
        with make_session() as s:
            return s.get(Project, project_id)

    def create(self, **fields) -> Project:
        project = Project(**fields)
        with make_session() as s:
            s.add(project)
            s.commit()
        return project

    def delete(self, project_id: str) -> bool:
        """Delete a project with its scenes and messages in one transaction."""
        with make_session() as s:
            if s.get(Project, project_id) is None:
                return False
            s.execute(delete(NodeRun).where(NodeRun.project_id == project_id))
            s.execute(delete(Message).where(Message.project_id == project_id))
            s.execute(delete(Scene).where(Scene.project_id == project_id))
            s.execute(delete(Project).where(Project.id == project_id))
            s.commit()
            return True

    def update(self, project_id: str, **fields) -> Project | None:
        with make_session() as s:
            project = s.get(Project, project_id)
            if project is None:
                return None
            for k, v in fields.items():
                setattr(project, k, v)
            s.commit()
            return project

    def list_summaries(self, limit: int = 50, offset: int = 0) -> list[dict]:
        ready = func.coalesce(func.sum(case((Scene.status == "ready", 1), else_=0)), 0)
        stmt = (
            select(Project.id, Project.topic, Project.status, Project.created_at, func.count(Scene.id), ready)
            .outerjoin(Scene, Scene.project_id == Project.id)
            .group_by(Project.id)
            .order_by(Project.created_at.desc(), Project.id.desc())
            .limit(limit)
            .offset(offset)
        )
        with make_session() as s:
            return [
                {
                    "id": pid,
                    "topic": topic,
                    "status": status,
                    "created_at": created.isoformat() if created else None,
                    "scene_count": scene_count,
                    "ready_count": int(ready_count),
                }
                for pid, topic, status, created, scene_count, ready_count in s.execute(stmt)
            ]


class SceneRepository:
    def reset_in_flight(self, project_id: str | None = None) -> int:
        """Return scenes stranded mid-production to `pending`; returns rows changed."""
        stmt = (
            update(Scene)
            .where(Scene.status.in_(IN_FLIGHT_SCENE_STATUSES))
            .values(
                status="pending", error=None, manim_code=None, video_path=None, audio_path=None,
                duration_s=None, attempts=0, spec_json=None,
            )
        )
        if project_id is not None:
            stmt = stmt.where(Scene.project_id == project_id)
        with make_session() as s:
            result = s.execute(stmt)
            s.commit()
            return result.rowcount or 0

    def list_for_project(self, project_id: str) -> list[Scene]:
        with make_session() as s:
            return (
                s.scalars(
                    select(Scene)
                    .where(Scene.project_id == project_id)
                    .order_by(Scene.idx)
                )
                .all()
            )

    def get(self, scene_id: str) -> Scene | None:
        with make_session() as s:
            return s.get(Scene, scene_id)

    def create(self, **fields) -> Scene:
        scene = Scene(**fields)
        with make_session() as s:
            s.add(scene)
            s.commit()
            return scene

    def update(self, scene_id: str, **fields) -> Scene | None:
        with make_session() as s:
            scene = s.get(Scene, scene_id)
            if scene is None:
                return None
            for k, v in fields.items():
                setattr(scene, k, v)
            s.commit()
            return scene


class MessageRepository:
    def list_for_project(self, project_id: str) -> list[Message]:
        with make_session() as s:
            return (
                s.scalars(
                    select(Message)
                    .where(Message.project_id == project_id)
                    .order_by(Message.created_at)
                )
                .all()
            )

    def create(self, **fields) -> Message:
        msg = Message(**fields)
        with make_session() as s:
            s.add(msg)
            s.commit()
            return msg


class WorkflowRepository:
    def get(self, workflow_id: str) -> WorkflowRow | None:
        with make_session() as s:
            return s.get(WorkflowRow, workflow_id)

    def list(self) -> list[WorkflowRow]:
        with make_session() as s:
            return s.scalars(select(WorkflowRow).order_by(WorkflowRow.created_at, WorkflowRow.id)).all()

    def create(self, **fields) -> WorkflowRow:
        row = WorkflowRow(**fields)
        with make_session() as s:
            s.add(row)
            s.commit()
        return row

    def update(self, workflow_id: str, **fields) -> WorkflowRow | None:
        with make_session() as s:
            row = s.get(WorkflowRow, workflow_id)
            if row is None:
                return None
            for k, v in fields.items():
                setattr(row, k, v)
            s.commit()
            return row

    def delete(self, workflow_id: str) -> bool:
        with make_session() as s:
            if s.get(WorkflowRow, workflow_id) is None:
                return False
            s.execute(delete(WorkflowRow).where(WorkflowRow.id == workflow_id))
            s.commit()
            return True

    def get_default(self) -> WorkflowRow:
        with make_session() as s:
            row = s.scalars(select(WorkflowRow).where(WorkflowRow.is_default.is_(True)).limit(1)).first()
        if row is None:
            raise LookupError("No default workflow; run sync_builtin_default() first")
        return row

    def set_default(self, workflow_id: str) -> WorkflowRow:
        """Make one workflow the default and clear every other, in one transaction."""
        with make_session() as s:
            row = s.get(WorkflowRow, workflow_id)
            if row is None:
                raise KeyError(workflow_id)
            # Clear first: the partial unique index forbids two defaults at any instant.
            s.execute(update(WorkflowRow).where(WorkflowRow.id != workflow_id).values(is_default=False))
            row.is_default = True
            s.commit()
            return row

    def get_builtin(self, name: str = "Default") -> WorkflowRow | None:
        with make_session() as s:
            return s.scalars(
                select(WorkflowRow)
                .where(WorkflowRow.builtin.is_(True), WorkflowRow.name == name)
                .limit(1)
            ).first()


def _dumps(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False)


class NodeRunRepository:
    def start(self, record: NodeRunRecord) -> str:
        row = NodeRun(
            project_id=record.project_id,
            scene_id=record.scene_id,
            run_id=record.run_id,
            graph_node_id=record.graph_node_id,
            node_type=record.node_type,
            visit=record.visit,
            status=record.status,
            branch=record.branch,
            started_at=record.started_at,
            finished_at=record.finished_at,
            summary_json=_dumps(record.summary),
            artifacts_json=_dumps(record.artifacts),
        )
        with make_session() as s:
            s.add(row)
            s.commit()
            return row.id

    def finish(self, run_id: str, record: NodeRunRecord) -> None:
        with make_session() as s:
            row = s.get(NodeRun, run_id)
            if row is None:
                return
            row.status = record.status
            row.branch = record.branch
            row.finished_at = record.finished_at
            row.summary_json = _dumps(record.summary)
            row.artifacts_json = _dumps(record.artifacts)
            s.commit()

    def list_for_project(self, project_id: str) -> list[NodeRun]:
        with make_session() as s:
            return s.scalars(
                select(NodeRun).where(NodeRun.project_id == project_id).order_by(NodeRun.started_at, NodeRun.id)
            ).all()

    def close_running(self, reason: str) -> int:
        with make_session() as s:
            result = s.execute(
                update(NodeRun)
                .where(NodeRun.status == "running")
                .values(status="failed", finished_at=datetime.now(timezone.utc).replace(tzinfo=None), summary_json=_dumps({"error": reason}))
            )
            s.commit()
            return result.rowcount


project_repo = ProjectRepository()
scene_repo = SceneRepository()
message_repo = MessageRepository()
workflow_repo = WorkflowRepository()
node_run_repo = NodeRunRepository()
