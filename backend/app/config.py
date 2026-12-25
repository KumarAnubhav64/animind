from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _anchor(value: str) -> str:
    path = Path(value).expanduser()
    return str(path if path.is_absolute() else (BACKEND_DIR / path).resolve())


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_prefix="ANIMIND_",
        extra="ignore",  # tolerate unrelated ANIMIND_* env vars (e.g. provider keys)
    )

    groq_api_key: str = ""
    groq_api_key_backup: str = ""  # second Groq key used after primary-key retries are exhausted
    # "groq" (default) or "openai" for any OpenAI-compatible gateway such as TokenHarbor.
    # With "openai", planner/coder/fixer/fallback models use llm_base_url + llm_api_key and
    # Groq's 8k per-request trimming is skipped.
    llm_provider: Literal["groq", "openai"] = "groq"
    llm_base_url: str = "https://tokenharbor.ai/v1"
    llm_api_key: str = ""
    # Free gateways cap requests in flight (Coarena free: 2 per account). Calls beyond
    # this many per process wait their turn instead of failing with 429.
    llm_max_concurrency: int = 1
    llm_max_retries: int = 10
    # JSON list of fallback gateways tried in order when the primary's quota runs out:
    # [{"name", "base_url", "api_key", "model", "vision_model"?}]
    llm_fallbacks: str = ""
    # JSON {base_url, api_key, model, max_tokens?}: the provider the scene coder
    # tries first, ahead of the main one (e.g. Groq gpt-oss-120b, whose layouts
    # need far fewer repairs). Falls back to the main provider, then llm_fallbacks.
    coder_lead: str = ""

    # Dedicated OpenAI-compatible model for the Layout Patch experiment.
    layout_patch_model: str = ""
    layout_patch_base_url: str = ""
    layout_patch_api_key: str = ""
    layout_patch_reasoning_effort: Literal["low", "medium", "high"] | None = None

    planner_model: str = "openai/gpt-oss-120b"  # only model that handles nested json_schema reliably
    coder_model: str = "openai/gpt-oss-120b"  # strongest codegen
    fixer_model: str = "openai/gpt-oss-20b"  # plain-text repair; keeps 120b TPM budget for codegen
    fallback_model: str = "qwen/qwen3.8-27b"  # use when the primary model hits a daily cap
    premium_model: str | None = None  # optional router model for hard repair cases
    router_fallback_model: str | None = None  # AgentRouter model used as the last resort when every Groq key is daily-capped (None = premium_model, else disabled)
    premium_repair_enabled: bool = False
    premium_repair_max_calls: int = 1
    math_expert_enabled: bool = True
    math_expert_max_attempts: int = 1
    math_expert_model: str | None = None  # stronger router model for the subject-expert gate; None = fixer model
    langsmith_tracing: bool = False
    tts_provider: Literal["kokoro", "groq"] = "kokoro"
    tts_model: str = "canopylabs/orpheus-v1-english"  # Used by the Groq provider.
    tts_voice: str | None = None
    kokoro_model_dir: Path = Path.home() / ".local/share/animind/kokoro"

    max_scene_retries: int = 5
    max_parallel_scenes: int = 2  # free-tier TPM: 120b codegen is ~5k tokens/call
    codegen_mode: str = "spec"  # spec (declarative, compiled) | raw (LLM writes Manim)
    tts_enabled: bool = True
    vision_model: str = "claude-opus-4-8"
    vision_model_fallback: str | None = "qwen/qwen3.6-27b"  # Groq free-tier vision model (text+image)
    vision_model_fallback_vision_capable: bool = True  # qwen3.6-27b is multimodal; it may gate visual QA
    vision_critique: bool = True  # screenshot-based visual QA before accepting a scene
    vision_max_frames: int = 3
    vision_max_frames_fallback: int = 2  # free-tier Groq vision: fixed ~2740 tokens/image, 8K TPM -> 2 frames
    vision_frame_width: int = 480
    vision_max_attempts: int = 3  # inspect the original plus up to two repaired candidates
    router_api_key: str | None = None  # AgentRouter (OpenAI-compatible)
    router_base_url: str = "https://agentrouter.org/v1"
    sequential_scenes: bool = True  # roll context forward scene-to-scene (quality > speed)
    continuity_recent_specs: int = 2  # raw spec_json blocks fed to the next scene's generator
    max_scenes: int = Field(default=8, ge=1, le=8)
    max_narration_seconds: int = 35

    research_enabled: bool = True  # web-search the topic before the Writer plans
    student_review_enabled: bool = True  # simulated learner reads the storyboard before production
    student_model: str | None = None  # smaller model plays the student; None = planner model
    research_results_per_query: int = 4

    example_memory_enabled: bool = True  # inject a distilled MIT gallery card into raw codegen/Fixer
    example_memory_max_entries: int = 1  # cards per lookup (1 keeps the ~8k token budget intact)

    media_dir: str = "media"
    branding: bool = True  # mascot intro, thank-you ending and corner watermark on new videos
    database_url: str = "animind.db"

    cors_origins: list[str] = ["http://localhost:3000"]

    @field_validator("media_dir")
    @classmethod
    def _anchor_media_dir(cls, value: str) -> str:
        return _anchor(value)

    @field_validator("database_url")
    @classmethod
    def _anchor_database_url(cls, value: str) -> str:
        return value if "://" in value else _anchor(value)


@lru_cache
def _base_settings() -> Settings:
    return Settings()


# Per-call overlay of setting values (set by workflow nodes). ContextVars are
# task-local and propagate into asyncio.to_thread.
_overlay: ContextVar[dict | None] = ContextVar("settings_overlay", default=None)


def get_settings() -> Settings:
    base = _base_settings()
    overlay = _overlay.get()
    return base.model_copy(update=overlay) if overlay else base


get_settings.cache_clear = _base_settings.cache_clear  # type: ignore[attr-defined]


@contextmanager
def settings_overlay(**values):
    """Temporarily override settings for the current task/context."""
    for key in values:
        if key not in Settings.model_fields:
            raise ValueError(f"settings_overlay: unknown setting {key!r}")
    merged = {**(_overlay.get() or {}), **values}
    token = _overlay.set(merged)
    try:
        yield
    finally:
        _overlay.reset(token)
