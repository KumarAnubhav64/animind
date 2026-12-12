import os
import time
import random
import re
import asyncio
import itertools
import logging
import json
import threading
import weakref

from functools import lru_cache
from typing import TypeVar

from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI

from app.config import get_settings

T = TypeVar("T")
logger = logging.getLogger("animind.llm")

# Optional LangSmith tracing: if enabled in config AND an API key is present,
# turn tracing on before any langchain call happens. No key -> no tracing.
_settings = get_settings()
if _settings.langsmith_tracing and os.environ.get("LANGSMITH_API_KEY"):
    os.environ.setdefault("LANGSMITH_TRACING", "true")

# Free tier is TPM-constrained: let the SDK back off on 429s instead of failing.
_LLM_KWARGS = {"max_retries": 6, "timeout": 120}


async def with_backoff(coro, *, max_retries: int = 5, base: float = 2.0, cap: float = 60.0):
    """Run an async callable with exponential backoff + jitter on 429/500 errors."""
    last_exc = None
    for attempt in range(max_retries + 1):
        try:
            return await coro
        except Exception as exc:
            status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
            if attempt >= max_retries or status not in (429, 500, 502, 503):
                raise
            last_exc = exc
            delay = min(cap, base * (2 ** attempt) + random.uniform(0, 1))
            if status == 429:
                retry_after = getattr(exc, "response", None)
                if retry_after is not None:
                    headers = getattr(retry_after, "headers", {})
                    ra = headers.get("retry-after") or headers.get("Retry-After")
                    if ra:
                        try:
                            delay = max(delay, float(ra))
                        except (ValueError, TypeError):
                            pass
            await asyncio.sleep(delay)
    raise last_exc

# Groq's free tier caps each request at 8000 tokens (input + reserved output).
# gpt-oss-120b's DEFAULT output reservation (~3072) is the natural cap for a
# full Manim scene; a smaller max_tokens truncates codegen/fixer output and
# produces unclosed-bracket syntax errors. Oversized inputs are shrunk by
# _fit_to_budget (few-shot sections drop first, then hard trims).
_CODER_MAX_TOKENS = 3072
_FIXER_MAX_TOKENS = 3072
_PLANNER_MAX_TOKENS = 3072
# Spec JSON output is ~600-800 tokens; a smaller reservation frees ~1k of the
# 8k request cap for the (large) system prompt + JSON schema.
_SPEC_MAX_TOKENS = 2048


# OpenAI-compatible gateways have no 8k request cap, so code and spec output
# can use a larger reservation than Groq's free tier allows.
_OPENAI_MIN_MAX_TOKENS = 8192


def _uses_groq() -> bool:
    return getattr(get_settings(), "llm_provider", "groq") == "groq"


_GATE_LOCK = threading.Lock()
_ASYNC_GATES: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = weakref.WeakKeyDictionary()
_SYNC_GATE: threading.BoundedSemaphore | None = None


def _gate_size() -> int:
    return max(1, int(getattr(get_settings(), "llm_max_concurrency", 1) or 1))


def _async_gate() -> asyncio.Semaphore:
    """One semaphore per event loop (asyncio primitives are loop-bound)."""
    loop = asyncio.get_running_loop()
    with _GATE_LOCK:
        gate = _ASYNC_GATES.get(loop)
        if gate is None:
            gate = _ASYNC_GATES[loop] = asyncio.Semaphore(_gate_size())
        return gate


def _sync_gate() -> threading.BoundedSemaphore:
    global _SYNC_GATE
    with _GATE_LOCK:
        if _SYNC_GATE is None:
            _SYNC_GATE = threading.BoundedSemaphore(_gate_size())
        return _SYNC_GATE


_QUOTA_MARKERS = ("insufficient_quota", "used up", "daily", "per day", "quota", "credits",
                  "no active plan", "wallet balance", "free-tier allowance", "free tier")
_DEAD_PROVIDERS: dict[str, float] = {}
_DEFAULT_COOLDOWN_SECONDS = 300.0  # no stated reset: re-check soon, in case the block was a mistake
_MAX_COOLDOWN_SECONDS = 6 * 3600.0
_TRY_AGAIN_IN = re.compile(r"try again in\s+(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?", re.IGNORECASE)
_RESET_IN = re.compile(r"\bin\s+(?:(\d+)\s*h(?:ours?|rs?)?)?\s*(?:(\d+)\s*min)?", re.IGNORECASE)
_TRANSIENT_ATTEMPTS = 8


