"""Init Author Screen — multi-step wizard."""

from __future__ import annotations

import asyncio
from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Input, Label, Static


class InitAuthorScreen(Screen):
    """Wizard: name → corpus path → confirm → progress → done."""

    BINDINGS = [
        Binding("escape", "app.pop_screen", "Back"),
        Binding("ctrl+s", "submit", "Initialize"),
    ]

    CSS = """
    InitAuthorScreen {
        align: center middle;
    }
    #form {
        width: 60;
        height: auto;
    }
    Label {
        margin-top: 1;
        color: $text-muted;
    }
    Input {
        margin-bottom: 0;
    }
    Button {
        width: 100%;
        margin-top: 1;
        border: tall $panel;
        background: $panel;
        color: $text;
    }
    Button:focus {
        border: tall $accent;
        background: $boost;
    }
    #status {
        margin-top: 1;
        height: auto;
        min-height: 3;
        color: $warning;
    }
    #status.success {
        color: $success;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with __import__("textual.containers", fromlist=["Vertical"]).Vertical(
            id="form"
        ):
            yield Label("Author name")
            yield Input(placeholder="e.g. Paul Graham", id="name_input")
            yield Label("Corpus JSONL path")
            yield Input(placeholder="/path/to/corpus.jsonl", id="corpus_input")
            yield Button("Initialize  [ctrl+s]", id="btn_init")
            yield Static("", id="status")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#name_input").focus()

    def action_submit(self) -> None:
        self._start_init()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn_init":
            self._start_init()

    def _start_init(self) -> None:
        name = self.query_one("#name_input", Input).value.strip()
        corpus_path = self.query_one("#corpus_input", Input).value.strip()
        status = self.query_one("#status", Static)

        if not name:
            status.update("Author name is required.")
            return
        if not corpus_path:
            status.update("Corpus path is required.")
            return

        path = Path(corpus_path)
        if not path.exists():
            status.update(f"File not found: {path}")
            return

        status.remove_class("success")
        status.update(f"Initializing '{name}'...")
        self.query_one("#btn_init").disabled = True

        async def _run() -> None:
            try:
                from copycake.app.commands.init_author import InitAuthorCommand
                from copycake.app.wiring import wire
                from copycake.tui.progress import TuiProgressSink

                progress = TuiProgressSink(self.query_one("#status", Static))
                progress.info(f"Reading corpus from {path.name}...")

                ctx = wire()
                cmd = InitAuthorCommand(
                    llm=ctx.llm,
                    repo=ctx.author_repo,
                    model_write=ctx.model_write,
                    model_learn=ctx.model_learn,
                )
                author = await cmd.execute(
                    name=name, corpus_path=path, progress=progress
                )
                self._on_done(author.slug)
            except Exception as e:
                self._on_error(str(e))

        asyncio.create_task(_run())

    def _on_done(self, slug: str) -> None:
        from copycake.tui.progress import TuiProgressSink

        status = self.query_one("#status", Static)
        TuiProgressSink(status).info(f"Done — author '{slug}' created.")
        status.add_class("success")
        self.query_one("#btn_init").disabled = False

    def _on_error(self, msg: str) -> None:
        from copycake.tui.progress import TuiProgressSink

        TuiProgressSink(self.query_one("#status", Static)).error(msg)
        self.query_one("#btn_init").disabled = False
