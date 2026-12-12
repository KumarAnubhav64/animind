import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Index, ForeignKey, Integer, JSON, String, Text, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.storage import resolve_stored


def _file_exists(stored: str | None) -> bool:
    path = resolve_stored(stored)
    return path is not None and path.is_file()


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        Index("ix_projects_status", "status"),
        Index("ix_projects_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    topic: Mapped[str] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    audience_level: Mapped[str] = mapped_column(String, default="beginner")
    subject: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="drafting")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_video_path: Mapped[str | None] = mapped_column(String, nullable=True)
    visual_ledger: Mapped[str | None] = mapped_column(Text, nullable=True)
    research_brief: Mapped[str | None] = mapped_column(Text, nullable=True)
    workflow_id: Mapped[str | None] = mapped_column(ForeignKey("workflows.id"), nullable=True)
    workflow_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    outline_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "topic": self.topic,
            "title": self.title,
            "audience_level": self.audience_level,
            "subject": self.subject,
            "status": self.status,
            "error": self.error,
            "final_video_path": self.final_video_path,
            "visual_ledger": self.visual_ledger,
            "research_brief": self.research_brief,
            "created_at": str(self.created_at),
        }


class Scene(Base):
    __tablename__ = "scenes"
    __table_args__ = (
        Index("ix_scenes_status", "status"),
        Index("uq_scenes_project_idx", "project_id", "idx", unique=True),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    narration: Mapped[str] = mapped_column(Text)
    visual_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    equation_shots: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)
    kit_draft: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    manim_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    video_path: Mapped[str | None] = mapped_column(String, nullable=True)
    audio_path: Mapped[str | None] = mapped_column(String, nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    spec_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    qa_warning: Mapped[str | None] = mapped_column(Text, nullable=True)
    treatment_md: Mapped[str | None] = mapped_column(Text, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "idx": self.idx,
            "title": self.title,
            "narration": self.narration,
            "visual_description": self.visual_description,
            "equation_shots": self.equation_shots,
            "kit_draft": self.kit_draft,
            "manim_code": self.manim_code,
            "spec_json": self.spec_json,
            "treatment_md": self.treatment_md,
            "status": self.status,
            "error": self.error,
            "attempts": self.attempts,
            "video_path": self.video_path,
            "audio_path": self.audio_path,
            "duration_s": self.duration_s,
            "muted": self.audio_path is None,
            "video_available": _file_exists(self.video_path),
            "qa_warning": self.qa_warning,
        }


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    role: Mapped[str] = mapped_column(String)  # user | assistant | system
    content: Mapped[str] = mapped_column(Text)
    scene_id: Mapped[str | None] = mapped_column(String, nullable=True)
    video_path: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "role": self.role,
            "content": self.content,
            "scene_id": self.scene_id,
            "video_path": self.video_path,
            "video_available": _file_exists(self.video_path),
            "created_at": str(self.created_at),
        }


class WorkflowRow(Base):
    __tablename__ = "workflows"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(Text, default="")
    graph_json: Mapped[str] = mapped_column(Text)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    builtin_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ux_workflows_single_default", "is_default", unique=True,
              sqlite_where=text("is_default = 1")),
    )


class NodeRun(Base):
    __tablename__ = "node_runs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    scene_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    graph_node_id: Mapped[str] = mapped_column(String)
    node_type: Mapped[str] = mapped_column(String)
    visit: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String)
    branch: Mapped[str | None] = mapped_column(String, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    summary_json: Mapped[str] = mapped_column(Text, default="{}")
    artifacts_json: Mapped[str] = mapped_column(Text, default="{}")
