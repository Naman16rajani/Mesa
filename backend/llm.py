"""Centralized LLM helpers — all agent LLM calls go through here.

Provides two async functions that wrap litellm with:
- Automatic model selection from llm_config
- Automatic API-key resolution from environment
- asyncio.wait_for timeout
- RateLimitError retries: use provider-recommended delay (e.g. Gemini free tier) or backoff
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re

import litellm
from litellm import RateLimitError

from llm_config import PROVIDER_API_KEY_MAP, config
from logging_config import caller_context


def _patch_litellm_usage_perplexity_cost() -> None:
    """Perplexity returns usage.cost as a dict (e.g. total_cost); LiteLLM types it as float.

    That mismatch triggers PydanticSerializationUnexpectedValue when Usage is serialized.
    Coerce dict -> total_cost float on Usage construction.
    """
    from litellm.types.utils import Usage

    _orig = Usage.__init__

    def _coerce_cost(value):
        if value is None:
            return None
        if isinstance(value, dict):
            total = value.get("total_cost")
            return float(total) if total is not None else None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _wrapped(self, *args, **kwargs):
        if "cost" in kwargs:
            kwargs["cost"] = _coerce_cost(kwargs["cost"])
        _orig(self, *args, **kwargs)
        c = getattr(self, "cost", None)
        if isinstance(c, dict):
            fixed = _coerce_cost(c)
            if fixed is not None:
                setattr(self, "cost", fixed)

    Usage.__init__ = _wrapped  # type: ignore[method-assign]


_patch_litellm_usage_perplexity_cost()

_log = logging.getLogger("mesa.llm")

_RATE_LIMIT_MAX_ATTEMPTS = 3
# When the API does not embed a retry delay, use exponential-ish backoff (seconds).
_RATE_LIMIT_FALLBACK_BACKOFFS = (1.0, 4.0, 8.0)
# Clamp parsed delays so a buggy message cannot sleep forever.
_RATE_LIMIT_WAIT_MIN = 0.5
_RATE_LIMIT_WAIT_MAX = 120.0

_RETRY_IN_MESSAGE_RE = re.compile(r"Please retry in ([\d.]+)\s*s", re.IGNORECASE)
_RETRY_DELAY_JSON_RE = re.compile(r'"retryDelay"\s*:\s*"(\d+)s"', re.IGNORECASE)


def _rate_limit_wait_seconds(exc: RateLimitError, attempt_index: int) -> float:
    """Seconds to sleep before retrying after a rate limit.

    Prefers Gemini-style hints in the error body/message, then HTTP Retry-After.
    Falls back to _RATE_LIMIT_FALLBACK_BACKOFFS[attempt_index].
    """
    text = str(exc)
    m = _RETRY_IN_MESSAGE_RE.search(text)
    if m:
        return max(_RATE_LIMIT_WAIT_MIN, min(float(m.group(1)), _RATE_LIMIT_WAIT_MAX))
    m = _RETRY_DELAY_JSON_RE.search(text)
    if m:
        return max(_RATE_LIMIT_WAIT_MIN, min(float(m.group(1)), _RATE_LIMIT_WAIT_MAX))
    http_resp = exc.response
    if http_resp is not None:
        ra = http_resp.headers.get("Retry-After") or http_resp.headers.get("retry-after")
        if ra is not None:
            try:
                return max(_RATE_LIMIT_WAIT_MIN, min(float(ra), _RATE_LIMIT_WAIT_MAX))
            except ValueError:
                pass
    idx = min(attempt_index, len(_RATE_LIMIT_FALLBACK_BACKOFFS) - 1)
    return _RATE_LIMIT_FALLBACK_BACKOFFS[idx]


def _effective_temperature(model: str, temperature: float) -> float:
    """Google recommends temperature=1.0 for Gemini 3; lower values trigger warnings and bad behavior."""
    if "gemini-3" in model.lower():
        return 1.0
    return temperature


def total_tokens_from_response(resp) -> int:
    """Best-effort total_tokens from a litellm ModelResponse."""
    usage = getattr(resp, "usage", None)
    if usage is None:
        return 0
    total = getattr(usage, "total_tokens", None)
    if total is not None:
        try:
            return int(total)
        except (TypeError, ValueError):
            pass
    pt = getattr(usage, "prompt_tokens", None) or 0
    ct = getattr(usage, "completion_tokens", None) or 0
    try:
        return int(pt) + int(ct)
    except (TypeError, ValueError):
        return 0


def get_api_key(model: str) -> str | None:
    """Resolve the environment-variable API key for a litellm model string.

    Provider prefix is the part before the first '/' (e.g. "openai" from
    "openai/gpt-4o").  Models without a prefix (e.g. "dall-e-3") default
    to the OpenAI key.
    """
    provider = model.split("/")[0] if "/" in model else "openai"
    env_var = PROVIDER_API_KEY_MAP.get(provider)
    if env_var is None:
        return None
    return os.environ.get(env_var, "")


async def acompletion(
    *,
    messages: list[dict],
    temperature: float = 0.3,
    max_tokens: int | None = None,
    timeout: float = 600.0,
    model_override: str | None = None,
    **kwargs,
):
    """Text completion using the configured model.

    Returns:
        (response, total_tokens) from the provider usage block when available.

    Args:
        messages: Chat messages list.
        temperature: Sampling temperature.
        max_tokens: Optional token cap.
        timeout: asyncio timeout in seconds.
        model_override: Use a specific model instead of the configured default
                        (needed for AEO multi-model checks).
        **kwargs: Forwarded to litellm.acompletion.
    """
    model = model_override or config.text_model
    api_key = get_api_key(model)

    kw: dict = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        **kwargs,
    }
    kw["temperature"] = _effective_temperature(model, kw["temperature"])
    if api_key is not None:
        kw["api_key"] = api_key
    if max_tokens is not None:
        kw["max_tokens"] = max_tokens

    ctx = caller_context()
    _log.info(
        "LLM acompletion START | model=%s | messages=%s",
        model,
        json.dumps(messages, ensure_ascii=False),
        extra=dict(ctx),
    )
    resp = None
    for attempt in range(_RATE_LIMIT_MAX_ATTEMPTS):
        try:
            resp = await asyncio.wait_for(
                litellm.acompletion(**kw),
                timeout=timeout,
            )
            break
        except RateLimitError as exc:
            if attempt >= _RATE_LIMIT_MAX_ATTEMPTS - 1:
                _log.exception(
                    "LLM acompletion FAILED (rate limit, no retries left) | model=%s",
                    model,
                    extra=dict(ctx),
                )
                raise
            wait_s = _rate_limit_wait_seconds(exc, attempt)
            _log.warning(
                "LLM acompletion RateLimitError | model=%s | attempt=%s/%s | sleeping %.1fs",
                model,
                attempt + 1,
                _RATE_LIMIT_MAX_ATTEMPTS,
                wait_s,
                extra=dict(ctx),
            )
            await asyncio.sleep(wait_s)
        except Exception:
            _log.exception(
                "LLM acompletion FAILED | model=%s",
                model,
                extra=dict(ctx),
            )
            raise
    assert resp is not None
    try:
        choice0 = resp.choices[0]
        content = getattr(choice0.message, "content", None) or ""
        _log.info(
            "LLM acompletion DONE | model=%s | assistant_text=%s",
            model,
            content,
            extra=dict(ctx),
        )
    except (AttributeError, IndexError):
        _log.info(
            "LLM acompletion DONE | model=%s | raw_response=%r",
            model,
            resp,
            extra=dict(ctx),
        )
    return resp, total_tokens_from_response(resp)


async def aimage_generation(
    *,
    prompt: str,
    timeout: float = 180.0,
    **kwargs,
):
    """Image generation using the configured image model.

    Args:
        prompt: Image description / DALL-E prompt.
        timeout: asyncio timeout in seconds.
        **kwargs: Forwarded to litellm.aimage_generation (n, size, etc.).
    """
    model = config.image_model
    api_key = get_api_key(model)

    kw: dict = {
        "model": model,
        "prompt": prompt,
        **kwargs,
    }
    if api_key is not None:
        kw["api_key"] = api_key

    ctx = caller_context()
    _log.info(
        "LLM aimage_generation START | model=%s | prompt=%s",
        model,
        prompt,
        extra=dict(ctx),
    )
    resp = None
    for attempt in range(_RATE_LIMIT_MAX_ATTEMPTS):
        try:
            resp = await asyncio.wait_for(
                litellm.aimage_generation(**kw),
                timeout=timeout,
            )
            break
        except RateLimitError as exc:
            if attempt >= _RATE_LIMIT_MAX_ATTEMPTS - 1:
                _log.exception(
                    "LLM aimage_generation FAILED (rate limit, no retries left) | model=%s",
                    model,
                    extra=dict(ctx),
                )
                raise
            wait_s = _rate_limit_wait_seconds(exc, attempt)
            _log.warning(
                "LLM aimage_generation RateLimitError | model=%s | attempt=%s/%s | sleeping %.1fs",
                model,
                attempt + 1,
                _RATE_LIMIT_MAX_ATTEMPTS,
                wait_s,
                extra=dict(ctx),
            )
            await asyncio.sleep(wait_s)
        except Exception:
            _log.exception(
                "LLM aimage_generation FAILED | model=%s",
                model,
                extra=dict(ctx),
            )
            raise
    assert resp is not None
    _log.info(
        "LLM aimage_generation DONE | model=%s | response=%r",
        model,
        resp,
        extra=dict(ctx),
    )
    return resp