def _status(error: Exception) -> int | None:
    return getattr(error, "status_code", None) or getattr(getattr(error, "response", None), "status_code", None)


def _quota_exhausted(error: Exception) -> bool:
    """The provider will refuse until its quota resets: move to the next one."""
    status, text = _status(error), str(error).lower()
    return status == 402 or (status in (403, 429) and any(marker in text for marker in _QUOTA_MARKERS))


_DOWN_MARKERS = ("maintenance", "service unavailable", "temporarily unavailable", "bad gateway",
                 "upstream connect error")
_DOWN_COOLDOWN_SECONDS = 600.0


def _provider_down(error: Exception) -> bool:
    """The whole provider is out (e.g. 'CoArena is in maintenance mode'): retrying
    it only burns time, so move to the next provider at once."""
    return _status(error) in (502, 503, 504) and any(marker in str(error).lower() for marker in _DOWN_MARKERS)


def _transient(error: Exception) -> bool:
    status = _status(error)
    if status is None:
        return "timeout" in type(error).__name__.lower() or "connection" in type(error).__name__.lower()
    return status in (408, 409, 429, 500, 502, 503, 504)


def _cooldown_seconds(error: Exception) -> float:
    """How long to skip a provider: its own stated reset time, else a short default."""
    groq = _TRY_AGAIN_IN.search(str(error))
    if groq and any(groq.groups()):
        hours, minutes, seconds = groq.groups()
        total = int(hours or 0) * 3600 + int(minutes or 0) * 60 + float(seconds or 0)
        return min(_MAX_COOLDOWN_SECONDS, max(total, 1.0))
    for match in _RESET_IN.finditer(str(error)):
        hours, minutes = match.groups()
        if hours or minutes:
            return min(_MAX_COOLDOWN_SECONDS, (int(hours or 0) * 60 + int(minutes or 0)) * 60.0)
    return _DEFAULT_COOLDOWN_SECONDS


class _QuotaExhausted(Exception):
    pass


class _ProviderDown(Exception):
    """The provider is unavailable (maintenance, or it kept failing); the next one may answer."""


class _TooLarge(Exception):
    """This provider cannot take the request (e.g. Groq's per-minute token cap);
    the next one may, and this one stays available for smaller requests."""


class _Rejected(Exception):
    """This provider refused the request itself (e.g. a schema feature it does
    not support); the next provider may accept it."""


def _too_large(error: Exception) -> bool:
    text = str(error).lower()
    return _status(error) == 413 or "request too large" in text or "context_length_exceeded" in text


def _provider_id(base_url: str, api_key) -> str:
    """One provider per (gateway, key): a backup key on the same gateway has its
    own daily quota. The key is hashed so it never reaches logs."""
    import hashlib

    secret = api_key.get_secret_value() if hasattr(api_key, "get_secret_value") else str(api_key or "")
    return f"{base_url}#{hashlib.sha256(secret.encode()).hexdigest()[:8]}"


def _provider_alive(base_url: str) -> bool:
    until = _DEAD_PROVIDERS.get(base_url)
    return until is None or until <= time.monotonic()


def _llm_fallbacks() -> list[dict]:
    raw = getattr(get_settings(), "llm_fallbacks", "") or ""
    try:
        entries = json.loads(raw) if raw.strip() else []
    except ValueError:
        logger.warning("ANIMIND_LLM_FALLBACKS is not valid JSON; ignoring it")
        return []
    return [entry for entry in entries if entry.get("base_url") and entry.get("api_key")]


