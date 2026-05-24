"""Cost tracker — aggregates LLM calls into CostEntry stream."""

from __future__ import annotations

from decimal import Decimal
from typing import Protocol, runtime_checkable

from copycake.domain.models import (
    Attribution,
    CostEntry,
    CostEntryID,
    LLMCallID,
    LLMCallMetadata,
)
from copycake.infra.ids import new_id


@runtime_checkable
class CostSink(Protocol):
    """Protocol for recording cost entries."""

    async def record(self, entry: CostEntry) -> None: ...


class CostTracker:
    """Aggregates LLM calls → CostEntry, writes to sink."""

    def __init__(self, sink: CostSink) -> None:
        self.sink = sink
        self._total_usd = Decimal("0")

    async def record_llm_call(
        self,
        *,
        metadata: LLMCallMetadata,
        attribution: Attribution,
    ) -> CostEntry:
        """Convert LLMCallMetadata → CostEntry and record."""
        llm_call_id = LLMCallID(new_id())
        entry = CostEntry(
            id=CostEntryID(new_id()),
            amount_usd=float(metadata.cost),
            currency="USD",
            incurred_at=metadata.finished_at,
            llm_call_id=llm_call_id,
            attribution=attribution,
        )
        await self.sink.record(entry)
        self._total_usd += metadata.cost
        return entry

    @property
    def total_usd(self) -> Decimal:
        return self._total_usd
