"""Material Input widget — multi-line textarea with @path expansion."""

from __future__ import annotations

from textual.widgets import TextArea


class MaterialInput(TextArea):
    """TextArea that expands @path/to/file.txt on demand."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.set_keymap({})  # Let Textual handle keys

    @property
    def expanded_text(self) -> str:
        """Get text with @path expansion applied."""
        text = self.text.strip()
        if text.startswith("@"):
            from pathlib import Path

            path_part = text[1:].strip().split()[0] if " " in text else text[1:].strip()
            p = Path(path_part)
            if p.exists():
                return p.read_text(encoding="utf-8")
        return text
