"""End-to-end tests with fake LLM responses."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from copycake.domain.models import CorpusArticle
from copycake.infra.storage import FileAuthorRepository, FileArticleRepository


@pytest.mark.asyncio
async def test_author_repository_roundtrip(tmp_path: Path):
    repo = FileAuthorRepository(tmp_path)
    author = _make_author("test-author")
    await repo.save_author_profile(author)

    loaded = await repo.load_author("test-author")
    assert loaded is not None
    assert loaded.slug == "test-author"


@pytest.mark.asyncio
async def test_article_repository_roundtrip(tmp_path: Path):
    from copycake.domain.models import Article, ArticleID, ArticleSpec, ArticleStatus, AuthorID, Fact

    repo = FileArticleRepository(tmp_path, slug="test-author")

    article = Article(
        id=ArticleID("test-article-id"),
        slug="test-article",
        author_id=AuthorID("test-author-id"),
        raw_input="test input",
        language="en",
        status=ArticleStatus.OK,
        candidates=[],
        chosen_spec=ArticleSpec(
            topic="test",
            angle="test",
            target_audience="test",
            facts=[Fact(claim="test", verbatim_quote="test")],
            gaps=[],
            selected_from_candidate_idx=0,
        ),
        core_samples_used=[],
        mech_history=None,
        draft_markdown="# Test Article\n\nThis is a test.",
        draft_word_count=7,
        created_at=__import__("copycake.infra.clock", fromlist=["now"]).now(),
        finished_at=__import__("copycake.infra.clock", fromlist=["now"]).now(),
    )

    await repo.save_article(article)
    await repo.append_index(AuthorID("test-author-id"), article)

    # Verify directory exists ({date}-{slug} format)
    out_dir = tmp_path / "outputs" / "test-author"
    article_dirs = [d for d in out_dir.iterdir() if d.is_dir()] if out_dir.exists() else []
    assert any((d / "draft.md").exists() for d in article_dirs)
    assert (tmp_path / "outputs" / "test-author" / "index.jsonl").exists()


def _make_author(slug: str):
    from copycake.domain.models import Author, AuthorID
    from copycake.infra.clock import now
    from copycake.infra.ids import new_id

    return Author(
        id=AuthorID(new_id()),
        name="Test Author",
        slug=slug,
        preferred_language="en",
        created_at=now(),
    )
