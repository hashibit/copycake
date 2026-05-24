"""Article generator — B2 (generate) + B3 (mechanical checks) + B4 (rewrite)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from copycake.domain.checks import mechanical_checks
from copycake.domain.models import (
    Article,
    ArticleID,
    ArticleSpec,
    ArticleStatus,
    CheckFailure,
    LLMCallStage,
    MechanicalCheckHistory,
    RewriteAttempt,
    RewriteStrategy,
    TopicCandidate,
)
from copycake.domain.text_utils import slugify, word_count
from copycake.domain.models import ArticleTranslation
from copycake.infra.clock import now
from copycake.infra.ids import new_id

if TYPE_CHECKING:
    from copycake.infra.llm import AnthropicClient
    from copycake.infra.storage import ArticleRepository


def _generate_draft_prompt(
    core_samples_text: str,
    spec: ArticleSpec,
    word_count_floor: int,
    word_count_ceiling: int,
) -> str:
    path = Path(__file__).parent.parent / "prompts" / "generate_draft.md"
    template = path.read_text(encoding="utf-8")
    facts_text = "\n".join(f'- {f.claim} (source: "{f.verbatim_quote}")' for f in spec.facts)
    return template.format(
        core_samples_text=core_samples_text,
        topic=spec.topic,
        angle=spec.angle,
        target_audience=spec.target_audience,
        facts=facts_text,
        word_count_floor=word_count_floor,
        word_count_ceiling=word_count_ceiling,
    )


def _rewrite_draft_prompt(
    failures: list[CheckFailure],
    draft: str,
    strategy: str,
) -> str:
    path = Path(__file__).parent.parent / "prompts" / "rewrite_draft.md"
    failures_text = "\n".join(f"- {f.check}: {f.details}" for f in failures)
    return path.read_text(encoding="utf-8").format(
        failures=failures_text,
        draft=draft,
        strategy=strategy,
    )


async def _rewrite_round(
    draft: str,
    attempt: int,
    corpus_grams: set[tuple[str, ...]],
    surface_tells: list[str],
    cleaning_markers: list[str],
    corpus_stats: dict,
    lang: str,
    progress,
    llm,
    model_write: str,
) -> tuple[str, RewriteAttempt | None]:
    """One rewrite round: check → pure fix → recheck → LLM fix → recheck.

    Returns (draft, RewriteAttempt) or (draft, None) if no failures found.
    """
    fails = mechanical_checks(draft, corpus_grams, surface_tells, cleaning_markers, corpus_stats, lang=lang)
    if not fails:
        return draft, None

    strategy_map: dict = {f.check: _strategy_for_failure(f, attempt) for f in fails}

    # Always apply pure-code fixes when available
    pure_fails = [f for f in fails if strategy_map[f.check] == RewriteStrategy.PURE_CODE]
    if pure_fails:
        draft = _apply_pure_code_fix(draft, pure_fails)

    # Re-check after pure fixes — skip LLM if already clean
    fails_after_pure = mechanical_checks(draft, corpus_grams, surface_tells, cleaning_markers, corpus_stats, lang=lang)

    if fails_after_pure:
        if progress:
            await progress.on_stage_start(LLMCallStage.REWRITE_DRAFT)
        rewrite_prompt = _rewrite_draft_prompt(fails_after_pure, draft, "LLM rewrite to fix mechanical check failures")
        draft, rewrite_meta = await llm.generate(rewrite_prompt, model=model_write, temperature=0.0)
        if progress:
            await progress.on_stage_finish(LLMCallStage.REWRITE_DRAFT, cost=rewrite_meta.cost)

    fails_after = mechanical_checks(draft, corpus_grams, surface_tells, cleaning_markers, corpus_stats, lang=lang)

    return draft, RewriteAttempt(
        attempt=attempt,
        failures_before=fails,
        strategy_per_failure={k.value: v for k, v in strategy_map.items()},
        failures_after=fails_after,
    )


def _strategy_for_failure(failure: CheckFailure, attempt: int) -> RewriteStrategy:
    """Determine rewrite strategy based on failure type and attempt number."""
    if failure.check.value == "surface_tells":
        if attempt == 0:
            return RewriteStrategy.PURE_CODE
        return RewriteStrategy.LLM_REWRITE
    elif failure.check.value == "footer_leakage":
        return RewriteStrategy.PURE_CODE if attempt == 0 else RewriteStrategy.LLM_REWRITE
    else:
        return RewriteStrategy.LLM_REWRITE


def _apply_pure_code_fix(draft: str, failures: list[CheckFailure]) -> str:
    """Apply pure code fixes for surface_tells and footer_leakage."""
    for failure in failures:
        if failure.check.value == "surface_tells":
            for tell in failure.details.get("matched_tells", []):
                draft = draft.replace(tell, "")
        elif failure.check.value == "footer_leakage":
            for marker in failure.details.get("leaked_markers", []):
                draft = draft.replace(marker, "")
    return draft


async def generate_article(
    *,
    author_id,
    raw_input: str,
    chosen_candidate: TopicCandidate,
    core_samples_text: str,
    corpus_grams: set[tuple[str, ...]],
    surface_tells: list[str],
    cleaning_markers: list[str],
    corpus_stats: dict,
    lang: str = "en",
    progress,  # ProgressSink | None
    llm: AnthropicClient,
    article_repo: ArticleRepository,
    model_learn: str = "claude-opus-4-6",
    model_write: str = "claude-sonnet-4-6",
) -> Article:
    """Full per-article pipeline: B2 → B3 → B4 → persist."""

    spec = ArticleSpec(
        topic=chosen_candidate.topic,
        angle=chosen_candidate.angle,
        target_audience=chosen_candidate.target_audience,
        facts=chosen_candidate.facts,
        gaps=chosen_candidate.gaps,
        selected_from_candidate_idx=0,
    )

    article_id = ArticleID(new_id())
    article_slug = slugify(chosen_candidate.topic)
    article = Article(
        id=article_id,
        slug=article_slug,
        author_id=author_id,
        raw_input=raw_input,
        language=lang,
        status=ArticleStatus.OK,
        candidates=[chosen_candidate],
        chosen_spec=spec,
        core_samples_used=[],
        mech_history=None,
        created_at=now(),
        finished_at=None,
    )

    # B2: Generate draft
    if progress:
        await progress.on_stage_start(LLMCallStage.GENERATE_DRAFT)

    prompt = _generate_draft_prompt(
        core_samples_text,
        spec,
        corpus_stats["word_count_p5"],
        corpus_stats["word_count_p95"],
    )
    draft, meta = await llm.generate(
        prompt,
        model=model_learn,
        temperature=0.3,
    )

    if progress:
        await progress.on_stage_finish(LLMCallStage.GENERATE_DRAFT, cost=meta.cost)

    # B3 + B4: Mechanical checks + rewrite (max 2 rounds)
    rewrite_attempts: list[RewriteAttempt] = []
    for attempt in range(2):
        draft, round_result = await _rewrite_round(
            draft, attempt,
            corpus_grams, surface_tells, cleaning_markers, corpus_stats, lang,
            progress, llm, model_write,
        )
        if round_result is None:
            break
        rewrite_attempts.append(round_result)
        if not round_result.failures_after:
            break

    mech_fails = rewrite_attempts[-1].failures_after if rewrite_attempts else []

    if mech_fails:
        article.status = ArticleStatus.MECHANICAL_FAILED
        article.mech_history = MechanicalCheckHistory(attempts=rewrite_attempts)
        article.draft_markdown = draft
        article.draft_word_count = word_count(draft, lang)
        article.finished_at = now()
        return article

    # Success
    article.status = ArticleStatus.OK
    article.draft_markdown = draft
    article.draft_word_count = word_count(draft, lang)
    article.finished_at = now()
    if rewrite_attempts:
        article.mech_history = MechanicalCheckHistory(attempts=rewrite_attempts)

    return article
