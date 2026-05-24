"""Corpus loader — loads cleaned corpus into memory with 8-gram cache."""

from __future__ import annotations

from typing import TYPE_CHECKING

from copycake.domain.models import CorpusArticle

if TYPE_CHECKING:
    from copycake.infra.storage import AuthorRepository


class CorpusLoader:
    """Loads cleaned corpus from repository, caches 8-gram set in memory."""

    def __init__(self, repo: AuthorRepository) -> None:
        self.repo = repo
        self._corpus: list[CorpusArticle] | None = None
        self._grams: set[tuple[str, ...]] | None = None

    async def load(self, author_id) -> list[CorpusArticle]:
        if self._corpus is None:
            self._corpus = await self.repo.load_cleaned_corpus(author_id)
        return self._corpus

    async def get_corpus_grams(self, author_id) -> set[tuple[str, ...]]:
        """Get union of all 8-grams in the cleaned corpus, language-aware."""
        if self._grams is None:
            from copycake.domain.ngram import eight_grams

            articles = await self.load(author_id)
            self._grams = set()
            for article in articles:
                self._grams |= eight_grams(article.markdown, article.language)
        return self._grams

    async def get_core_samples_text(self, author_id) -> str:
        """Get full text of core samples for in-context reference."""
        core = await self.repo.load_core_samples(author_id)
        if core is None:
            return ""
        articles = await self.load(author_id)
        by_id = {a.id: a for a in articles}
        parts = []
        for entry in core.samples:
            article = by_id.get(entry.corpus_article_id)
            if article:
                parts.append(f"--- Sample: {article.title or 'untitled'} ---\n{article.markdown}")
        return "\n\n".join(parts)
