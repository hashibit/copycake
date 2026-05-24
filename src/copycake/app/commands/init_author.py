"""InitAuthorCommand — orchestrates author initialization."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from copycake.infra.llm import AnthropicClient
from copycake.infra.storage import AuthorRepository
from copycake.services import ProgressSink

if TYPE_CHECKING:
    from copycake.domain.models import Author


class InitAuthorCommand:
    """Use case: init a new author from corpus."""

    def __init__(
        self,
        llm: AnthropicClient,
        repo: AuthorRepository,
        model_write: str = "claude-sonnet-4-6",
        model_learn: str = "claude-opus-4-6",
    ) -> None:
        self.llm = llm
        self.repo = repo
        self.model_write = model_write
        self.model_learn = model_learn

    async def execute(
        self,
        name: str,
        corpus_path: Path,
        progress: ProgressSink | None = None,
    ) -> Author:
        from copycake.services.init_author import init_author

        return await init_author(
            name=name,
            corpus_path=corpus_path,
            progress=progress,
            llm=self.llm,
            repo=self.repo,
            model_write=self.model_write,
            model_learn=self.model_learn,
        )
