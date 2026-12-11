"""Shared structured-output LLM call that survives Groq free-tier daily caps.

Every request is fitted to Groq's 8k per-request cap BEFORE the call: the JSON
schema counts toward input tokens, so it is passed to _fit_to_budget as
extra_input_tokens. On an oversized-request (413) rejection the payload is
shrunk further and retried instead of resubmitting the same bytes.

Daily-cap handling rotates requests round-robin across every configured Groq
key (so no single key drains first); a key that hits a rate cap is marked dead
for the rest of the request. When every Groq key is daily-capped, the request
escalates to the fallback model on a still-live key, then to the AgentRouter.
"""

import asyncio
import json
import logging

from app.config import get_settings
from app.pipeline.telemetry import record as _record_call

logger = logging.getLogger("animind.studio")


def _llm_max_tokens(model) -> int:
    from app.agents.llm import _PLANNER_MAX_TOKENS

    return getattr(model, "max_tokens", None) or _PLANNER_MAX_TOKENS


# Groq / provider wording for "the model's JSON did not pass schema validation".
_JSON_VALIDATION_HINTS = (
    "json_validate_failed",
    "failed to validate json",
    "failed_generation",
    "invalid json",
    "is not valid json",
    "does not conform",
    "could not be validated",
)


def _is_json_validation_error(message: str) -> bool:
    return any(hint in message for hint in _JSON_VALIDATION_HINTS)


# Appended to the last human turn after a JSON validation failure so later
# retries nudge the model toward a clean, schema-conforming response instead of
# resubmitting the identical prompt that just failed.
_JSON_REMEDIATION = (
    "\n\nREMINDER: respond with ONLY a single, well-formed JSON object that matches the "
    "schema exactly. No markdown, no code fences, no prose before or after the JSON, no "
    "trailing commas, no comments, and escape every quote/backslash inside strings."
)


def _append_remediation(messages: list[tuple[str, str]]) -> list[tuple[str, str]]:
    for i in range(len(messages) - 1, -1, -1):
        if messages[i][0] == "human":
            out = list(messages)
            role, text = out[i]
            out[i] = (role, text + _JSON_REMEDIATION)
            return out
    return messages


