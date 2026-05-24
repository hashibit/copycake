"""TUI progress sink — streams stage updates into a Static widget."""

from __future__ import annotations

from datetime import UTC, datetime

from textual.widgets import Static

_STAGE_LABELS: dict[str, str] = {
    "derive_cleaning_rules": "Deriving cleaning rules",
    "pick_core_samples":     "Picking core samples",
    "propose_topics":        "Proposing topics",
    "generate_draft":        "Generating draft",
    "rewrite_draft":         "Rewriting draft",
    "translate_article":     "Translating",
}


class TuiProgressSink:
    """Appends human-readable stage lines into a Textual Static widget.

    Designed for use inside asyncio tasks (same event loop as Textual),
    so widget.update() is called directly without call_from_thread.
    """

    def __init__(self, widget: Static) -> None:
        self._widget = widget
        self._lines: list[str] = []
        self._started: dict[str, datetime] = {}

    def _flush(self) -> None:
        self._widget.update("\n".join(self._lines))

    async def on_stage_start(self, stage) -> None:
        self._started[stage.value] = datetime.now(UTC)
        label = _STAGE_LABELS.get(stage.value, stage.value)
        self._lines.append(f"  ⋯  {label}...")
        self._flush()

    async def on_stage_finish(self, stage, *, cost) -> None:
        label = _STAGE_LABELS.get(stage.value, stage.value)
        started = self._started.get(stage.value)
        elapsed = (
            f"  {(datetime.now(UTC) - started).total_seconds():.1f}s"
            if started else ""
        )
        cost_str = f"  ${float(cost):.4f}" if cost else ""

        # Replace the matching pending line in-place
        for i in range(len(self._lines) - 1, -1, -1):
            if f"⋯  {label}" in self._lines[i]:
                self._lines[i] = f"  ✓  {label}{cost_str}{elapsed}"
                break
        self._flush()

    async def on_llm_call(self, metadata) -> None:
        pass

    async def on_cleaning_article(self, current: int, total: int, title: str | None) -> None:
        pass

    def info(self, msg: str) -> None:
        """Append a plain informational line."""
        self._lines.append(f"     {msg}")
        self._flush()

    def error(self, msg: str) -> None:
        self._lines.append(f"  ✗  {msg}")
        self._flush()

    def clear(self) -> None:
        self._lines.clear()
        self._flush()
