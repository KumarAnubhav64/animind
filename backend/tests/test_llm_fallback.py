"""Daily-cap fallback tests (headless: no DB, no network).

Covers the round-robin Groq key rotation and the "move off a capped key"
behaviour in llm_with_retry / structured_call.
"""

import asyncio
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from pydantic import BaseModel

import app.agents.llm as llm


class _FakeSettings:
    groq_api_key = "primary"
    groq_api_key_backup = "backup"


def _keys_two(monkeypatch):
    monkeypatch.setattr(llm, "get_settings", lambda: _FakeSettings())
    llm._GROQ_RING_KEYS = ()
    llm._GROQ_RING = None


class _TPDError(Exception):
    pass


def _tpd(message: str = "Rate limit reached ... tokens per day (TPD): Limit 200000.") -> _TPDError:
    return _TPDError(message)


class _FakeGroq:
    def __init__(self, key: str):
        self.key = key
        self.calls = 0

    async def ainvoke(self, messages):
        self.calls += 1
        if self.key == "primary":
            raise _tpd()
        return AIMessage(content="ok")


class _OkGroq:
    async def ainvoke(self, messages):
        return AIMessage(content="ok")


class _AlwaysDeadGroq:
    async def ainvoke(self, messages):
        raise _tpd()


def _run(coro):
    return asyncio.run(coro)


def test_next_groq_key_rotates_between_keys(monkeypatch):
    _keys_two(monkeypatch)
    picks = [llm._next_groq_key() for _ in range(4)]
    assert picks == ["primary", "backup", "primary", "backup"]


def test_next_groq_key_excludes_a_capped_key(monkeypatch):
    _keys_two(monkeypatch)
    picks = [llm._next_groq_key(frozenset({"primary"})) for _ in range(3)]
    assert picks == ["backup", "backup", "backup"]
    assert llm._next_groq_key(frozenset({"primary", "backup"})) is None


def test_next_groq_key_single_key_returns_it(monkeypatch):
    monkeypatch.setattr(
        llm, "get_settings",
        lambda: SimpleNamespace(groq_api_key="only", groq_api_key_backup=""),
    )
    llm._GROQ_RING_KEYS = ()
    llm._GROQ_RING = None
    assert llm._next_groq_key() == "only"


def test_llm_with_retry_rotates_off_a_capped_key(monkeypatch):
    from app.agents import scene_graph

    _keys_two(monkeypatch)
    seen_keys = []

    def fake_with_groq_key(llm_obj, key):
        seen_keys.append(key)
        return _FakeGroq(key)

    monkeypatch.setattr(llm, "_is_groq_chat", lambda _: True)
    monkeypatch.setattr(llm, "with_groq_key", fake_with_groq_key)

    client = SimpleNamespace(model_name="openai/gpt-oss-120b", temperature=0.3, max_tokens=512)
    result = _run(scene_graph.llm_with_retry(client, [("human", "x")], attempts=2))
    assert result.content == "ok"
    # Attempt 1 lands on the primary (capped) key, attempt 2 moves to backup.
    assert seen_keys == ["primary", "backup"]


def test_llm_with_retry_requests_split_across_keys(monkeypatch):
    """Consecutive requests should alternate keys so the daily quota drains
    evenly instead of draining the primary first."""
    from app.agents import scene_graph

    _keys_two(monkeypatch)
    seen_keys = []
    monkeypatch.setattr(llm, "_is_groq_chat", lambda _: True)

    def fake_with_groq_key(llm_obj, key):
        seen_keys.append(key)
        return _OkGroq()

    monkeypatch.setattr(llm, "with_groq_key", fake_with_groq_key)

    client = SimpleNamespace(model_name="openai/gpt-oss-120b", temperature=0.3, max_tokens=512)
    _run(scene_graph.llm_with_retry(client, [("human", "x")], attempts=1))
    _run(scene_graph.llm_with_retry(client, [("human", "x")], attempts=1))
    assert seen_keys == ["primary", "backup"]


def test_llm_with_retry_all_keys_capped_raises(monkeypatch):
    from app.agents import scene_graph

    _keys_two(monkeypatch)
    monkeypatch.setattr(llm, "_is_groq_chat", lambda _: True)

    def always_dead(llm_obj, key):
        return _AlwaysDeadGroq()

    def fake_next_key(exclude=frozenset()):
        return "primary" if not exclude else "backup"

    monkeypatch.setattr(llm, "with_groq_key", always_dead)
    monkeypatch.setattr(llm, "_next_groq_key", fake_next_key)

    # Both keys refuse on their daily cap; the qwen fallback (through _groq)
    # also refuses, and no router model is configured -> raise.
    monkeypatch.setattr(llm, "_groq", lambda *a, **k: _AlwaysDeadGroq())
    monkeypatch.setattr(llm, "tpd_router_llm", lambda **k: None)

    client = SimpleNamespace(model_name="openai/gpt-oss-120b", temperature=0.3, max_tokens=512)
    with pytest.raises(Exception, match="tokens per day"):
        _run(scene_graph.llm_with_retry(client, [("human", "x")], attempts=2))


class _Spec(BaseModel):
    ok: bool


class _FakeStructuredGroq:
    def __init__(self, key: str):
        self.key = key
        self.model_name = "openai/gpt-oss-120b"

    def with_structured_output(self, schema, method: str = "json_schema"):
        return _FakeStructuredCall(self)


class _FakeStructuredCall:
    def __init__(self, client):
        self._client = client

    async def ainvoke(self, fitted):
        if self._client.key == "primary":
            raise _tpd()
        return _Spec(ok=True)


def test_structured_call_rotates_off_a_capped_key(monkeypatch):
    from app.agents import structured

    _keys_two(monkeypatch)
    seen = []

    def fake_with_groq_key(llm_obj, key):
        seen.append(key)
        return _FakeStructuredGroq(key)

    monkeypatch.setattr(llm, "_is_groq_chat", lambda _: True)
    monkeypatch.setattr(llm, "with_groq_key", fake_with_groq_key)

    model = SimpleNamespace(model_name="openai/gpt-oss-120b", temperature=0.3, max_tokens=512)
    result = _run(
        structured.structured_call(model, [("human", "x")], _Spec, attempts=2)
    )
    assert isinstance(result, _Spec)
    assert seen == ["primary", "backup"]
