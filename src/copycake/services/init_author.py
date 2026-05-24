"""Init author — A1 (cleaning rules) + A2 (core samples) + A3 (corpus stats)."""

from __future__ import annotations

import random
import re
from typing import TYPE_CHECKING

from copycake.domain.exceptions import InvalidCorpusFormat
from copycake.domain.loo import compute_loo_stats
from copycake.domain.models import (
    Author,
    AuthorID,
    CleaningRules,
    CleaningRuleSet,
    CleaningRuleSetID,
    CoreSampleEntry,
    CoreSampleSelection,
    CoreSampleSelectionID,
    CorpusArticle,
    CorpusStatistics,
    CorpusStatisticsID,
    LLMCallStage,
)
from copycake.domain.text_utils import detect_language, normalize_whitespace, word_count
from copycake.infra.clock import now
from copycake.infra.ids import new_id

if TYPE_CHECKING:
    from copycake.infra.llm import AnthropicClient


def _derive_cleaning_rules_prompt(excerpts: str) -> str:
    from pathlib import Path

    path = Path(__file__).parent.parent / "prompts" / "derive_cleaning_rules.md"
    return path.read_text(encoding="utf-8").format(excerpts=excerpts)


def _pick_core_samples_prompt(articles_summary: str) -> str:
    from pathlib import Path

    path = Path(__file__).parent.parent / "prompts" / "pick_core_samples.md"
    return path.read_text(encoding="utf-8").format(articles_summary=articles_summary)


def _apply_cleaning_rules(
    articles: list[CorpusArticle],
    rules: CleaningRules,
) -> list[CorpusArticle]:
    """Apply cleaning rules to a list of corpus articles. Pure function."""
    cleaned: list[CorpusArticle] = []
    for article in articles:
        text = article.markdown

        # regex_replace
        for r in rules.regex_replace:
            text = re.sub(r.pattern, r.replacement, text)

        # string_strip
        for s in rules.string_strip:
            text = text.replace(s, "")

        # section_strip
        for section in rules.section_strip:
            start_idx = text.find(section.start_marker)
            if start_idx >= 0:
                end_idx = text.find(section.end_marker, start_idx)
                if end_idx >= 0:
                    text = text[:start_idx] + text[end_idx + len(section.end_marker) :]

        cleaned.append(
            CorpusArticle(
                id=article.id,
                author_id=article.author_id,
                markdown=text,
                title=article.title,
                source_url=article.source_url,
                published_at=article.published_at,
                language=article.language,
                word_count=word_count(text, article.language),
            )
        )
    return cleaned


async def init_author(
    *,
    name: str,
    corpus_path,  # Path
    progress,  # ProgressSink | None
    llm: AnthropicClient,
    repo,  # AuthorRepository
    model_write: str = "claude-sonnet-4-6",
    model_learn: str = "claude-opus-4-6",
) -> Author:
    """Full init pipeline: A1 → A2 → A3 → persist.

    Returns the created Author.
    """
    slug = normalize_whitespace(name.lower().replace(" ", "-").replace(".", "-"))
    slug = re.sub(r"[^a-z0-9-]", "", slug)

    author_id = AuthorID(slug)  # slug is the stable storage key, consistent with cli.py

    # A1: Derive cleaning rules
    if progress:
        await progress.on_stage_start(LLMCallStage.DERIVE_CLEANING_RULES)

    raw_articles = await repo.import_corpus(corpus_path)
    if not raw_articles:
        raise InvalidCorpusFormat("No valid articles found in corpus")

    # Detect dominant language from corpus (use up to 20 samples for speed)
    lang_sample = random.sample(raw_articles, min(20, len(raw_articles)))
    preferred_language = detect_language([a.markdown for a in lang_sample])

    author = Author(
        id=author_id,
        name=name,
        slug=slug,
        preferred_language=preferred_language,
        created_at=now(),
    )

    # Sample 5 for cleaning rule derivation
    sample = random.sample(raw_articles, min(5, len(raw_articles)))
    excerpts = ""
    for a in sample:
        text = a.markdown
        preview = text[:800] + "\n...\n" + (text[-400:] if len(text) > 400 else "")
        excerpts += f"\n--- {a.title or 'untitled'} ---\n{preview}\n"

    cleaning_rules, meta = await llm.extract(
        _derive_cleaning_rules_prompt(excerpts),
        model=model_write,
        schema=CleaningRules,
        temperature=0.0,
    )
    if progress:
        await progress.on_stage_finish(LLMCallStage.DERIVE_CLEANING_RULES, cost=meta.cost)

    # Apply cleaning rules to all articles, emitting per-article progress
    total = len(raw_articles)
    cleaned_articles: list[CorpusArticle] = []
    for idx, article in enumerate(raw_articles, 1):
        if progress:
            await progress.on_cleaning_article(idx, total, article.title)
        cleaned = _apply_cleaning_rules([article], cleaning_rules)
        cleaned_articles.extend(cleaned)

    # Save cleaning rules
    rule_set = CleaningRuleSet(
        id=CleaningRuleSetID(new_id()),
        author_id=author_id,
        rules=cleaning_rules,
        derived_from=[a.id for a in sample],
        derived_at=now(),
        model_used=model_write,
    )

    # Save author profile and cleaned corpus
    await repo.save_author_profile(author)
    await repo.save_cleaned_corpus(author_id, cleaned_articles)
    await repo.save_cleaning_rules(author_id, rule_set)

    # A2: Pick core samples
    if progress:
        await progress.on_stage_start(LLMCallStage.PICK_CORE_SAMPLES)

    articles_summary = ""
    for a in cleaned_articles:
        preview = a.markdown[:200]
        articles_summary += f"\n--- {a.id} | {a.title or 'untitled'} ---\n{preview}\n"

    from pydantic import BaseModel

    class CoreSampleResponseEntry(BaseModel):
        corpus_article_id: str
        justification: str

    class CoreSampleResponse(BaseModel):
        samples: list[CoreSampleResponseEntry]

    core_response_wrapper, core_meta = await llm.extract(
        _pick_core_samples_prompt(articles_summary),
        model=model_learn,
        schema=CoreSampleResponse,
        temperature=0.0,
    )

    if progress:
        await progress.on_stage_finish(LLMCallStage.PICK_CORE_SAMPLES, cost=core_meta.cost)

    core_entries = [
        CoreSampleEntry(
            corpus_article_id=e.corpus_article_id,
            justification=e.justification,
        )
        for e in core_response_wrapper.samples
    ][:5]

    core_selection = CoreSampleSelection(
        id=CoreSampleSelectionID(new_id()),
        samples=core_entries,
        selected_at=now(),
        model_used=model_learn,
    )

    await repo.save_core_samples(author_id, core_selection)

    # A3: Compute corpus stats
    stats_dict = compute_loo_stats(cleaned_articles)

    corpus_stats = CorpusStatistics(
        id=CorpusStatisticsID(new_id()),
        author_id=author_id,
        ngram_overlap_p95=stats_dict["ngram_overlap_p95"],
        word_count_p5=stats_dict["word_count_p5"],
        word_count_p95=stats_dict["word_count_p95"],
        loo_hits_raw=stats_dict["loo_hits_raw"],
        computed_at=now(),
    )

    await repo.save_corpus_stats(author_id, corpus_stats)

    return author
