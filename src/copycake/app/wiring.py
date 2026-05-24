"""DI container — manual wiring, no framework."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # loads .env from cwd upward, no-op if file absent

from copycake.infra.llm import AnthropicClient
from copycake.infra.storage import FileArticleRepository, FileAuthorRepository


@dataclass
class AppContext:
    """Wired dependencies for TUI / CLI."""

    llm: AnthropicClient
    author_repo: FileAuthorRepository
    article_repo: FileArticleRepository
    base_dir: Path

    model_learn: str = (
        os.environ.get("ANTHROPIC_LEARN_MODEL")
        or os.environ.get("ANTHROPIC_MODEL")
        or "claude-opus-4-6"
    )
    model_write: str = (
        os.environ.get("ANTHROPIC_WRITE_MODEL")
        or os.environ.get("ANTHROPIC_MODEL")
        or "claude-sonnet-4-6"
    )


def wire(base_dir: Path | None = None) -> AppContext:
    """Create AppContext with filesystem repos and LLM client."""
    base = base_dir or Path("copycake-data")
    base.mkdir(parents=True, exist_ok=True)

    from copycake.infra.log import configure_logging

    configure_logging(log_file=base / "copycake.log", dev_mode=False)

    llm = AnthropicClient()
    author_repo = FileAuthorRepository(base)
    # article_repo needs a slug — use empty default for now;
    # the actual slug is set per-command in generate.
    article_repo = FileArticleRepository(base, slug="__pending__")
    return AppContext(
        llm=llm,
        author_repo=author_repo,
        article_repo=article_repo,
        base_dir=base,
    )


def wire_for_article(ctx: AppContext, slug: str) -> AppContext:
    """Re-wire article repo with the correct slug."""
    return AppContext(
        llm=ctx.llm,
        author_repo=ctx.author_repo,
        article_repo=FileArticleRepository(ctx.base_dir, slug=slug),
        base_dir=ctx.base_dir,
        model_write=ctx.model_write,
        model_learn=ctx.model_learn,
    )
