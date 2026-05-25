/**
 * Article generator — B2 (generate) + B3 (mechanical checks) + B4 (rewrite).
 * Mirrors src/copycake/services/article_generator.py.
 */

import fs from "fs";
import path from "path";
import {
  LLMCallStage,
  ArticleStatus,
  CheckName,
  RewriteStrategy,
  type Article,
  type ArticleID,
  type ArticleSpec,
  type CheckFailure,
  type MechanicalCheckHistory,
  type RewriteAttempt,
  type TopicCandidate,
} from "../domain/models.js";
import { mechanicalChecks, type CorpusStats } from "../domain/checks.js";
import { slugify, wordCount } from "../domain/textUtils.js";
import { PROMPTS_DIR, type AnthropicClient } from "../infra/llm.js";
import type { ArticleRepository } from "../infra/storage.js";
import { now } from "../infra/clock.js";
import { newId } from "../infra/ids.js";
import type { ProgressSink } from "./index.js";

function generateDraftPrompt(
  coreSamplesText: string,
  spec: ArticleSpec,
  wordCountFloor: number,
  wordCountCeiling: number,
): string {
  const template = fs.readFileSync(
    path.join(PROMPTS_DIR, "generate_draft.md"),
    "utf-8",
  );
  const factsText = spec.facts
    .map((f) => `- ${f.claim} (source: "${f.verbatim_quote}")`)
    .join("\n");
  return template
    .replace("{core_samples_text}", coreSamplesText)
    .replace("{topic}", spec.topic)
    .replace("{angle}", spec.angle)
    .replace("{target_audience}", spec.target_audience)
    .replace("{facts}", factsText)
    .replace("{word_count_floor}", String(wordCountFloor))
    .replace("{word_count_ceiling}", String(wordCountCeiling));
}

function rewriteDraftPrompt(
  failures: CheckFailure[],
  draft: string,
  strategy: string,
): string {
  const template = fs.readFileSync(
    path.join(PROMPTS_DIR, "rewrite_draft.md"),
    "utf-8",
  );
  const failuresText = failures
    .map((f) => `- ${f.check}: ${JSON.stringify(f.details)}`)
    .join("\n");
  return template
    .replace("{failures}", failuresText)
    .replace("{draft}", draft)
    .replace("{strategy}", strategy);
}

function strategyForFailure(
  failure: CheckFailure,
  attempt: number,
): RewriteStrategy {
  if (failure.check === CheckName.SURFACE_TELLS) {
    return attempt === 0
      ? RewriteStrategy.PURE_CODE
      : RewriteStrategy.LLM_REWRITE;
  }
  if (failure.check === CheckName.FOOTER_LEAKAGE) {
    return attempt === 0
      ? RewriteStrategy.PURE_CODE
      : RewriteStrategy.LLM_REWRITE;
  }
  return RewriteStrategy.LLM_REWRITE;
}

function applyPureCodeFix(draft: string, failures: CheckFailure[]): string {
  for (const failure of failures) {
    if (failure.check === CheckName.SURFACE_TELLS) {
      const tells =
        (failure.details as Record<string, string[]>)["matched_tells"] ?? [];
      for (const tell of tells) {
        draft = draft.replace(tell, "");
      }
    } else if (failure.check === CheckName.FOOTER_LEAKAGE) {
      const markers =
        (failure.details as Record<string, string[]>)["leaked_markers"] ?? [];
      for (const marker of markers) {
        draft = draft.replace(marker, "");
      }
    }
  }
  return draft;
}

