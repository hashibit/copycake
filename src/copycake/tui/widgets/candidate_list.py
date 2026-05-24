"""Candidate List widget — display TopicCandidate items with multi-select."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Container, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Static

from copycake.domain.models import TopicCandidate


class CandidateListScreen(ModalScreen):
    """Modal screen showing proposed candidates for user selection."""

    def __init__(self, candidates: list[TopicCandidate]) -> None:
        super().__init__()
        self.candidates = candidates
        self._selected: list[bool] = [True] * len(candidates)

    def compose(self) -> ComposeResult:
        yield Static("\nSelect articles to generate (at least 1):\n", id="header")
        with Vertical(id="candidates"):
            for i, cand in enumerate(self.candidates):
                with Container(id=f"cand_{i}"):
                    yield Checkbox(
                        f"{cand.topic} — {cand.angle}",
                        value=True,
                        id=f"check_{i}",
                    )
                    yield Static(f"  Audience: {cand.target_audience}", id=f"aud_{i}")
                    yield Static(f"  {cand.rationale}", id=f"rat_{i}")
        yield Button("Confirm", id="btn_confirm", variant="primary")
        yield Button("Cancel", id="btn_cancel", variant="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn_confirm":
            chosen = [self.candidates[i] for i in range(len(self.candidates)) if self._selected[i]]
            if not chosen:
                return  # Require at least one
            self.dismiss(chosen)
        elif event.button.id == "btn_cancel":
            self.dismiss([])

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        idx = int(event.checkbox.id.split("_")[1])
        self._selected[idx] = event.value

    CSS = """
        ModalScreen {
            align: center middle;
        }
        #candidates {
            width: 90%;
            height: 70%;
            border: solid gray;
            padding: 1;
        }
        Container {
            margin: 1 0;
        }
        Button {
            margin: 1;
            width: 40%;
        }
    """
