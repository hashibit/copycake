"""Domain models — Pydantic models for all entities defined in §3."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, NewType

from pydantic import BaseModel, Field

# ── Strong-typed IDs ────────────────────────────────────────────────────────

AuthorID = NewType("AuthorID", str)
CorpusArticleID = NewType("CorpusArticleID", str)
CleaningRuleSetID = NewType("CleaningRuleSetID", str)
CoreSampleSelectionID = NewType("CoreSampleSelectionID", str)
CorpusStatisticsID = NewType("CorpusStatisticsID", str)
ArticleID = NewType("ArticleID", str)
LLMCallID = NewType("LLMCallID", str)
CostEntryID = NewType("CostEntryID", str)

# ── Author Aggregate ────────────────────────────────────────────────────────


class Author(BaseModel):
    id: AuthorID
    name: str
    slug: str  # immutable after creation
    preferred_language: str  # BCP-47 language code, e.g. "en", "zh", "ja"
    created_at: datetime


class CorpusArticle(BaseModel):
    id: CorpusArticleID
    author_id: AuthorID
    markdown: str
    title: str | None = None
    source_url: str | None = None
    published_at: datetime | None = None
    language: str
    word_count: int  # post-cleaning


# ── Cleaning Rules ──────────────────────────────────────────────────────────


class RegexReplace(BaseModel):
    pattern: str
    replacement: str


class SectionStrip(BaseModel):
    start_marker: str
    end_marker: str


class CleaningRules(BaseModel):
    """Value object: rule set."""

    regex_replace: list[RegexReplace] = Field(default_factory=list)
    string_strip: list[str] = Field(default_factory=list)
    section_strip: list[SectionStrip] = Field(default_factory=list)


class CleaningRuleSet(BaseModel):
    """Entity: one derived rule set."""

    id: CleaningRuleSetID
    author_id: AuthorID
    rules: CleaningRules
    derived_from: list[CorpusArticleID]
    derived_at: datetime
    model_used: str


# ── Core Samples ────────────────────────────────────────────────────────────


class CoreSampleEntry(BaseModel):
    corpus_article_id: CorpusArticleID
    justification: str


class CoreSampleSelection(BaseModel):
    id: CoreSampleSelectionID
    samples: list[CoreSampleEntry]  # exactly 5
    selected_at: datetime
    model_used: str


# ── Corpus Statistics ───────────────────────────────────────────────────────


class CorpusStatistics(BaseModel):
    id: CorpusStatisticsID
    author_id: AuthorID
    ngram_overlap_p95: int
    word_count_p5: int
    word_count_p95: int
    loo_hits_raw: list[int]
    computed_at: datetime


# ── Article Aggregate (per-article generation) ──────────────────────────────


class Fact(BaseModel):
    claim: str
    verbatim_quote: str  # provenance metadata, not validated by pipeline


class TopicCandidate(BaseModel):
    """Value object: proposed candidate from ingest."""

    topic: str
    angle: str
    target_audience: str
    facts: list[Fact]
    gaps: list[str]
    rationale: str

    def to_article_spec(self) -> ArticleSpec:
        return ArticleSpec(
            topic=self.topic,
            angle=self.angle,
            target_audience=self.target_audience,
            facts=self.facts,
            gaps=self.gaps,
            selected_from_candidate_idx=0,  # will be set by caller
        )


class ArticleSpec(BaseModel):
    """Value object: user-selected candidate."""

    topic: str
    angle: str
    target_audience: str
    facts: list[Fact]
    gaps: list[str]
    selected_from_candidate_idx: int


class CheckName(StrEnum):
    NGRAM_OVERLAP = "ngram_overlap"
    SURFACE_TELLS = "surface_tells"
    FOOTER_LEAKAGE = "footer_leakage"
    WORD_COUNT_FLOOR = "word_count_floor"
    WORD_COUNT_CEILING = "word_count_ceiling"


class CheckFailure(BaseModel):
    check: CheckName
    details: dict[str, Any] = Field(default_factory=dict)


class RewriteStrategy(StrEnum):
    PURE_CODE = "pure_code"
    LLM_REWRITE = "llm_rewrite"


class RewriteAttempt(BaseModel):
    attempt: int  # 0 or 1
    failures_before: list[CheckFailure]
    strategy_per_failure: dict[CheckName, RewriteStrategy]
    failures_after: list[CheckFailure]


class MechanicalCheckHistory(BaseModel):
    """Only records rewrite attempts; final draft is Article.draft_markdown."""

    attempts: list[RewriteAttempt] = Field(default_factory=list)


class ArticleStatus(StrEnum):
    OK = "ok"
    INPUT_TOO_THIN = "input_too_thin"
    SPEC_AMBIGUOUS = "spec_ambiguous"
    MECHANICAL_FAILED = "mechanical_failed"
    CANCELLED = "cancelled"


class ArticleTranslation(BaseModel):
    language: str
    draft_markdown: str
    word_count: int
    translated_at: datetime


class Article(BaseModel):
    id: ArticleID
    slug: str  # derived from topic, used as directory prefix
    author_id: AuthorID
    raw_input: str
    language: str  # generation language = author.preferred_language
    status: ArticleStatus
    candidates: list[TopicCandidate]
    chosen_spec: ArticleSpec | None = None
    core_samples_used: list[CorpusArticleID]
    mech_history: MechanicalCheckHistory | None = None
    draft_markdown: str | None = None
    draft_word_count: int | None = None
    translations: list[ArticleTranslation] = Field(default_factory=list)
    created_at: datetime
    finished_at: datetime | None = None


# ── Observability Domain ────────────────────────────────────────────────────


class LLMCallStage(StrEnum):
    DERIVE_CLEANING_RULES = "derive_cleaning_rules"
    PICK_CORE_SAMPLES = "pick_core_samples"
    PROPOSE_TOPICS = "propose_topics"
    GENERATE_DRAFT = "generate_draft"
    REWRITE_DRAFT = "rewrite_draft"
    TRANSLATE_ARTICLE = "translate_article"


class AttributionKind(StrEnum):
    AUTHOR_INIT = "author_init"
    ARTICLE_GENERATION = "article_generation"


class Attribution(BaseModel):
    """Who produced this call / cost."""

    kind: AttributionKind
    author_id: AuthorID
    article_id: ArticleID | None = None
    stage: LLMCallStage


class LLMCallMetadata(BaseModel):
    """infra layer call metadata (in-flight DTO).
    AnthropicClient converts float → Decimal here.
    """

    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    cost: float  # Converted to Decimal by caller
    started_at: datetime
    finished_at: datetime


class LLMCall(BaseModel):
    """Persisted entity = LLMCallMetadata + Attribution + trace_id + id."""

    id: LLMCallID
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    started_at: datetime
    finished_at: datetime
    attribution: Attribution
    trace_id: str


class CostEntry(BaseModel):
    """Single cost line."""

    id: CostEntryID
    amount_usd: float  # Converted to Decimal by caller
    currency: str = "USD"
    incurred_at: datetime
    llm_call_id: LLMCallID | None = None
    attribution: Attribution