class GatedChatOpenAI(ChatOpenAI):
    """ChatOpenAI for free gateways: requests queue behind a process-wide limit,
    transient errors (including 'too many requests in flight') back off and
    retry, and an exhausted daily quota fails over to the next configured
    provider instead of reaching the user."""

    role: str = "text"
    chain_extra: list[dict] = []  # providers tried after this one, before llm_fallbacks
    token_budget: int | None = None  # this provider's per-request cap (prompt + output), e.g. Groq's 8000

    def _fallback_client(self, entry: dict) -> "ChatOpenAI | None":
        model = entry.get("vision_model") if self.role == "vision" else entry.get("model")
        if not model:
            return None
        max_tokens = entry.get("max_tokens") or self.max_tokens
        key = (entry["base_url"], model, self.temperature, max_tokens)
        client = _FALLBACK_CLIENTS.get(key)
        if client is None:
            client = _FALLBACK_CLIENTS[key] = ChatOpenAI(
                model=model, api_key=entry["api_key"], base_url=entry["base_url"],
                temperature=self.temperature, max_tokens=max_tokens, timeout=self.request_timeout,
                max_retries=1, default_headers={"User-Agent": "animind/1.0"},
            )
        return client

    def _chain(self):
        own = _provider_id(str(self.openai_api_base), self.openai_api_key)
        seen = {own}
        yield own, self
        for entry in [*self.chain_extra, *_llm_fallbacks()]:
            client = self._fallback_client(entry)
            provider = _provider_id(entry["base_url"], entry["api_key"])
            if client is not None and provider not in seen:
                seen.add(provider)
                yield provider, client

    async def _agenerate(self, *args, **kw):
        chain = list(self._chain())
        # Blocked providers go last rather than being dropped: a block can be a
        # misread rate limit, or the quota may have reset since. Trying them once
        # more costs one request and avoids failing while a provider would answer.
        ordered = [c for c in chain if _provider_alive(c[0])] + [c for c in chain if not _provider_alive(c[0])]
        failures: list[str] = []
        for position, (base_url, client) in enumerate(ordered, 1):
            try:
                return await self._call(base_url, client, *args, **kw)
            except _Rejected as error:
                if position == len(ordered):
                    raise error.__cause__ from None
                failures.append(f"{base_url}: {error}")
            except (_QuotaExhausted, _TooLarge, _ProviderDown) as error:
                failures.append(f"{base_url}: {error}")
        raise RuntimeError("No LLM provider is available; each is out of quota or down. "
                           + " | ".join(failures))

    async def _call(self, base_url: str, client: ChatOpenAI, *args, **kw):
        for attempt in range(_TRANSIENT_ATTEMPTS):
            try:
                call_args, call_kw = args, kw
                if client is self and self.token_budget and args:
                    call_args = (_fit_messages(args[0], self.token_budget, self.max_tokens or 0, kw), *args[1:])
                call_kw, schema = _loose_structured(kw)
                async with _async_gate():
                    result = await ChatOpenAI._agenerate(client, *call_args, **call_kw)
                if schema is not None:
                    _attach_parsed(result, schema)
                _DEAD_PROVIDERS.pop(base_url, None)
                return result
            except Exception as error:  # noqa: BLE001
                if _too_large(error):
                    logger.info("LLM provider %s cannot take this request; trying the next: %s",
                                base_url, str(error)[:160])
                    raise _TooLarge(str(error)[:300]) from error
                if _status(error) in (400, 404, 422) and not _quota_exhausted(error):
                    logger.info("LLM provider %s rejected the request; trying the next: %s",
                                base_url, str(error)[:160])
                    raise _Rejected(str(error)[:300]) from error
                if _quota_exhausted(error):
                    cooldown = _cooldown_seconds(error)
                    _DEAD_PROVIDERS[base_url] = time.monotonic() + cooldown
                    logger.warning("LLM provider %s quota exhausted (skipping %.0f min); failing over: %s",
                                   base_url, cooldown / 60, str(error)[:200])
                    raise _QuotaExhausted(str(error)[:300]) from error
                if _provider_down(error):
                    _DEAD_PROVIDERS[base_url] = time.monotonic() + _DOWN_COOLDOWN_SECONDS
                    logger.warning("LLM provider %s is down (skipping %.0f min); failing over: %s",
                                   base_url, _DOWN_COOLDOWN_SECONDS / 60, str(error)[:200])
                    raise _ProviderDown(str(error)[:300]) from error
                if not _transient(error):
                    raise
                if attempt == _TRANSIENT_ATTEMPTS - 1:
                    # It kept failing: let the next provider try rather than failing the scene.
                    _DEAD_PROVIDERS[base_url] = time.monotonic() + _DEFAULT_COOLDOWN_SECONDS
                    logger.warning("LLM provider %s kept failing; failing over: %s", base_url, str(error)[:200])
                    raise _ProviderDown(str(error)[:300]) from error
                await asyncio.sleep(min(30.0, 2.0 * 2 ** attempt) + random.uniform(0, 1))
        raise AssertionError("unreachable")

    def _generate(self, *args, **kw):
        with _sync_gate():
            return super()._generate(*args, **kw)  # sync path: no failover (unused by the pipeline)


