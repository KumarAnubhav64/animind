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
    monkeypatch.setattr(llm, "_DEAD_PROVIDERS", {"http://primary/v1": time.monotonic() + 999,
                                                 "http://backup/v1": time.monotonic() + 999})
    monkeypatch.setattr(llm, "_llm_fallbacks", lambda: [{"base_url": "http://backup/v1", "api_key": "k2", "model": "b"}])
    client = llm.gated_chat_openai(model="main", api_key="k", base_url="http://primary/v1")
    assert asyncio.run(client.ainvoke("hi")).content == "ok"
    assert calls == ["http://primary/v1", "http://backup/v1"]
    assert "http://backup/v1" not in llm._DEAD_PROVIDERS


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
