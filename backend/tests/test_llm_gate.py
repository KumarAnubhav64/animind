import asyncio

from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.agents import llm


def test_gateway_calls_wait_their_turn(monkeypatch):
    in_flight = peak = 0

    async def fake_agenerate(self, *args, **kwargs):
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.02)
        in_flight -= 1
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm, "_gate_size", lambda: 1)
    client = llm.gated_chat_openai(model="m", api_key="k", base_url="http://localhost")

    async def main():
        await asyncio.gather(*(client.ainvoke("hi") for _ in range(5)))

    asyncio.run(main())
    assert peak == 1
    assert client.max_retries == 2


class _QuotaError(Exception):
    status_code = 429

    def __init__(self):
        super().__init__("Today's free usage is used up. insufficient_quota")


class _BusyError(Exception):
    status_code = 429

    def __init__(self):
        super().__init__("Too many requests in flight for this account. Limit: 2 at a time.")


def _ok():
    return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])


def test_exhausted_quota_fails_over_to_the_next_provider(monkeypatch):
    calls = []

    async def fake_agenerate(self, *args, **kwargs):
        calls.append((str(self.openai_api_base), self.model_name))
        if "primary" in str(self.openai_api_base):
            raise _QuotaError()
        return _ok()

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [
        {"base_url": "http://backup/v1", "api_key": "k2", "model": "backup-text", "vision_model": "backup-vision"}])
    text = llm.gated_chat_openai(model="main", api_key="k", base_url="http://primary/v1")
    vision = llm.gated_chat_openai(model="eyes", api_key="k", base_url="http://primary/v1", role="vision")
    assert asyncio.run(text.ainvoke("hi")).content == "ok"
    assert asyncio.run(vision.ainvoke("hi")).content == "ok"
    # The primary is skipped after its quota ran out; vision uses the backup's vision model.
    assert calls == [("http://primary/v1", "main"), ("http://backup/v1", "backup-text"),
                     ("http://backup/v1", "backup-vision")]


def test_busy_provider_waits_and_retries_instead_of_failing_over(monkeypatch):
    attempts = []

    async def fake_agenerate(self, *args, **kwargs):
        attempts.append(str(self.openai_api_base))
        if len(attempts) < 3:
            raise _BusyError()
        return _ok()

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [{"base_url": "http://backup/v1", "api_key": "k2", "model": "b"}])
    client = llm.gated_chat_openai(model="main", api_key="k", base_url="http://primary/v1")
    assert asyncio.run(client.ainvoke("hi")).content == "ok"
    assert attempts == ["http://primary/v1"] * 3


def test_cooldown_follows_the_reset_time_the_provider_states():
    error = Exception("Today's free usage is used up. It resets at 00:00 UTC, in 1 h 41 min.")
    assert llm._cooldown_seconds(error) == (60 + 41) * 60
    assert llm._cooldown_seconds(Exception("It resets in 7 min.")) == 7 * 60
    # Without a stated reset the provider is re-checked soon, not blocked for an hour.
    assert llm._cooldown_seconds(Exception("quota exceeded")) == llm._DEFAULT_COOLDOWN_SECONDS
    assert llm._DEFAULT_COOLDOWN_SECONDS <= 600


def test_when_every_provider_is_blocked_each_is_tried_once_more(monkeypatch):
    calls = []

    async def fake_agenerate(self, *args, **kwargs):
        calls.append(str(self.openai_api_base))
        if "primary" in str(self.openai_api_base):
            raise _QuotaError()
        return _ok()

    import time
    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    # Both providers were blocked by earlier calls; the backup's block was a mistake.
    primary, backup = llm._provider_id("http://primary/v1", "k"), llm._provider_id("http://backup/v1", "k2")
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {primary: time.monotonic() + 999, backup: time.monotonic() + 999})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [{"base_url": "http://backup/v1", "api_key": "k2", "model": "b"}])
    client = llm.gated_chat_openai(model="main", api_key="k", base_url="http://primary/v1")
    assert asyncio.run(client.ainvoke("hi")).content == "ok"
    assert calls == ["http://primary/v1", "http://backup/v1"]
    assert backup not in llm._DEAD_PROVIDERS


def test_final_error_names_each_provider_and_its_reason(monkeypatch):
    async def fake_agenerate(self, *args, **kwargs):
        raise _QuotaError()

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [{"base_url": "http://backup/v1", "api_key": "k2", "model": "b"}])
    client = llm.gated_chat_openai(model="main", api_key="k", base_url="http://primary/v1")
    try:
        asyncio.run(client.ainvoke("hi"))
    except RuntimeError as error:
        message = str(error)
    else:
        raise AssertionError("expected every provider to fail")
    assert "primary" in message and "backup" in message and "used up" in message


