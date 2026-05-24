"""Anthropic SDK client — TextGenerator + JSONExtractor protocols.

Async, with exponential backoff retry and cost tracking.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, ClassVar

from anthropic import AsyncAnthropic
from pydantic import BaseModel

from copycake.domain.exceptions import LLMOutputError, LLMUnavailable

if TYPE_CHECKING:
    from copycake.domain.models import LLMCallMetadata


class AnthropicClient:
    """LLM client wrapping anthropic.AsyncAnthropic.

    Reads ANTHROPIC_API_KEY, ANTHROPIC_BASE_URL (or ANTHROPIC_API_BASE),
    and ANTHROPIC_MODEL from environment variables.

    Cost is computed from token counts using a simple per-model rate:
    fallback to $0 for unknown models (custom endpoints rarely report cost).
    """

    # Approximate per-model rates (input / output per 1M tokens)
    _RATES: ClassVar[dict[str, tuple[float, float]]] = {
        "claude-opus-4-6": (15.0, 75.0),
        "claude-sonnet-4-6": (3.0, 15.0),
        "claude-haiku-4-5-20251001": (0.80, 4.0),
    }

    def __init__(self, *, max_retries: int = 3) -> None:
        self.max_retries = max_retries
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        auth_token = os.environ.get("ANTHROPIC_AUTH_TOKEN", "")
        base_url = os.environ.get("ANTHROPIC_BASE_URL") or os.environ.get("ANTHROPIC_API_BASE")

        extra_headers: dict[str, str] = {}
        if auth_token:
            extra_headers["Authorization"] = f"Bearer {auth_token}"

        self.client = AsyncAnthropic(
            api_key=api_key if api_key else "sk-placeholder",
            base_url=base_url or None,
            default_headers=extra_headers or None,
        )

    def _estimate_cost(self, model: str, input_tokens: int, output_tokens: int) -> Decimal:
        """Estimate cost in USD from token counts."""
        base_model = model.split("/")[-1] if "/" in model else model
        rates = self._RATES.get(base_model)
        if rates is None:
            return Decimal("0")
        input_rate, output_rate = rates
        cost = (input_tokens / 1_000_000) * input_rate + (output_tokens / 1_000_000) * output_rate
        return Decimal(str(round(cost, 6)))

    async def _call(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Raw LLM call with retry. Returns (content, usage_dict)."""
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                kwargs: dict[str, Any] = {
                    "model": model,
                    "messages": messages,
                    "temperature": temperature,
                }
                if max_tokens:
                    kwargs["max_tokens"] = max_tokens
                else:
                    kwargs["max_tokens"] = 4000  # Anthropic SDK requires max_tokens

                response = await self.client.messages.create(**kwargs)
                content = " ".join(b.text for b in response.content if hasattr(b, "text"))
                input_tokens = getattr(response.usage, "input_tokens", 0)
                output_tokens = getattr(response.usage, "output_tokens", 0)
                usage = {
                    "model": model,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "cost": self._estimate_cost(model, input_tokens, output_tokens),
                }
                return content, usage
            except Exception as e:
                last_exc = e
                if attempt < self.max_retries - 1:
                    await __import__("asyncio").sleep(2**attempt)
        raise LLMUnavailable(f"LLM call failed after {self.max_retries} retries: {last_exc}")

    async def generate(
        self,
        prompt: str,
        *,
        model: str,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> tuple[str, LLMCallMetadata]:
        """Generate text response."""
        started = datetime.now(UTC)
        content, usage = await self._call(
            [{"role": "user", "content": prompt}],
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        finished = datetime.now(UTC)
        latency_ms = int((finished - started).total_seconds() * 1000)

        from copycake.domain.models import LLMCallMetadata

        metadata = LLMCallMetadata(
            model=usage["model"],
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
            latency_ms=latency_ms,
            cost=float(usage["cost"]),
            started_at=started,
            finished_at=finished,
        )
        return content, metadata

    async def extract[T: BaseModel](
        self,
        prompt: str,
        *,
        model: str,
        schema: type[T],
        temperature: float = 0.0,
    ) -> tuple[T, LLMCallMetadata]:
        """Extract structured JSON output matching the given Pydantic schema."""

        # First attempt
        content, metadata = await self.generate(prompt, model=model, temperature=temperature)
        try:
            result = _parse_json(content, schema)
            return result, metadata
        except Exception:
            # Retry with stricter prompt
            strict_prompt = (
                f"Return ONLY valid JSON matching this schema. No markdown, no explanation.\n\n"
                f"{prompt}"
            )
            content, metadata = await self.generate(
                strict_prompt, model=model, temperature=temperature
            )
            try:
                result = _parse_json(content, schema)
                return result, metadata
            except Exception as e:
                raise LLMOutputError(f"LLM output did not match schema: {content[:500]}") from e


def _parse_json[T: BaseModel](content: str, schema: type[T]) -> T:
    """Parse JSON from LLM response, handling markdown fences and trailing text."""
    import json as _json

    cleaned = content.strip()

    # Strip markdown code fences
    if "```" in cleaned:
        parts = cleaned.split("```")
        for part in parts:
            part = part.strip()
            if part.startswith("json"):
                part = part[4:].strip()
            if part and (part[0] in "{["):
                try:
                    return schema.model_validate_json(part)
                except Exception:
                    pass

    # Try direct parse
    try:
        return schema.model_validate_json(cleaned)
    except Exception:
        pass

    # Find JSON object/array boundary using json.JSONDecoder
    start = cleaned.find("{")
    if start < 0:
        start = cleaned.find("[")
    if start < 0:
        raise ValueError("No valid JSON found")

    decoder = _json.JSONDecoder()
    for i in range(start, len(cleaned)):
        if cleaned[i] in "{[":
            try:
                obj, end = decoder.raw_decode(cleaned, i)
                return schema.model_validate(obj)
            except Exception:
                continue

    raise ValueError("No valid JSON found")
