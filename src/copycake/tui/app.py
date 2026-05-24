"""TUI Application — Textual App root."""

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Label


class HomeScreen(Screen):
    """Main menu screen."""

    BINDINGS = [
        Binding("j", "focus_next", "Down", show=False),
        Binding("k", "focus_previous", "Up", show=False),
        Binding("down", "focus_next", "Down", show=False),
        Binding("up", "focus_previous", "Up", show=False),
        Binding("q", "app.quit", "Quit"),
    ]

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        yield Label("Copycake — AI-assisted blog article generator", id="title")
        yield Button("Initialize Author", id="btn_init")
        yield Button("Generate Article", id="btn_generate")
        yield Button("List Authors", id="btn_list")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#btn_init").focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn_init":
            from copycake.tui.screens.init_author import InitAuthorScreen
            self.app.push_screen(InitAuthorScreen())
        elif event.button.id == "btn_generate":
            from copycake.tui.screens.generate import GenerateScreen
            self.app.push_screen(GenerateScreen())
        elif event.button.id == "btn_list":
            from copycake.tui.screens.select_author import SelectAuthorScreen
            self.app.push_screen(SelectAuthorScreen())


class CopycakeApp(App):
    """Main application."""

    CSS = """
    Screen {
        align: center middle;
        background: $surface;
    }

    #title {
        text-align: center;
        margin-bottom: 2;
        color: $text-muted;
    }

    Button {
        width: 40;
        margin: 0 0 1 0;
        border: tall $panel;
        background: $panel;
        color: $text;
    }

    Button:focus {
        border: tall $accent;
        background: $boost;
        color: $text;
    }

    Button:hover {
        background: $boost;
    }
    """

    def on_mount(self) -> None:
        self.push_screen(HomeScreen())