_FALLBACK_CLIENTS: dict[tuple, ChatOpenAI] = {}


def _loose_structured(kw: dict):
    """Send a Pydantic response schema non-strict. langchain routes Pydantic
    schemas through OpenAI's parse(), which always marks them strict; Coarena's
    GPT-6 Luna and Groq reject strict schemas that hold free-form objects (kit
    slots). Returns the new kwargs and the schema to validate the reply with."""
    fmt = kw.get("response_format")
    if isinstance(fmt, type) and hasattr(fmt, "model_json_schema"):
        loose = {"type": "json_schema", "json_schema": {
            "name": fmt.__name__, "schema": fmt.model_json_schema(), "strict": False}}
        return {**kw, "response_format": loose}, fmt
    if isinstance(fmt, dict) and isinstance(fmt.get("json_schema"), dict):
        return {**kw, "response_format": {**fmt, "json_schema": {**fmt["json_schema"], "strict": False}}}, None
    return kw, None


def _attach_parsed(result, schema) -> None:
    """Validate each reply locally, as strict mode would have, and hand the
    instance to langchain's structured-output parser."""
    from langchain_core.utils.json import parse_json_markdown

    for generation in result.generations:
        message = generation.message
        if message.additional_kwargs.get("parsed") is None and isinstance(message.content, str):
            message.additional_kwargs["parsed"] = schema.model_validate(parse_json_markdown(message.content))


def _schema_tokens(kw: dict) -> int:
    payload = kw.get("response_format") or kw.get("tools") or ""
    if isinstance(payload, type) and hasattr(payload, "model_json_schema"):
        payload = payload.model_json_schema()
    return _estimate_tokens(json.dumps(payload, default=str))


def _fit_messages(messages, budget: int, max_tokens: int, kw: dict):
    """Shorten a chat request for one small-capacity provider (drop prompt
    examples first, as the Groq path always did) without touching the
    messages other providers in the chain receive."""
    if any(not isinstance(m.content, str) for m in messages):
        return messages
    roles = [m.type if m.type in ("system", "human") else "ai" for m in messages]
    ceiling = budget - _GROQ_REQUEST_MARGIN - max_tokens - _schema_tokens(kw)
    fitted = _fit_to_budget(list(zip(roles, (m.content for m in messages))), max_tokens,
                            max_input_tokens=ceiling, force=True)
    return [m.model_copy(update={"content": text}) for m, (_, text) in zip(messages, fitted)]


def gated_chat_openai(**kwargs) -> GatedChatOpenAI:
    kwargs.setdefault("max_retries", 2)  # GatedChatOpenAI retries transient errors itself
    return GatedChatOpenAI(**kwargs)


def _openai_compatible(model: str, temperature: float, max_tokens: int | None = None):
    s = get_settings()
    return gated_chat_openai(
        model=model,
        api_key=s.llm_api_key,
        base_url=s.llm_base_url,
        temperature=temperature,
        max_tokens=max(max_tokens or 0, _OPENAI_MIN_MAX_TOKENS),
        timeout=180,
        default_headers={"User-Agent": "animind/1.0"},
    )


def _groq(model: str, temperature: float, api_key: str | None = None, max_tokens: int | None = None) -> ChatGroq:
    s = get_settings()
    if getattr(s, "llm_provider", "groq") == "openai":
        return _openai_compatible(model, temperature, max_tokens)
    kwargs: dict = {}
    if max_tokens:
        kwargs["max_tokens"] = max_tokens
    return ChatGroq(
        model=model,
        api_key=api_key or s.groq_api_key,
        temperature=temperature,
        **_LLM_KWARGS,
        **kwargs,
    )


_GROQ_RING: itertools.cycle | None = None
_GROQ_RING_KEYS: tuple[str, ...] = ()


