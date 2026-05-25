/**
 * Domain models — Zod schemas and TypeScript types for all entities.
 * Mirrors src/copycake/domain/models.py.
 */

import { z } from 'zod';

// ── Strong-typed ID aliases ──────────────────────────────────────────────────
// These are plain strings at runtime; the aliases exist only for readability.
export type AuthorID = string;
export type CorpusArticleID = string;
export type CleaningRuleSetID = string;
export type CoreSampleSelectionID = string;
export type CorpusStatisticsID = string;
export type ArticleID = string;
export type LLMCallID = string;
export type CostEntryID = string;

// ── Author Aggregate ─────────────────────────────────────────────────────────

export const AuthorSchema = z.object({
  id: z.string(),
  name: z.string(),
  slug: z.string(),
  preferred_language: z.string(),
  created_at: z.coerce.date(),
});
export type Author = z.infer<typeof AuthorSchema>;

export const CorpusArticleSchema = z.object({
  id: z.string(),
  author_id: z.string(),
  markdown: z.string(),
  title: z.string().nullable().optional(),
  source_url: z.string().nullable().optional(),
  published_at: z.coerce.date().nullable().optional(),
  language: z.string(),
  word_count: z.number().int(),
});
export type CorpusArticle = z.infer<typeof CorpusArticleSchema>;

// ── Cleaning Rules ───────────────────────────────────────────────────────────

export const RegexReplaceSchema = z.object({
  pattern: z.string(),
  replacement: z.string(),
});
export type RegexReplace = z.infer<typeof RegexReplaceSchema>;

export const SectionStripSchema = z.object({
  start_marker: z.string(),
  end_marker: z.string(),
});
export type SectionStrip = z.infer<typeof SectionStripSchema>;

export type CleaningRules = {
  regex_replace: RegexReplace[];
  string_strip: string[];
  section_strip: SectionStrip[];
};

export const CleaningRulesSchema: z.ZodType<CleaningRules> = z
  .object({
    regex_replace: z.array(RegexReplaceSchema).optional(),
    string_strip: z.array(z.string()).optional(),
    section_strip: z.array(SectionStripSchema).optional(),
  })
  .transform(
    (v): CleaningRules => ({
      regex_replace: v.regex_replace ?? [],
      string_strip: v.string_strip ?? [],
      section_strip: v.section_strip ?? [],
    }),
  ) as z.ZodType<CleaningRules>;

export const CleaningRuleSetSchema = z.object({
  id: z.string(),
  author_id: z.string(),
  rules: CleaningRulesSchema,
  derived_from: z.array(z.string()),
  derived_at: z.coerce.date(),
  model_used: z.string(),
});
export type CleaningRuleSet = z.infer<typeof CleaningRuleSetSchema>;

// ── Core Samples ─────────────────────────────────────────────────────────────

export const CoreSampleEntrySchema = z.object({
  corpus_article_id: z.string(),
  justification: z.string(),
});
export type CoreSampleEntry = z.infer<typeof CoreSampleEntrySchema>;

export const CoreSampleSelectionSchema = z.object({
  id: z.string(),
  samples: z.array(CoreSampleEntrySchema),
  selected_at: z.coerce.date(),
  model_used: z.string(),
});
export type CoreSampleSelection = z.infer<typeof CoreSampleSelectionSchema>;

// ── Corpus Statistics ────────────────────────────────────────────────────────

export const CorpusStatisticsSchema = z.object({
  id: z.string(),
  author_id: z.string(),
  ngram_overlap_p95: z.number().int(),
  word_count_p5: z.number().int(),
  word_count_p95: z.number().int(),
  loo_hits_raw: z.array(z.number().int()),
  computed_at: z.coerce.date(),
});
export type CorpusStatistics = z.infer<typeof CorpusStatisticsSchema>;

// ── Article Aggregate ────────────────────────────────────────────────────────

export const FactSchema = z.object({
  claim: z.string(),
  verbatim_quote: z.string(),
});
export type Fact = z.infer<typeof FactSchema>;

export const TopicCandidateSchema = z.object({
  topic: z.string(),
  angle: z.string(),
  target_audience: z.string(),
  facts: z.array(FactSchema),
  gaps: z.array(z.string()),
  rationale: z.string(),
});
export type TopicCandidate = z.infer<typeof TopicCandidateSchema>;

export const ArticleSpecSchema = z.object({
  topic: z.string(),
  angle: z.string(),
  target_audience: z.string(),
  facts: z.array(FactSchema),
  gaps: z.array(z.string()),
  selected_from_candidate_idx: z.number().int(),
});
export type ArticleSpec = z.infer<typeof ArticleSpecSchema>;

export function topicCandidateToArticleSpec(c: TopicCandidate, idx: number = 0): ArticleSpec {
  return {
    topic: c.topic,
    angle: c.angle,
    target_audience: c.target_audience,
    facts: c.facts,
    gaps: c.gaps,
    selected_from_candidate_idx: idx,
  };
}

