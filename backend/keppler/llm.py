"""Thin wrapper over the Anthropic SDK: schema-constrained JSON calls, caching and usage tracking."""
from __future__ import annotations

import json
import threading
from typing import Any

import anthropic

from .cache import DiskCache, stable_hash
from .config import API_MAX_RETRIES, PRICES, PROMPT_VERSION, READER_MODEL

_client: anthropic.Anthropic | None = None
_cache = DiskCache("llm")
_usage_lock = threading.Lock()
usage: dict[str, dict[str, int]] = {}


class LLMError(RuntimeError):
    pass


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        # The SDK retries 408/409/429/5xx and connection errors with exponential backoff.
        _client = anthropic.Anthropic(max_retries=API_MAX_RETRIES)
    return _client


def obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    """JSON-schema object with every property required and no extras (what structured outputs expects)."""
    return {"type": "object", "properties": props,
            "required": list(props) if required is None else required,
            "additionalProperties": False}


def arr(items: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": items}


STR = {"type": "string"}
INT = {"type": "integer"}
NUM = {"type": "number"}


def _record(model: str, u: Any) -> None:
    with _usage_lock:
        m = usage.setdefault(model, {"input": 0, "output": 0, "cache_read": 0, "calls": 0})
        m["input"] += (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0)
        m["output"] += u.output_tokens or 0
        m["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
        m["calls"] += 1


def cost_usd(u: dict[str, dict[str, int]] | None = None) -> float:
    total = 0.0
    for model, m in (u or usage).items():
        pin, pout = PRICES.get(model, (0.0, 0.0))
        total += (m["input"] + 0.1 * m.get("cache_read", 0)) * pin / 1e6 + m["output"] * pout / 1e6
    return round(total, 4)


def structured(*, model: str, system: str | list[str], content: list[dict[str, Any]] | str, schema: dict[str, Any],
               max_tokens: int = 16000, effort: str | None = None) -> dict[str, Any]:
    """One Messages call whose reply must be JSON matching `schema`. Cached on disk by its inputs.

    `system` may be a list of text blocks: put the parts shared by many calls first (instructions, then the
    book outline). The last block carries the prompt-cache breakpoint, so the shared prefix is cached
    across calls; per-call material goes in `content`."""
    key = stable_hash({"v": PROMPT_VERSION, "model": model, "system": system, "content": content,
                       "schema": schema, "effort": effort})
    hit = _cache.get(key)
    if hit is not None:
        return hit

    output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": schema}}
    if effort:
        output_config["effort"] = effort
    parts = [system] if isinstance(system, str) else list(system)
    system_blocks: list[dict[str, Any]] = [{"type": "text", "text": t} for t in parts]
    system_blocks[-1]["cache_control"] = {"type": "ephemeral"}
    kwargs: dict[str, Any] = dict(
        model=model, max_tokens=max_tokens,
        system=system_blocks,
        messages=[{"role": "user", "content": content}],
        output_config=output_config,
    )
    try:
        if model == READER_MODEL and model.startswith(("claude-opus-5", "claude-sonnet-5-5", "claude-fable")):
            # Server-side fallback: if a safety classifier declines, the API retries on a fallback model.
            resp = client().beta.messages.create(**kwargs, betas=["server-side-fallback-2026-07-01"],
                                                 fallbacks="default")
        else:
            resp = client().messages.create(**kwargs)
    except anthropic.AuthenticationError as e:
        raise LLMError("No valid Anthropic credentials. Set ANTHROPIC_API_KEY in backend/.env.") from e
    except anthropic.RateLimitError as e:
        raise LLMError("Rate limited by the Anthropic API even after retries; try again later.") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"Anthropic API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("Could not reach the Anthropic API (network).") from e

    _record(resp.model if resp.model in PRICES else model, resp.usage)
    if resp.stop_reason == "refusal":
        raise LLMError("The model declined this request.")
    if resp.stop_reason == "max_tokens":
        raise LLMError("Reply was cut off at max_tokens.")
    text = "".join(b.text for b in resp.content if b.type == "text")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"Reply was not valid JSON: {e}") from e
    _cache.put(key, data)
    return data