def _groq_keys() -> tuple[str, ...]:
    """Every configured Groq API key (primary first, then the backup)."""
    s = get_settings()
    keys = [s.groq_api_key]
    if s.groq_api_key_backup:
        keys.append(s.groq_api_key_backup)
    return tuple(k for k in keys if k)


def _next_groq_key(exclude: frozenset[str] = frozenset()) -> str | None:
    """Next round-robin Groq key not in ``exclude`` (keys that hit a hard cap /
    rate limit for the current request), or None when every configured key is
    excluded. Rotation spreads the daily token quota evenly across all keys
    instead of draining the primary first and only falling over to the backup
    once the primary is exhausted."""
    global _GROQ_RING, _GROQ_RING_KEYS
    keys = _groq_keys()
    if not keys:
        return None
    if keys != _GROQ_RING_KEYS:
        _GROQ_RING_KEYS = keys
        _GROQ_RING = itertools.cycle(keys)
    assert _GROQ_RING is not None
    for _ in range(len(keys)):
        candidate = next(_GROQ_RING)
        if candidate not in exclude:
            return candidate
    return None


def _is_groq_chat(llm) -> bool:
    return isinstance(llm, ChatGroq)


def with_groq_key(llm, api_key: str) -> ChatGroq:
    """Rebuild a Groq client with the same model/temperature/max_tokens as
    ``llm`` but bound to ``api_key``. Used to move a request off a key that just
    hit a rate cap without changing the model or output budget."""
    model = getattr(llm, "model_name", None) or getattr(llm, "model", None) or ""
    return _groq(
        model,
        getattr(llm, "temperature", 0.6),
        api_key=api_key,
        max_tokens=getattr(llm, "max_tokens", None) or None,
    )


def router_llm(
    model: str,
    temperature: float = 0.2,
    *,
    max_tokens: int | None = None,
):
    """AgentRouter (OpenAI-compatible) client for ``model`` — a separate, paid
    quota that keeps the pipeline alive once the Groq free-tier daily caps are
    gone. Returns None when no model or router key is configured."""
    s = get_settings()
    if not model or not s.router_api_key:
        return None
    from langchain_openai import ChatOpenAI

    kwargs: dict = {}
    if max_tokens:
        kwargs["max_tokens"] = max_tokens
    return ChatOpenAI(
        model=model,
        api_key=s.router_api_key,
        base_url=s.router_base_url,
        temperature=temperature,
        timeout=120,
        default_headers={"User-Agent": "animind/1.0"},
        **kwargs,
    )


def tpd_router_llm(temperature: float = 0.2, *, max_tokens: int | None = None):
    """The last-resort router model for daily-cap dead-ends: premium_model when
    set, else the explicit router_fallback_model. None disables the router
    tier."""
    s = get_settings()
    model = s.premium_model or s.router_fallback_model or ""
    return router_llm(model, temperature=temperature, max_tokens=max_tokens)


# Hard ceiling Groq's free tier enforces per request (input + reserved output).
_GROQ_REQUEST_CAP = 8000
# Stay well under the cap — the tokenizer estimate can undercount by ~5-8%
# and some models use a non-standard tokenizer. A larger margin prevents 413s
# (an oversized request costs a full failed round-trip and can be misread as a
# rate limit because Groq labels it rate_limit_exceeded/TPM).
_GROQ_REQUEST_MARGIN = 700
# Rough bytes/token ratio used only when tiktoken is unavailable.
_BYTES_PER_TOKEN = 4

# Section headers that mark droppable few-shot/example tails of system
# prompts. When a request is over budget, everything from the FIRST matching
# header is cut — the core rules above them always stay.
_SYSTEM_DROP_HEADERS = (
    "MOTION FEW-SHOT",
    "QUALITY PATTERNS",
    "QUALITY FEW-SHOT PATTERNS",
    "FEW-SHOT EXAMPLES",
    "FEW-SHOT EXAMPLE",
    "COMPACT EXAMPLE",
    "EXAMPLE 1",
    "EXAMPLE 2",
)


def _is_oversized_request(exc: Exception) -> bool:
    """True when Groq rejected the request itself as too large (HTTP 413 /
    'Request too large for model ... on tokens per minute'). Waiting cannot
    fix this — only shrinking the payload can."""
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    if status == 413:
        return True
    text = str(exc).lower()
    return "request too large" in text or "too large for model" in text