export const CheckName = {
  NGRAM_OVERLAP: 'ngram_overlap',
  SURFACE_TELLS: 'surface_tells',
  FOOTER_LEAKAGE: 'footer_leakage',
  WORD_COUNT_FLOOR: 'word_count_floor',
  WORD_COUNT_CEILING: 'word_count_ceiling',
} as const;
export type CheckName = (typeof CheckName)[keyof typeof CheckName];

export const CheckFailureSchema = z.object({
  check: z.string(),
  details: z.record(z.unknown()).default({}),
});
export type CheckFailure = z.infer<typeof CheckFailureSchema>;

export const RewriteStrategy = {
  PURE_CODE: 'pure_code',
  LLM_REWRITE: 'llm_rewrite',
} as const;
export type RewriteStrategy = (typeof RewriteStrategy)[keyof typeof RewriteStrategy];

export const RewriteAttemptSchema = z.object({
  attempt: z.number().int(),
  failures_before: z.array(CheckFailureSchema),
  strategy_per_failure: z.record(z.string()),
  failures_after: z.array(CheckFailureSchema),
});
export type RewriteAttempt = z.infer<typeof RewriteAttemptSchema>;

export const MechanicalCheckHistorySchema = z.object({
  attempts: z.array(RewriteAttemptSchema).default([]),
});
export type MechanicalCheckHistory = z.infer<typeof MechanicalCheckHistorySchema>;

export const ArticleStatus = {
  OK: 'ok',
  INPUT_TOO_THIN: 'input_too_thin',
  SPEC_AMBIGUOUS: 'spec_ambiguous',
  MECHANICAL_FAILED: 'mechanical_failed',
  CANCELLED: 'cancelled',
} as const;
export type ArticleStatus = (typeof ArticleStatus)[keyof typeof ArticleStatus];

export const ArticleTranslationSchema = z.object({
  language: z.string(),
  draft_markdown: z.string(),
  word_count: z.number().int(),
  translated_at: z.coerce.date(),
});
export type ArticleTranslation = z.infer<typeof ArticleTranslationSchema>;

export const ArticleSchema = z.object({
  id: z.string(),
  slug: z.string(),
  author_id: z.string(),
  raw_input: z.string(),
  language: z.string(),
  status: z.string(),
  candidates: z.array(TopicCandidateSchema),
  chosen_spec: ArticleSpecSchema.nullable().optional(),
  core_samples_used: z.array(z.string()),
  mech_history: MechanicalCheckHistorySchema.nullable().optional(),
  draft_markdown: z.string().nullable().optional(),
  draft_word_count: z.number().int().nullable().optional(),
  translations: z.array(ArticleTranslationSchema).default([]),
  created_at: z.coerce.date(),
  finished_at: z.coerce.date().nullable().optional(),
});
export type Article = z.infer<typeof ArticleSchema>;

// ── Observability Domain ─────────────────────────────────────────────────────

export const LLMCallStage = {
  DERIVE_CLEANING_RULES: 'derive_cleaning_rules',
  PICK_CORE_SAMPLES: 'pick_core_samples',
  PROPOSE_TOPICS: 'propose_topics',
  GENERATE_DRAFT: 'generate_draft',
  REWRITE_DRAFT: 'rewrite_draft',
  TRANSLATE_ARTICLE: 'translate_article',
} as const;
export type LLMCallStage = (typeof LLMCallStage)[keyof typeof LLMCallStage];

export const AttributionKind = {
  AUTHOR_INIT: 'author_init',
  ARTICLE_GENERATION: 'article_generation',
} as const;
export type AttributionKind = (typeof AttributionKind)[keyof typeof AttributionKind];

export interface Attribution {
  kind: AttributionKind;
  author_id: AuthorID;
  article_id?: ArticleID | null;
  stage: LLMCallStage;
}

export interface LLMCallMetadata {
  model: string;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  cost: number;
  started_at: Date;
  finished_at: Date;
}

export interface LLMCall {
  id: LLMCallID;
  model: string;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  started_at: Date;
  finished_at: Date;
  attribution: Attribution;
  trace_id: string;
}

export interface CostEntry {
  id: CostEntryID;
  amount_usd: number;
  currency: string;
  incurred_at: Date;
  llm_call_id?: LLMCallID | null;
  attribution: Attribution;
}

// ── JSON serialization helper ────────────────────────────────────────────────

/** Serialize an object to JSON, converting Date instances to ISO strings. */
export function toJsonString(obj: unknown, indent = 2): string {
  return JSON.stringify(
    obj,
    (_key, value) => {
      if (value instanceof Date) return value.toISOString();
      return value;
    },
    indent,
  );
}

/** Serialize an object to a JSON-safe plain object (Date → ISO string). */
export function toJsonObject(obj: unknown): unknown {
  return JSON.parse(toJsonString(obj));
}
