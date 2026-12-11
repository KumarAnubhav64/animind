"""Context-local system-prompt overrides, applied for the duration of a node call."""
from contextlib import contextmanager
from contextvars import ContextVar

_prompts: ContextVar[dict[str, str] | None] = ContextVar("prompt_overrides", default=None)


def prompt_override(key: str, default: str) -> str:
    return (_prompts.get() or {}).get(key, default)


@contextmanager
def prompt_overrides(mapping: dict[str, str | None]):
    """Override prompts by key; None values are ignored; nested contexts merge."""
    merged = {**(_prompts.get() or {}), **{k: v for k, v in mapping.items() if v is not None}}
    token = _prompts.set(merged)
    try:
        yield
    finally:
        _prompts.reset(token)
