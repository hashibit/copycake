"""Article translator — post-generation translation into additional languages."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from copycake.domain.models import Article, ArticleTranslation, LLMCallStage
from copycake.domain.text_utils import word_count
from copycake.infra.clock import now

if TYPE_CHECKING:
    from copycake.infra.llm import AnthropicClient

# Human-readable names used in the prompt; covers the most common targets.
_LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "zh": "Simplified Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "pt": "Portuguese",
}


def _language_name(lang: str) -> str:
    return _LANGUAGE_NAMES.get(lang, lang)


def _translate_prompt(draft: str, target_language: str) -> str:
    path = Path(__file__).parent.parent / "prompts" / "translate_article.md"
    return path.read_text(encoding="utf-8").format(
        target_language=_language_name(target_language),
        draft=draft,
    )


async def translate_article(
    article: Article,
    target_languages: list[str],
    llm: AnthropicClient,
    progress=None,  # ProgressSink | None
    model: str = "claude-sonnet-4-6",
) -> Article:
    """Translate article.draft_markdown into each target language.

    Skips languages that match the article's own language or that are already
    present in article.translations. Appends results to article.translations
    in place and returns the same article object.

    Translation skips all mechanical checks — there is no target-language
    corpus to compare against.
    """
    if not article.draft_markdown:
        return article

    existing_langs = {t.language for t in article.translations}

    for lang in target_languages:
        if lang == article.language or lang in existing_langs:
            continue

        if progress:
            await progress.on_stage_start(LLMCallStage.TRANSLATE_ARTICLE)

        prompt = _translate_prompt(article.draft_markdown, lang)
        translated_draft, meta = await llm.generate(
            prompt,
            model=model,
            temperature=0.3,
        )

        if progress:
            await progress.on_stage_finish(LLMCallStage.TRANSLATE_ARTICLE, cost=meta.cost)

        article.translations.append(
            ArticleTranslation(
                language=lang,
                draft_markdown=translated_draft,
                word_count=word_count(translated_draft, lang),
                translated_at=now(),
            )
        )

    return article
