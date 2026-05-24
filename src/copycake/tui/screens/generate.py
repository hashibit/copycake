"""Generate Screen — input → generate → output."""

from __future__ import annotations

import asyncio

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Input, Label, Static, TextArea


class GenerateScreen(Screen):
    """Article generation flow."""

    BINDINGS = [
        Binding("escape", "app.pop_screen", "Back"),
        Binding("ctrl+s", "submit", "Generate"),
    ]

    CSS = """
    GenerateScreen {
        align: center middle;
    }
    #form {
        width: 70;
        height: auto;
    }
    Label {
        margin-top: 1;
        color: $text-muted;
    }
    Input {
        margin-bottom: 0;
    }
    TextArea {
        height: 10;
        margin-bottom: 0;
        border: tall $panel;
    }
    TextArea:focus {
        border: tall $accent;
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
            yield Label("Author slug  (leave empty for first)")
            yield Input(placeholder="e.g. paul-graham", id="author_input")
            yield Label("Raw material  (or @/path/to/file.txt)")
            yield TextArea(id="material_input")
            yield Button("Generate  [ctrl+s]", id="btn_generate")
            yield Static("", id="status")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#author_input").focus()

    def action_submit(self) -> None:
        self._start_generate()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn_generate":
            self._start_generate()

    def _start_generate(self) -> None:
        author = self.query_one("#author_input", Input).value.strip()
        raw_input = self.query_one("#material_input", TextArea).text.strip()
        status = self.query_one("#status", Static)

        if raw_input.startswith("@"):
            from pathlib import Path

            p = Path(raw_input[1:].strip())
            if p.exists():
                raw_input = p.read_text(encoding="utf-8")
            else:
                status.update(f"File not found: {p}")
                return

        if len(raw_input) < 500:
            status.update(f"Input too thin: {len(raw_input)} chars (need ≥500)")
            return

        status.remove_class("success")
        status.update("Generating...")
        self.query_one("#btn_generate").disabled = True

        async def _run() -> None:
            try:
                from copycake.app.commands.generate import GenerateCommand
                from copycake.app.wiring import wire, wire_for_article
                from copycake.domain.models import AuthorID
                from copycake.services.corpus_loader import CorpusLoader
                from copycake.tui.progress import TuiProgressSink

                progress = TuiProgressSink(self.query_one("#status", Static))

                progress.info("Loading authors...")
                ctx = wire()
                authors = await ctx.author_repo.list_authors()
                if not authors:
                    progress.error("No authors found. Run 'copycake init' first.")
                    self._on_error("")
                    return

                selected = (
                    next((a for a in authors if a.slug == author), None)
                    if author
                    else authors[0]
                )
                if not selected:
                    progress.error(f"Author '{author}' not found.")
                    self._on_error("")
                    return

                progress.info(
                    f"Author: {selected.name}  ({selected.preferred_language})"
                )
                progress.info("Loading corpus and stats...")

                ctx = wire_for_article(ctx, slug=selected.slug)
                corpus_loader = CorpusLoader(ctx.author_repo)
                cmd = GenerateCommand(
                    llm=ctx.llm,
                    author_repo=ctx.author_repo,
                    article_repo=ctx.article_repo,
                    corpus_loader=corpus_loader,
                    model_write=ctx.model_write,
                    model_learn=ctx.model_learn,
                )
                progress.info("Proposing topics…")
                candidates = await cmd.propose(raw_input=raw_input)
                progress.info(
                    f"Topic: {candidates[0].topic}"
                )

                results = await cmd.execute(
                    author_id=AuthorID(selected.slug),
                    author_slug=selected.slug,
                    raw_input=raw_input,
                    chosen=[candidates[0]],
                    progress=progress,
                )

                lines = []
                for article in results:
                    if article.draft_markdown:
                        lines.append(
                            f"copycake-data/authors/{selected.slug}/articles/{article.id}/draft.md"
                            f"  ({article.draft_word_count} words)"
                        )
                    else:
                        lines.append(f"FAILED: {article.status}")

                self._on_done("\n".join(lines))
            except Exception as e:
                self._on_error(str(e))

        asyncio.create_task(_run())

    def _on_done(self, msg: str) -> None:
        from copycake.tui.progress import TuiProgressSink

        status = self.query_one("#status", Static)
        if msg:
            TuiProgressSink(status).info(msg)
        status.add_class("success")
        self.query_one("#btn_generate").disabled = False

    def _on_error(self, msg: str) -> None:
        from copycake.tui.progress import TuiProgressSink

        status = self.query_one("#status", Static)
        if msg:
            TuiProgressSink(status).error(msg)
        self.query_one("#btn_generate").disabled = False