class _TooLargeError(Exception):
    status_code = 413

    def __init__(self):
        super().__init__("Request too large for model on tokens per minute (TPM): Limit 8000, Requested 9500")


def _gateway_settings(monkeypatch, **extra):
    from types import SimpleNamespace
    settings = SimpleNamespace(llm_provider="openai", llm_base_url="http://main/v1", llm_api_key="km",
                               llm_fallbacks="", coder_model="main-coder", llm_max_concurrency=2, **extra)
    monkeypatch.setattr(llm, "get_settings", lambda: settings)
    llm._coder_llm_for.cache_clear()
    llm._spec_llm_for.cache_clear()


def test_coder_tries_its_lead_provider_before_the_main_one(monkeypatch):
    import json
    calls = []

    async def fake_agenerate(self, *args, **kwargs):
        calls.append((str(self.openai_api_base), self.model_name, self.max_tokens))
        if "lead" in str(self.openai_api_base):
            raise _QuotaError()
        return _ok()

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    _gateway_settings(monkeypatch, coder_lead=json.dumps(
        {"base_url": "http://lead/v1", "api_key": "kl", "model": "lead-coder", "max_tokens": 2048}))
    assert asyncio.run(llm.spec_llm().ainvoke("hi")).content == "ok"
    # The lead's small Groq-sized reservation does not shrink the main provider's.
    assert calls == [("http://lead/v1", "lead-coder", 2048),
                     ("http://main/v1", "main-coder", llm._OPENAI_MIN_MAX_TOKENS)]


def test_without_a_lead_the_coder_uses_the_main_provider(monkeypatch):
    _gateway_settings(monkeypatch, coder_lead="")
    client = llm.spec_llm()
    assert str(client.openai_api_base) == "http://main/v1" and client.model_name == "main-coder"


def test_too_large_request_skips_to_the_next_provider_without_blocking_it(monkeypatch):
    calls = []

    async def fake_agenerate(self, *args, **kwargs):
        calls.append(str(self.openai_api_base))
        if "primary" in str(self.openai_api_base):
            raise _TooLargeError()
        return _ok()

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [{"base_url": "http://backup/v1", "api_key": "k2", "model": "b"}])
    client = llm.gated_chat_openai(model="main", api_key="k", base_url="http://primary/v1")
    assert asyncio.run(client.ainvoke("hi")).content == "ok"
    assert calls == ["http://primary/v1", "http://backup/v1"]
    assert llm._provider_id("http://primary/v1", "k") not in llm._DEAD_PROVIDERS


def test_cooldown_reads_groq_style_retry_hint():
    error = Exception("Rate limit reached on tokens per day (TPD). Please try again in 7m12.5s.")
    assert llm._cooldown_seconds(error) == 7 * 60 + 12.5


def test_budgeted_provider_gets_a_trimmed_prompt_and_the_next_gets_it_whole(monkeypatch):
    from langchain_core.messages import HumanMessage, SystemMessage
    sizes = []

    async def fake_agenerate(self, messages, *args, **kwargs):
        sizes.append((str(self.openai_api_base), sum(len(m.content) for m in messages)))
        if "lead" in str(self.openai_api_base):
            raise _QuotaError()
        return _ok()

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [])
    client = llm.gated_chat_openai(model="m", api_key="k", base_url="http://lead/v1", max_tokens=2048,
                                   token_budget=8000,
                                   chain_extra=[{"base_url": "http://main/v1", "api_key": "k", "model": "m"}])
    prompt = [SystemMessage("rule " * 9000), HumanMessage("Scene: winding a signal")]
    asyncio.run(client.ainvoke(prompt))
    (lead, lead_chars), (main, main_chars) = sizes
    assert llm._estimate_tokens("x" * lead_chars) <= 8000 - 2048
    assert main_chars == sum(len(m.content) for m in prompt)


class _BadRequestError(Exception):
    status_code = 400

    def __init__(self):
        super().__init__("invalid JSON schema for response_format: additionalProperties:false must be set")


def test_lead_that_rejects_a_request_hands_it_to_the_main_provider(monkeypatch):
    calls = []

    async def fake_agenerate(self, *args, **kwargs):
        calls.append(str(self.openai_api_base))
        if "lead" in str(self.openai_api_base):
            raise _BadRequestError()
        return _ok()

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [])
    client = llm.gated_chat_openai(model="m", api_key="k", base_url="http://lead/v1",
                                   chain_extra=[{"base_url": "http://main/v1", "api_key": "k", "model": "m"}])
    assert asyncio.run(client.ainvoke("hi")).content == "ok"
    assert calls == ["http://lead/v1", "http://main/v1"]


