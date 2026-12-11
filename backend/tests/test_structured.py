import asyncio
import itertools

import pytest
from pydantic import BaseModel

from app.agents import llm as llm_mod
from app.agents.structured import _is_json_validation_error, structured_call


class _S(BaseModel):
    value: int


class _FakeClient:
    def __init__(self, handler, name):
        self._handler = handler
        self.name = name
        self.calls = 0
        self.seen_messages = []
        self.temperature = 0.6
        self.max_tokens = 1024
        self.model_name = name

    def with_structured_output(self, schema, method="json_schema"):
        return self

    async def ainvoke(self, messages):
        self.calls += 1
        self.seen_messages.append(messages)
        return await self._handler(self, messages)


def _json_validation_error() -> Exception:
    return RuntimeError(
        "BadRequestError: Error code: 400 - {'error': {'message': \"Failed to validate "
        "JSON. Please adjust your prompt. See 'failed_generation' for more details.\", "
        "'type': 'invalid_request_error', 'code': 'json_validate_failed', "
        "'failed_generation': ''}}"
    )


def test_json_validation_hint_detection():
    assert _is_json_validation_error("... code 'json_validate_failed' ...".lower())
    assert _is_json_validation_error("Failed to validate JSON".lower())
    assert not _is_json_validation_error("Rate limit reached on tokens per day".lower())


def test_validation_failure_rotates_to_backup_key(monkeypatch):
    async def k1_handler(_self, _messages):
        raise _json_validation_error()

    async def k2_handler(_self, _messages):
        return _S(value=2)

    ring = itertools.cycle(("k1", "k2"))
    seen = []
    monkeypatch.setattr(llm_mod, "_groq_keys", lambda: ("k1", "k2"))
    monkeypatch.setattr(llm_mod, "_is_groq_chat", lambda _: True)
    monkeypatch.setattr(llm_mod, "_next_groq_key", lambda exclude=frozenset(): next(ring))

    def fake_with_groq_key(model, key):
        seen.append(key)
        handler = k1_handler if key == "k1" else k2_handler
        return _FakeClient(handler, key)

    monkeypatch.setattr(llm_mod, "with_groq_key", fake_with_groq_key)

    llm = _FakeClient(k1_handler, "openai/gpt-oss-120b")
    result = asyncio.run(structured_call(llm, [("human", "topic")], _S, attempts=3))
    assert result.value == 2
    assert seen == ["k1", "k2"]


def test_validation_retry_appends_remediation_then_primary_succeeds(monkeypatch):
    async def backup_handler(_self, _messages):
        raise RuntimeError("backup also fails")

    async def fallback_handler(_self, _messages):
        raise RuntimeError("fallback also fails")

    async def primary_handler(self, _messages):
        if self.calls == 1:
            raise _json_validation_error()
        return _S(value=1)

    primary = _FakeClient(primary_handler, "primary/model")
    monkeypatch.setattr("app.agents.llm._backup_groq", lambda *_a, **_k: _FakeClient(backup_handler, "backup"))
    monkeypatch.setattr("app.agents.llm.fallback_llm", lambda: _FakeClient(fallback_handler, "fallback"))

    result = asyncio.run(structured_call(primary, [("system", "x"), ("human", "topic")], _S, attempts=3))
    assert result.value == 1
    # The second (successful) primary attempt carried the remediation nudge.
    assert len(primary.seen_messages) == 2
    assert "REMINDER" in primary.seen_messages[1][-1][1]


def test_fallback_model_succeeds_when_every_key_is_daily_capped(monkeypatch):
    async def dead_handler(_self, _messages):
        raise RuntimeError("Rate limit reached on tokens per day (TPD)")

    async def fallback_handler(_self, _messages):
        return _S(value=9)

    ring = itertools.cycle(("k1", "k2"))
    monkeypatch.setattr(llm_mod, "_groq_keys", lambda: ("k1", "k2"))
    monkeypatch.setattr(llm_mod, "_is_groq_chat", lambda _: True)
    monkeypatch.setattr(llm_mod, "_next_groq_key", lambda exclude=frozenset(): next(ring))
    monkeypatch.setattr(llm_mod, "with_groq_key", lambda model, key: _FakeClient(dead_handler, key))
    monkeypatch.setattr(llm_mod, "_groq", lambda *a, **k: _FakeClient(fallback_handler, "fallback"))
    monkeypatch.setattr(llm_mod, "tpd_router_llm", lambda **k: None)

    llm = _FakeClient(dead_handler, "openai/gpt-oss-120b")
    result = asyncio.run(structured_call(llm, [("human", "topic")], _S, attempts=3))
    assert result.value == 9


def test_all_paths_fail_raises_after_primary_exhausts_attempts(monkeypatch):
    async def primary_handler(_self, _messages):
        raise _json_validation_error()

    async def backup_handler(_self, _messages):
        raise RuntimeError("backup key failed")

    async def fallback_handler(_self, _messages):
        raise RuntimeError("fallback model failed")

    primary = _FakeClient(primary_handler, "primary/model")
    monkeypatch.setattr("app.agents.llm._backup_groq", lambda *_a, **_k: _FakeClient(backup_handler, "backup"))
    monkeypatch.setattr("app.agents.llm.fallback_llm", lambda: _FakeClient(fallback_handler, "fallback"))

    with pytest.raises(RuntimeError, match="json_validate_failed"):
        asyncio.run(structured_call(primary, [("human", "topic")], _S, attempts=3))
    # Every primary attempt was made (remediation appended after the first).
    assert primary.calls == 3


def test_tpd_rotates_off_capped_key_to_backup_key(monkeypatch):
    async def capped_handler(_self, _messages):
        raise RuntimeError("Rate limit reached on tokens per day (TPD)")

    async def ok_handler(_self, _messages):
        return _S(value=7)

    ring = itertools.cycle(("k1", "k2"))
    seen = []
    monkeypatch.setattr(llm_mod, "_groq_keys", lambda: ("k1", "k2"))
    monkeypatch.setattr(llm_mod, "_is_groq_chat", lambda _: True)
    monkeypatch.setattr(llm_mod, "_next_groq_key", lambda exclude=frozenset(): next(ring))

    def fake_with_groq_key(model, key):
        seen.append(key)
        handler = capped_handler if key == "k1" else ok_handler
        return _FakeClient(handler, key)

    monkeypatch.setattr(llm_mod, "with_groq_key", fake_with_groq_key)

    llm = _FakeClient(capped_handler, "openai/gpt-oss-120b")
    result = asyncio.run(structured_call(llm, [("human", "topic")], _S, attempts=3))
    assert result.value == 7
    assert seen == ["k1", "k2"]