def _shrink_system_text(text: str) -> str:
    """Level-1 shrink: drop the few-shot/example tail of a system prompt.
    Returns the text unchanged when no droppable section header is found."""
    cut = len(text)
    for header in _SYSTEM_DROP_HEADERS:
        idx = text.find(header)
        if idx != -1:
            cut = min(cut, idx)
    if cut >= len(text):
        return text
    return text[:cut].rstrip() + "\n"


def _estimate_tokens(text: str) -> int:
    """Best-effort token estimate. Prefers tiktoken when present, otherwise
    falls back to a bytes/4 heuristic with headroom. Groq uses a tokenizer
    close to cl100k_base but not identical, so we add a safety factor."""
    try:
        import tiktoken

        enc = tiktoken.get_encoding("cl100k_base")
        return int(len(enc.encode(text)) * 1.08)
    except Exception:  # noqa: BLE001
        return int(len(text) / _BYTES_PER_TOKEN)


def _fit_to_budget(
    messages: list[tuple[str, str]],
    max_tokens: int,
    *,
    max_input_tokens: int | None = None,
    extra_input_tokens: int = 0,
    force: bool = False,
) -> list[tuple[str, str]]:
    """Shrink messages so (input + extra_input_tokens + max_tokens) stays under
    Groq's per-request cap. extra_input_tokens covers request payload the
    caller adds outside the messages (e.g. the JSON response schema).

    Shrink order (cheapest quality loss first):
      1. Drop few-shot/example sections from system prompts (_shrink_system_text).
      2. Hard-trim system prompts, keeping the head (core rules live there).
      3. Middle-cut the FINAL human turn — its head (title/narration/visual) and
         tail (error/feedback) are the high-value parts, so each keeps a
         proportional share of the budget and only the middle is cut.
    Returns the input unchanged when it already fits.
    """
    if not messages or not (force or _uses_groq()):
        return messages
    ceiling = max_input_tokens or (_GROQ_REQUEST_CAP - _GROQ_REQUEST_MARGIN - max_tokens - extra_input_tokens)
    ceiling = max(128, ceiling)

    def _total(msgs: list[tuple[str, str]]) -> int:
        return sum(_estimate_tokens(text) for _, text in msgs)

    out = list(messages)
    if _total(out) <= ceiling:
        return out

    # Level 1: drop few-shot/example tails from system turns.
    out = [(role, _shrink_system_text(text) if role == "system" else text) for role, text in out]
    if _total(out) <= ceiling:
        return out

    # Level 2: hard-trim system turns (head-first — the core rules lead).
    human_tokens = sum(_estimate_tokens(text) for role, text in out if role == "human")
    # Reserve at least half the ceiling for the human turn when it carries
    # the task payload; the system floor keeps core rules alive.
    human_share = min(human_tokens, max(64, ceiling // 2))
    sys_budget = max(64, ceiling - human_share)
    sys_texts = [text for role, text in out if role == "system"]
    sys_total = sum(_estimate_tokens(text) for text in sys_texts)
    if sys_total > sys_budget and sys_texts:
        shrunk = []
        for role, text in out:
            if role != "system":
                shrunk.append((role, text))
                continue
            share = max(64, int(sys_budget * _estimate_tokens(text) / sys_total))
            keep_bytes = share * _BYTES_PER_TOKEN
            if len(text) > keep_bytes:
                shrunk.append((role, text[:keep_bytes] + "\n…[system prompt truncated to fit token budget]"))
            else:
                shrunk.append((role, text))
        out = shrunk
        if _total(out) <= ceiling:
            return out

    # Level 3: middle-cut the final human turn (head + tail survive).
    human_idx = None
    for i, (role, _) in enumerate(out):
        if role == "human":
            human_idx = i
    if human_idx is None:
        return out
    fixed_tokens = sum(_estimate_tokens(text) for i, (role, text) in enumerate(out) if i != human_idx)
    human_text = out[human_idx][1]
    budget = max(64, ceiling - fixed_tokens)
    keep = budget * _BYTES_PER_TOKEN
    head_bytes = int(keep * 0.6)
    tail_bytes = max(head_bytes, keep - head_bytes)
    if len(human_text) <= keep:
        return out
    if len(human_text) <= head_bytes + tail_bytes + 8:
        trimmed = human_text[:head_bytes] + "\n…[content trimmed to fit token budget]"
    else:
        trimmed = (
            human_text[:head_bytes]
            + "\n…[content trimmed to fit token budget]…\n"
            + human_text[len(human_text) - tail_bytes:]
        )
    out[human_idx] = (out[human_idx][0], trimmed)
    return out


def _backup_groq(
    model: str,
    temperature: float,
    max_tokens: int | None = None,
) -> ChatGroq | None:
    """A Groq client bound to the backup API key, or None if unset."""
    s = get_settings()
    if not s.groq_api_key_backup:
        return None
    if max_tokens is None:
        max_tokens = _CODER_MAX_TOKENS if model == s.coder_model else _PLANNER_MAX_TOKENS
    return _groq(model, temperature, api_key=s.groq_api_key_backup, max_tokens=max_tokens)


@lru_cache
def _planner_llm_for(model: str) -> ChatGroq:
    return _groq(model, 0.6, max_tokens=_PLANNER_MAX_TOKENS)


def planner_llm() -> ChatGroq:
    return _planner_llm_for(get_settings().planner_model)


def _coder_lead() -> dict | None:
    raw = getattr(get_settings(), "coder_lead", "") or ""
    try:
        entry = json.loads(raw) if raw.strip() else None
    except ValueError:
        logger.warning("ANIMIND_CODER_LEAD is not valid JSON; ignoring it")
        return None
    if isinstance(entry, dict) and all(entry.get(key) for key in ("base_url", "api_key", "model")):
        return entry
    return None


def _coding_client(model: str, temperature: float, max_tokens: int):
    """The coder's client: its lead provider first when one is configured, then
    the main provider with the configured coder model, then llm_fallbacks."""
    s = get_settings()
    lead = _coder_lead() if getattr(s, "llm_provider", "groq") == "openai" else None
    if lead is None:
        return _groq(model, temperature, max_tokens=max_tokens)
    main = {"base_url": s.llm_base_url, "api_key": s.llm_api_key, "model": model,
            "max_tokens": max(max_tokens, _OPENAI_MIN_MAX_TOKENS)}
    return gated_chat_openai(
        model=lead["model"], api_key=lead["api_key"], base_url=lead["base_url"],
        temperature=temperature, max_tokens=lead.get("max_tokens") or max_tokens,
        timeout=180, default_headers={"User-Agent": "animind/1.0"}, chain_extra=[main],
        token_budget=lead.get("token_budget"),
    )


@lru_cache
def _coder_llm_for(model: str) -> ChatGroq:
    return _coding_client(model, 0.3, _CODER_MAX_TOKENS)


def coder_llm() -> ChatGroq:
    return _coder_llm_for(get_settings().coder_model)


@lru_cache
def _spec_llm_for(model: str) -> ChatGroq:
    return _coding_client(model, 0.4, _SPEC_MAX_TOKENS)


def spec_llm() -> ChatGroq:
    """LLM for declarative SceneSpec generation: same model as codegen but a
    smaller output reservation, because spec JSON is far more compact than
    Python source and the request also carries the JSON schema."""
    return _spec_llm_for(get_settings().coder_model)


def fixer_llm(attempt: int) -> ChatGroq:
    """Temperature drops as retries accumulate: explore early, exploit late."""
    s = get_settings()
    temp = max(0.0, 0.4 - 0.1 * attempt)
    return _groq(s.fixer_model, temp, max_tokens=_FIXER_MAX_TOKENS)


@lru_cache
def _fallback_llm_for(model: str, temperature: float) -> ChatGroq:
    return _groq(model, temperature, max_tokens=_CODER_MAX_TOKENS)


def fallback_llm(temperature: float = 0.3) -> ChatGroq:
    return _fallback_llm_for(get_settings().fallback_model, temperature)


def premium_llm(temperature: float = 0.2):
    """Optional surgical router model for hard continuity/QA repairs."""
    s = get_settings()
    if not s.premium_model:
        return None
    return router_llm(s.premium_model, temperature=temperature)
