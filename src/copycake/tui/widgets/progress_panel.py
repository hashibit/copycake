"""Progress Panel widget — implements ProgressSink protocol for TUI display."""

from __future__ import annotations

from decimal import Decimal

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Label, Static

from copycake.domain.models import LLMCallMetadata, LLMCallStage
from copycake.services import ProgressSink

_STAGE_LABELS = {
    LLMCallStage.DERIVE_CLEANING_RULES: "Deriving cleaning rules",
    LLMCallStage.PICK_CORE_SAMPLES: "Picking core samples",
    LLMCallStage.PROPOSE_TOPICS: "Proposing topics",
    LLMCallStage.GENERATE_DRAFT: "Generating draft",
    LLMCallStage.REWRITE_DRAFT: "Rewriting draft",
}


class ProgressPanel(Vertical, ProgressSink):
    """TUI widget implementing ProgressSink — shows stage progress + live cost."""

    DEFAULT_CSS = """
        ProgressPanel {
            border: solid gray;
            padding: 1;
        }
    """

    def __init__(self) -> None:
        super().__init__()
        self._stages: dict[LLMCallStage, str] = {}
        self._total_cost = Decimal("0")

    def compose(self) -> ComposeResult:
        yield Label("Progress:", id="progress_label")
        yield Static("", id="stage_status")
        yield Static("", id="cost_status")

    async def on_stage_start(self, stage: LLMCallStage) -> None:
        self._stages[stage] = "[~] running"
        self._update_display()

    async def on_stage_finish(self, stage: LLMCallStage, *, cost: float | Decimal) -> None:
        cost_val = Decimal(str(cost)) if isinstance(cost, float) else cost
        self._stages[stage] = f"[✓] done (+${cost_val:.4f})"
        self._total_cost += cost_val
        self._update_display()

    async def on_llm_call(self, metadata: LLMCallMetadata) -> None:
        pass  # Already covered by stage events

    async def on_cleaning_article(self, current: int, total: int, title: str | None) -> None:
        pass

    def _update_display(self) -> None:
        lines = []
        for stage, status in self._stages.items():
            label = _STAGE_LABELS.get(stage, stage.value)
            lines.append(f"  {label}: {status}")
        lines.append(f"\n  Total cost: ${self._total_cost:.4f}")

        status_widget = self.query_one("#stage_status", Static)
        status_widget.update("\n".join(lines))

        cost_widget = self.query_one("#cost_status", Static)
        cost_widget.update(f"Total: ${self._total_cost:.4f}")
