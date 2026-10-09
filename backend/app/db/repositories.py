"""Repository layer: all SQL lives here. Services never touch sessions directly."""

from sqlalchemy import select, update

from app.db.models import Message, Project, Scene
from app.db.session import make_session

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

    def update(self, project_id: str, **fields) -> Project | None:
        with make_session() as s:
            project = s.get(Project, project_id)
            if project is None:
                return None
            for k, v in fields.items():
                setattr(project, k, v)
            s.commit()
            return project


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


project_repo = ProjectRepository()
scene_repo = SceneRepository()
message_repo = MessageRepository()