async def structured_call(
    model, messages, schema, attempts: int = 4, project_id: str | None = None,
    *, method: str = "json_schema",
):
    """Invoke with_structured_output with retries (json_schema method; Groq's
    tool-call method fails on nested schemas, and long generations occasionally
    emit invalid JSON).

    A JSON-schema validation failure is not retried with an identical payload
    forever: on the first occurrence the prompt is nudged toward a clean JSON
    reply, then the call escalates. Daily token caps rotate the request onto
    the other Groq key(s); if every Groq key is capped the call escalates to
    the fallback model and then the AgentRouter. The primary model keeps its
    remaining attempts afterwards in case the failure was transient.
    """
    from app.agents.llm import (
        _GROQ_REQUEST_CAP,
        _GROQ_REQUEST_MARGIN,
        _estimate_tokens,
        _fit_to_budget,
        _groq,
        _groq_keys,
        _is_groq_chat,
        _is_oversized_request,
        _next_groq_key,
        tpd_router_llm,
        with_groq_key,
    )

    settings = get_settings()
    max_tokens = _llm_max_tokens(model)
    # JSON mode asks the provider for an object and validates the result
    # locally. No response schema is transmitted in that mode.
    schema_tokens = (
        0 if method == "json_mode"
        else _estimate_tokens(json.dumps(getattr(schema, "model_json_schema", dict)()))
    )
    fitted = _fit_to_budget(messages, max_tokens, extra_input_tokens=schema_tokens)
    full_ceiling = _GROQ_REQUEST_CAP - _GROQ_REQUEST_MARGIN - max_tokens - schema_tokens

    model_name = getattr(model, "model_name", None) or getattr(model, "model", None) or str(model)
    groq = _is_groq_chat(model)
    dead_keys: set[str] = set()
    used_fallback_model = False
    used_router = False
    remediated = False
    last_err: Exception | None = None

    def _record(result, *, note: str | None = None):
        _record_call(
            model=model_name, result=result,
            latency_ms=int((asyncio.get_event_loop().time() - start) * 1000),
            project_id=project_id, note=note,
        )

    async def _try(client, *, output_method: str = method, note: str | None = None):
        result = await client.with_structured_output(schema, method=output_method).ainvoke(fitted)
        _record(result, note=note)
        return result

    async def _daily_cap_last_resorts():
        """Fallback model on a live Groq key, then AgentRouter, when every Groq
        key refused the request on its daily token cap. Returns the parsed
        result or None when nothing worked."""
        nonlocal used_fallback_model, used_router, last_err
        if not used_fallback_model and model_name != settings.fallback_model:
            used_fallback_model = True
            order = [k for k in _groq_keys() if k not in dead_keys] + [
                k for k in _groq_keys() if k in dead_keys
            ]
            for key in order:
                fb = _groq(
                    settings.fallback_model, 0.3, api_key=key, max_tokens=max_tokens
                )
                logger.warning(
                    "model %s hit its daily token cap on every key; trying fallback model %s",
                    model_name, settings.fallback_model,
                )
                try:
                    return await _try(fb, note="tpd-fallback")
                except Exception as fallback_error:  # noqa: BLE001
                    last_err = fallback_error
                    logger.warning(
                        "fallback model %s also failed: %s", settings.fallback_model, fallback_error
                    )
        if not used_router:
            router = tpd_router_llm(max_tokens=max_tokens)
            if router is not None:
                used_router = True
                logger.warning(
                    "every Groq key is daily-capped; trying AgentRouter last resort"
                )
                try:
                    # Function-calling is the most portable structured-output
                    # mechanism across the models an OpenAI-compatible router
                    # may expose.
                    return await _try(router, output_method="function_calling", note="tpd-router")
                except Exception as router_error:  # noqa: BLE001
                    last_err = router_error
                    logger.warning("AgentRouter last resort also failed: %s", router_error)
        return None

    for i in range(attempts):
        start = asyncio.get_event_loop().time()
        key: str | None = None
        try:
            if groq:
                key = _next_groq_key(exclude=frozenset(dead_keys))
                if key is None:
                    raise RuntimeError("no Groq key available for this request")
                result = await _try(with_groq_key(model, key))
            else:
                result = await _try(model)
            return result
        except Exception as e:  # noqa: BLE001
            last_err = e
            message = str(e).lower()
            # An oversized request never succeeds on retry — shrink and resend.
            if _is_oversized_request(e) and groq and i < attempts - 1:
                tighter = max(256, full_ceiling - 800 * (i + 1))
                refit = _fit_to_budget(fitted, max_tokens, max_input_tokens=tighter)
                if refit != fitted:
                    logger.warning(
                        "structured call oversized (attempt %s/%s); refitting payload",
                        i + 1, attempts,
                    )
                    fitted = refit
                    continue
            if _is_json_validation_error(message):
                # Help subsequent identical retries pass validation instead of
                # failing the same way every time.
                if not remediated:
                    remediated = True
                    fitted = _append_remediation(fitted)
            rate_hit = (
                "tokens per day" in message
                or "tpd" in message
                or "rate_limit" in message
                or "rate limit" in message
            )
            is_tpd = "tokens per day" in message or "tpd" in message
            if groq and key is not None and rate_hit:
                dead_keys.add(key)
                logger.warning(
                    "structured call (%s, attempt %s/%s): rotating off refused Groq key",
                    model_name, i + 1, attempts,
                )
            live = [k for k in _groq_keys() if k not in dead_keys]
            if (not groq or not live) and rate_hit:
                if not is_tpd and i < attempts - 1:
                    # Transient TPM-style limit on every key: let the SDK's own
                    # backoff cover the gap and retry on fresh keys next round.
                    logger.warning(
                        "structured call rate limited on every key (attempt %s/%s)",
                        i + 1, attempts,
                    )
                    dead_keys.clear()
                    continue
                if is_tpd:
                    result = await _daily_cap_last_resorts()
                    if result is not None:
                        return result
                raise
            logger.warning(
                "structured call failed (attempt %s/%s): %s", i + 1, attempts, e,
            )
            if i < attempts - 1:
                continue
            raise
    raise last_err  # type: ignore[misc]
