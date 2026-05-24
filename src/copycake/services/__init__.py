"""Service layer protocols — ProgressSink."""

from __future__ import annotations

from decimal import Decimal
from typing import Protocol, runtime_checkable

from copycake.domain.models import LLMCallMetadata, LLMCallStage


@runtime_checkable
class ProgressSink(Protocol):
    """Unidirectional: service → TUI. Fire-and-forget progress notifications."""

    async def on_stage_start(self, stage: LLMCallStage) -> None: ...
    async def on_stage_finish(self, stage: LLMCallStage, *, cost: float | Decimal) -> None: ...
    async def on_llm_call(self, metadata: LLMCallMetadata) -> None: ...
    async def on_cleaning_article(self, current: int, total: int, title: str | None) -> None: ...
