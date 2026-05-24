"""Shared test fixtures."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from copycake.domain.models import (
    ArticleID,
    Author,
    AuthorID,
    CorpusArticle,
    CorpusArticleID,
    LLMCallMetadata,
)
from copycake.infra.clock import now
from copycake.infra.ids import new_id


def make_author(slug: str = "test-author") -> Author:
    return Author(
        id=AuthorID(new_id()),
        name="Test Author",
        slug=slug,
        created_at=now(),
    )


def make_corpus_article(text: str, idx: int = 0) -> CorpusArticle:
    return CorpusArticle(
        id=CorpusArticleID(f"ca_{idx}"),
        author_id=AuthorID(f"author_{idx}"),
        markdown=text,
        language="en",
        word_count=len(text.split()),
    )


class FakeLLM:
    """Fake LLM client for testing."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self._text_response = "This is a fake article draft with unique words." * 50
        self._json_response: Any = None

    async def generate(self, prompt: str, *, model: str, temperature: float = 0.0, max_tokens: int | None = None) -> tuple[str, LLMCallMetadata]:
        from datetime import UTC, datetime

        self.calls.append({"type": "generate", "prompt": prompt, "model": model})
        started = datetime.now(UTC)
        finished = datetime.now(UTC)
        meta = LLMCallMetadata(
            model=model,
            input_tokens=100,
            output_tokens=500,
            latency_ms=1000,
            cost=0.01,
            started_at=started,
            finished_at=finished,
        )
        return self._text_response, meta

    async def extract(self, prompt: str, *, model: str, schema: type, temperature: float = 0.0) -> tuple[Any, LLMCallMetadata]:
        from datetime import UTC, datetime

        self.calls.append({"type": "extract", "prompt": prompt, "model": model})
        started = datetime.now(UTC)
        finished = datetime.now(UTC)
        meta = LLMCallMetadata(
            model=model,
            input_tokens=100,
            output_tokens=500,
            latency_ms=1000,
            cost=0.01,
            started_at=started,
            finished_at=finished,
        )
        if self._json_response is not None:
            return self._json_response, meta
        # Default: try to construct the schema with empty data
        try:
            return schema(), meta
        except Exception:
            raise ValueError("FakeLLM: no response configured")


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def tmp_dir(tmp_path: Path) -> Path:
    return tmp_path