async function rewriteRound(
  draft: string,
  attempt: number,
  corpusGrams: Set<string>,
  surfaceTells: string[],
  cleaningMarkers: string[],
  corpusStats: CorpusStats,
  lang: string,
  progress: ProgressSink | null,
  llm: AnthropicClient,
  modelWrite: string,
): Promise<[string, RewriteAttempt | null]> {
  const fails = mechanicalChecks(
    draft,
    corpusGrams,
    surfaceTells,
    cleaningMarkers,
    corpusStats,
    lang,
  );
  if (fails.length === 0) return [draft, null];

  const strategyMap = new Map<string, RewriteStrategy>(
    fails.map((f) => [f.check, strategyForFailure(f, attempt)]),
  );

  const pureFails = fails.filter(
    (f) => strategyMap.get(f.check) === RewriteStrategy.PURE_CODE,
  );
  if (pureFails.length > 0) {
    draft = applyPureCodeFix(draft, pureFails);
  }

  const failsAfterPure = mechanicalChecks(
    draft,
    corpusGrams,
    surfaceTells,
    cleaningMarkers,
    corpusStats,
    lang,
  );

  if (failsAfterPure.length > 0) {
    if (progress) await progress.onStageStart(LLMCallStage.REWRITE_DRAFT);
    const rewritePrompt = rewriteDraftPrompt(
      failsAfterPure,
      draft,
      "LLM rewrite to fix mechanical check failures",
    );
    const [rewrittenDraft, rewriteMeta] = await llm.generate(rewritePrompt, {
      model: modelWrite,
      temperature: 0.0,
    });
    draft = rewrittenDraft;
    if (progress)
      await progress.onStageFinish(LLMCallStage.REWRITE_DRAFT, {
        cost: rewriteMeta.cost,
      });
  }

  const failsAfter = mechanicalChecks(
    draft,
    corpusGrams,
    surfaceTells,
    cleaningMarkers,
    corpusStats,
    lang,
  );

  const strategyPerFailure: Record<string, string> = {};
  for (const [check, strategy] of strategyMap) {
    strategyPerFailure[check] = strategy;
  }

  return [
    draft,
    {
      attempt,
      failures_before: fails,
      strategy_per_failure: strategyPerFailure,
      failures_after: failsAfter,
    },
  ];
}

export interface GenerateArticleOptions {
  authorId: string;
  rawInput: string;
  chosenCandidate: TopicCandidate;
  coreSamplesText: string;
  corpusGrams: Set<string>;
  surfaceTells: string[];
  cleaningMarkers: string[];
  corpusStats: CorpusStats;
  lang?: string;
  progress: ProgressSink | null;
  llm: AnthropicClient;
  articleRepo: ArticleRepository;
  modelLearn?: string;
  modelWrite?: string;
}

export async function generateArticle(
  options: GenerateArticleOptions,
): Promise<Article> {
  const {
    authorId,
    rawInput,
    chosenCandidate,
    coreSamplesText,
    corpusGrams,
    surfaceTells,
    cleaningMarkers,
    corpusStats,
    lang = "en",
    progress,
    llm,
    modelLearn = "claude-opus-4-6",
    modelWrite = "claude-sonnet-4-6",
  } = options;

  const spec: ArticleSpec = {
    topic: chosenCandidate.topic,
    angle: chosenCandidate.angle,
    target_audience: chosenCandidate.target_audience,
    facts: chosenCandidate.facts,
    gaps: chosenCandidate.gaps,
    selected_from_candidate_idx: 0,
  };

  const articleId: ArticleID = newId();
  const articleSlug = slugify(chosenCandidate.topic);

  let article: Article = {
    id: articleId,
    slug: articleSlug,
    author_id: authorId,
    raw_input: rawInput,
    language: lang,
    status: ArticleStatus.OK,
    candidates: [chosenCandidate],
    chosen_spec: spec,
    core_samples_used: [],
    mech_history: null,
    translations: [],
    created_at: now(),
    finished_at: null,
  };

  // B2: Generate draft
  if (progress) await progress.onStageStart(LLMCallStage.GENERATE_DRAFT);

  const prompt = generateDraftPrompt(
    coreSamplesText,
    spec,
    corpusStats.word_count_p5,
    corpusStats.word_count_p95,
  );
  let [draft, meta] = await llm.generate(prompt, {
    model: modelLearn,
    temperature: 0.3,
  });

  if (progress)
    await progress.onStageFinish(LLMCallStage.GENERATE_DRAFT, {
      cost: meta.cost,
    });

  // B3 + B4: Mechanical checks + rewrite (max 2 rounds)
  const rewriteAttempts: RewriteAttempt[] = [];
  for (let attempt = 0; attempt < 2; attempt++) {
    const [newDraft, roundResult] = await rewriteRound(
      draft,
      attempt,
      corpusGrams,
      surfaceTells,
      cleaningMarkers,
      corpusStats,
      lang,
      progress,
      llm,
      modelWrite,
    );
    draft = newDraft;
    if (roundResult === null) break;
    rewriteAttempts.push(roundResult);
    if (roundResult.failures_after.length === 0) break;
  }

  const mechFails =
    rewriteAttempts.length > 0
      ? rewriteAttempts[rewriteAttempts.length - 1]!.failures_after
      : [];

  const mechHistory: MechanicalCheckHistory | null =
    rewriteAttempts.length > 0 ? { attempts: rewriteAttempts } : null;

  article = {
    ...article,
    status:
      mechFails.length > 0 ? ArticleStatus.MECHANICAL_FAILED : ArticleStatus.OK,
    draft_markdown: draft,
    draft_word_count: wordCount(draft, lang),
    mech_history: mechHistory,
    finished_at: now(),
  };

  return article;
}