def test_last_provider_rejecting_a_request_raises_its_own_error(monkeypatch):
    async def fake_agenerate(self, *args, **kwargs):
        raise _BadRequestError()

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [])
    client = llm.gated_chat_openai(model="m", api_key="k", base_url="http://only/v1")
    try:
        asyncio.run(client.ainvoke("hi"))
    except _BadRequestError:
        pass
    else:
        raise AssertionError("expected the provider's own error")


def test_structured_calls_send_a_non_strict_schema_and_validate_locally(monkeypatch):
    # Coarena now serves GPT-6 Luna, which rejects strict schemas with free-form
    # objects (kit slots); Groq does too. Every gateway gets a non-strict schema
    # and AniMind validates the reply against the same model itself.
    from pydantic import BaseModel
    seen = []

    class Choice(BaseModel):
        kit: str
        slots: dict

    async def fake_agenerate(self, messages, *args, **kwargs):
        seen.append(kwargs.get("response_format"))
        return ChatResult(generations=[ChatGeneration(
            message=AIMessage(content='```json\n{"kit": "pipeline", "slots": {"steps": ["a"]}}\n```'))])

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    client = llm.gated_chat_openai(model="m", api_key="k", base_url="http://main/v1")
    choice = asyncio.run(client.with_structured_output(Choice, method="json_schema").ainvoke("hi"))
    assert choice == Choice(kit="pipeline", slots={"steps": ["a"]})
    (fmt,) = seen
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"] is False
    assert fmt["json_schema"]["schema"]["required"] == ["kit", "slots"]


def test_a_second_key_on_the_same_gateway_is_its_own_provider(monkeypatch):
    # A backup Coarena key shares the main key's URL but has its own daily quota.
    calls = []

    async def fake_agenerate(self, *args, **kwargs):
        key = self.openai_api_key.get_secret_value()
        calls.append(key)
        if key == "main-key":
            raise _QuotaError()
        return _ok()

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [
        {"base_url": "http://gateway/v1", "api_key": "backup-key", "model": "m"}])
    client = llm.gated_chat_openai(model="m", api_key="main-key", base_url="http://gateway/v1")
    assert asyncio.run(client.ainvoke("hi")).content == "ok"
    assert asyncio.run(client.ainvoke("hi")).content == "ok"
    # Only the exhausted key is skipped on the next call.
    assert calls == ["main-key", "backup-key", "backup-key"]


class _MaintenanceError(Exception):
    status_code = 503

    def __init__(self):
        super().__init__("Error code: 503 - {'error': 'maintenance_mode', 'message': 'CoArena is in maintenance mode.'}")


class _FlakyError(Exception):
    status_code = 500

    def __init__(self):
        super().__init__("Error code: 500 - internal error")


def _two_providers(monkeypatch, primary_error):
    calls = []

    async def fake_agenerate(self, *args, **kwargs):
        calls.append(str(self.openai_api_base))
        if "primary" in str(self.openai_api_base):
            raise primary_error()
        return _ok()

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [{"base_url": "http://backup/v1", "api_key": "k2", "model": "b"}])
    return calls, llm.gated_chat_openai(model="main", api_key="k", base_url="http://primary/v1")


def test_provider_in_maintenance_fails_over_at_once(monkeypatch):
    calls, client = _two_providers(monkeypatch, _MaintenanceError)
    assert asyncio.run(client.ainvoke("hi")).content == "ok"
    assert calls == ["http://primary/v1", "http://backup/v1"]
    # The next request goes straight to the backup while the primary cools down.
    asyncio.run(client.ainvoke("again"))
    assert calls[-1] == "http://backup/v1" and calls.count("http://primary/v1") == 1


def test_provider_that_keeps_failing_hands_over_to_the_next(monkeypatch):
    calls, client = _two_providers(monkeypatch, _FlakyError)
    assert asyncio.run(client.ainvoke("hi")).content == "ok"
    assert calls == ["http://primary/v1"] * llm._TRANSIENT_ATTEMPTS + ["http://backup/v1"]


def test_every_provider_down_reports_it(monkeypatch):
    async def fake_agenerate(self, *args, **kwargs):
        raise _MaintenanceError()

    monkeypatch.setattr(llm.ChatOpenAI, "_agenerate", fake_agenerate)
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [{"base_url": "http://backup/v1", "api_key": "k2", "model": "b"}])
    client = llm.gated_chat_openai(model="main", api_key="k", base_url="http://primary/v1")
    import pytest

    with pytest.raises(RuntimeError, match="out of quota or down"):
        asyncio.run(client.ainvoke("hi"))
