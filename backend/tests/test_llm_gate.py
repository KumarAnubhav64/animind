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
    assert client.max_retries == 10
