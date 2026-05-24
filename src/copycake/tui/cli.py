"""CLI entry point — typer commands."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

import typer

from copycake.app.commands.generate import GenerateCommand
from copycake.app.commands.init_author import InitAuthorCommand
from copycake.app.wiring import wire, wire_for_article
from copycake.domain.models import AuthorID
from copycake.services.corpus_loader import CorpusLoader

app = typer.Typer(name="copycake", help="AI-assisted blog article generator")


class _CliProgress:
    """Stdout progress sink with a dot-ticker so long LLM calls don't look frozen."""

    def __init__(self) -> None:
        self._ticker: asyncio.Task | None = None

    async def _tick(self) -> None:
        try:
            while True:
                await asyncio.sleep(3)
                typer.echo(".", nl=False)
        except asyncio.CancelledError:
            pass

    async def on_stage_start(self, stage) -> None:
        typer.echo(f"  → {stage.value} ", nl=False)
        self._ticker = asyncio.create_task(self._tick())

    async def on_stage_finish(self, stage, *, cost) -> None:
        if self._ticker:
            self._ticker.cancel()
            try:
                await self._ticker
            except asyncio.CancelledError:
                pass
            self._ticker = None
        cost_str = f" ${float(cost):.4f}" if cost else ""
        typer.echo(f" ✓{cost_str}")

    async def on_llm_call(self, metadata) -> None:
        pass

    async def on_cleaning_article(self, current: int, total: int, title: str | None) -> None:
        label = title or f"article {current}"
        typer.echo(f"  [{current}/{total}] {label}")


@app.command()
def init(
    name: str = typer.Argument(..., help="Author name"),
    corpus_path: Path = typer.Argument(..., help="Path to corpus JSONL file"),
) -> None:
    """Initialize a new author with corpus."""
    ctx = wire()
    cmd = InitAuthorCommand(
        llm=ctx.llm,
        repo=ctx.author_repo,
        model_write=ctx.model_write,
        model_learn=ctx.model_learn,
    )
    result = asyncio.run(
        cmd.execute(name=name, corpus_path=corpus_path, progress=_CliProgress())
    )
    typer.echo(f"Author created: {result.slug}")
    typer.echo(f"Profile: authors/{result.slug}/profile.json")


@app.command()
def generate(
    author: str = typer.Option(
        "", "--author", "-a", help="Author slug (default: first)"
    ),
    input_file: Path | None = typer.Option(
        None, "--input", "-i", help="Input text file"
    ),
) -> None:
    """Generate article(s) from raw input."""
    ctx = wire()

    # Resolve author
    authors = asyncio.run(ctx.author_repo.list_authors())
    if not authors:
        typer.echo("No authors found. Run 'copycake init' first.", err=True)
        raise typer.Exit(1)

    if author:
        selected = next((a for a in authors if a.slug == author), None)
        if not selected:
            typer.echo(f"Author '{author}' not found.", err=True)
            raise typer.Exit(1)
    else:
        selected = authors[0]

    # Read input
    if input_file:
        raw_input = input_file.read_text(encoding="utf-8")
    else:
        typer.echo("Paste your raw input (Ctrl-D to finish):")
        import sys

        raw_input = sys.stdin.read()

    _propose_and_generate(ctx, selected, raw_input)


def _propose_and_generate(ctx, selected, raw_input: str) -> None:
    """Propose topics → pick first → print per-article header + stage lines."""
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

    candidates = asyncio.run(cmd.propose(raw_input=raw_input, progress=_CliProgress()))
    chosen = [candidates[0]]
    typer.echo(f"  {len(candidates)} candidate(s) — using first: {candidates[0].topic}")

    total = len(chosen)
    for i, cand in enumerate(chosen, 1):
        typer.echo(f"\n[{i}/{total}] {cand.topic}")
        results = asyncio.run(
            cmd.execute(
                author_id=AuthorID(selected.slug),
                author_slug=selected.slug,
                raw_input=raw_input,
                chosen=[cand],
                progress=_CliProgress(),
            )
        )
        for article in results:
            if article.draft_markdown:
                dirname = f"{article.created_at.strftime('%Y%m%d%H%M%S')}-{article.slug}"
                typer.echo(
                    f"  Saved: copycake-data/outputs/{selected.slug}/{dirname}/draft.md"
                    f" ({article.status})"
                )
            else:
                typer.echo(f"  Status: {article.status}")


def _corpus_sha256(corpus_path: Path) -> str:
    """Return hex SHA-256 of the corpus file bytes."""
    h = hashlib.sha256()
    with open(corpus_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _infer_author_name(corpus_path: Path) -> str:
    """Fallback author name when --name is not provided."""
    return "author"


@app.command()
def oneshot(
    corpus: Path = typer.Argument(..., help="Path to author corpus JSONL file"),
    input_file: Path | None = typer.Option(
        None, "--input", "-i", help="Input text file (raw material to generate from)"
    ),
    name: str = typer.Option(
        "", "--name", "-n", help="Author name (inferred from corpus if omitted)"
    ),
) -> None:
    """One-shot: init author from corpus (cached) then generate an article."""
    ctx = wire()

    # ── 1. Corpus hash — reuse existing author if same file ──────────────────
    corpus_hash = _corpus_sha256(corpus)
    existing_author = asyncio.run(ctx.author_repo.find_author_by_corpus_hash(corpus_hash))

    if existing_author:
        typer.echo(f"Reusing cached author: {existing_author.slug}")
        selected = existing_author
    else:
        author_name = name.strip() or _infer_author_name(corpus)
        typer.echo(f"Initializing new author: {author_name!r}")
        init_cmd = InitAuthorCommand(
            llm=ctx.llm,
            repo=ctx.author_repo,
            model_write=ctx.model_write,
            model_learn=ctx.model_learn,
        )
        selected = asyncio.run(
            init_cmd.execute(name=author_name, corpus_path=corpus, progress=_CliProgress())
        )
        # Persist hash so next run hits the cache
        asyncio.run(ctx.author_repo.save_corpus_hash(AuthorID(selected.slug), corpus_hash))
        typer.echo(f"Author created: {selected.slug}")

    # ── 2. Read raw input ────────────────────────────────────────────────────
    if input_file:
        raw_input = input_file.read_text(encoding="utf-8")
    else:
        typer.echo("Paste your raw input (Ctrl-D to finish):")
        import sys
        raw_input = sys.stdin.read()

    # ── 3. Generate ──────────────────────────────────────────────────────────
    _propose_and_generate(ctx, selected, raw_input)


@app.command()
def list_authors() -> None:
    """List initialized authors."""
    ctx = wire()
    authors = asyncio.run(ctx.author_repo.list_authors())
    if not authors:
        typer.echo("No authors found.")
        return
    for a in authors:
        typer.echo(f"  {a.slug}  ({a.name})")


def run_tui() -> None:
    """Launch the full TUI application."""
    from copycake.tui.app import CopycakeApp

    CopycakeApp().run()


@app.command()
def tui() -> None:
    """Launch the interactive TUI."""
    run_tui()


if __name__ == "__main__":
    app()
