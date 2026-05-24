"""Select Author Screen — list available authors."""

from __future__ import annotations

import asyncio

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Footer, Header, Label


class SelectAuthorScreen(Screen):
    """List initialized authors."""

    BINDINGS = [
        Binding("escape", "app.pop_screen", "Back"),
        Binding("j", "cursor_down", "Down", show=False),
        Binding("k", "cursor_up", "Up", show=False),
    ]

    CSS = """
    SelectAuthorScreen {
        align: center middle;
    }
    #title {
        margin-bottom: 1;
        color: $text-muted;
    }
    DataTable {
        width: 70;
        height: auto;
        max-height: 20;
        border: tall $panel;
    }
    DataTable:focus {
        border: tall $accent;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        yield Label("Authors", id="title")
        yield DataTable(id="table", show_cursor=True)
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#table", DataTable)
        table.add_columns("Slug", "Name", "Language", "Created")
        table.focus()
        asyncio.create_task(self._load())

    async def _load(self) -> None:
        from copycake.app.wiring import wire
        ctx = wire()
        authors = await ctx.author_repo.list_authors()

        table = self.query_one("#table", DataTable)
        if not authors:
            self.query_one("#title", Label).update("No authors found — run 'copycake init' first.")
            return

        for a in authors:
            table.add_row(
                a.slug,
                a.name,
                a.preferred_language,
                a.created_at.strftime("%Y-%m-%d"),
            )

    def action_cursor_down(self) -> None:
        self.query_one("#table", DataTable).action_scroll_down()

    def action_cursor_up(self) -> None:
        self.query_one("#table", DataTable).action_scroll_up()
