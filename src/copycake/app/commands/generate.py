"""GenerateCommand — orchestrates per-article generation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from copycake.domain.checks import check_candidates, check_input_gate
from copycake.domain.exceptions import InputTooThin, SpecAmbiguous
from copycake.domain.models import Article, TopicCandidate
from copycake.infra.llm import AnthropicClient
from copycake.infra.storage import ArticleRepository, AuthorRepository
from copycake.services import ProgressSink
from copycake.services.article_generator import generate_article
from copycake.services.article_translator import translate_article
from copycake.services.corpus_loader import CorpusLoader
from copycake.services.topic_proposer import propose_topics

if TYPE_CHECKING:
    pass


class GenerateCommand:
    """Use case: generate article(s) from raw input."""

    def __init__(
        self,
        llm: AnthropicClient,
        author_repo: AuthorRepository,
        article_repo: ArticleRepository,
        corpus_loader: CorpusLoader,
        model_write: str = "claude-sonnet-4-6",
        model_learn: str = "claude-opus-4-6",
    ) -> None:
        self.llm = llm
        self.author_repo = author_repo
        self.article_repo = article_repo
        self.corpus_loader = corpus_loader
        self.model_write = model_write
        self.model_learn = model_learn

    async def propose(
        self,
        raw_input: str,
        progress=None,
    ) -> list[TopicCandidate]:
        """B0 + B1: validate input and return topic candidates for user selection."""
        thin = check_input_gate(raw_input)
        if thin is not None:
            raise InputTooThin(effective_chars=thin)

        candidates = await propose_topics(raw_input, self.llm, model=self.model_write, progress=progress)

        if check_candidates(candidates):
            raise SpecAmbiguous(reason="no_writeable_candidates")

        return candidates

    async def execute(
        self,
        author_id,
        author_slug: str,
        raw_input: str,
        chosen: list[TopicCandidate],
        translation_langs: list[str] | None = None,
        progress: ProgressSink | None = None,
    ) -> list[Article]:
        """B2–B5: generate articles for pre-selected candidates, then translate."""
        # Load author profile for language preference
        author = await self.author_repo.load_author(author_slug)
        lang = author.preferred_language if author else "en"

        # Load corpus resources
        corpus_grams = await self.corpus_loader.get_corpus_grams(author_id)
        core_samples_text = await self.corpus_loader.get_core_samples_text(author_id)
        stats = await self.author_repo.load_corpus_stats(author_id)
        if stats is None:
            raise SpecAmbiguous(reason="no_corpus_stats")

        corpus_stats = {
            "ngram_overlap_p95": stats.ngram_overlap_p95,
            "word_count_p5": stats.word_count_p5,
            "word_count_p95": stats.word_count_p95,
        }

        surface_tells = await self.author_repo.load_surface_tells(author_id)
        cleaning_rules = await self.author_repo.load_cleaning_rules(author_id)
        cleaning_markers = cleaning_rules.rules.string_strip if cleaning_rules else []

        results: list[Article] = []
        for cand in chosen:
            article = await generate_article(
                author_id=author_id,
                raw_input=raw_input,
                chosen_candidate=cand,
                core_samples_text=core_samples_text,
                corpus_grams=corpus_grams,
                surface_tells=surface_tells,
                cleaning_markers=cleaning_markers,
                corpus_stats=corpus_stats,
                lang=lang,
                progress=progress,
                llm=self.llm,
                article_repo=self.article_repo,
                model_learn=self.model_learn,
                model_write=self.model_write,
            )

            if translation_langs and article.draft_markdown:
                article = await translate_article(
                    article,
                    target_languages=translation_langs,
                    llm=self.llm,
                    progress=progress,
                    model=self.model_write,
                )

            results.append(article)
            await self.article_repo.save_article(article)
            await self.article_repo.append_index(author_id, article)

        return results
