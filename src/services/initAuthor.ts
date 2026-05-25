/**
 * Init author — A1 (cleaning rules) + A2 (core samples) + A3 (corpus stats).
 * Mirrors src/copycake/services/init_author.py.
 */

import fs from "fs";
import path from "path";
import { z } from "zod";
import {
  LLMCallStage,
  CleaningRulesSchema,
  type Author,
  type AuthorID,
  type CleaningRules,
  type CleaningRuleSet,
  type CoreSampleEntry,
  type CoreSampleSelection,
  type CorpusArticle,
  type CorpusStatistics,
} from "../domain/models.js";
import { InvalidCorpusFormat } from "../domain/exceptions.js";
import { computeLooStats } from "../domain/loo.js";
import {
  detectLanguage,
  normalizeWhitespace,
  wordCount,
} from "../domain/textUtils.js";

import { PROMPTS_DIR, type AnthropicClient } from "../infra/llm.js";

import type { AuthorRepository } from "../infra/storage.js";
import { now } from "../infra/clock.js";
import { newId } from "../infra/ids.js";
import type { ProgressSink } from "./index.js";

function deriveCleaningRulesPrompt(excerpts: string): string {
  const template = fs.readFileSync(
    path.join(PROMPTS_DIR, "derive_cleaning_rules.md"),
    "utf-8",
  );
  return template.replace("{excerpts}", excerpts);
}

function pickCoreSamplesPrompt(articlesSummary: string): string {
  const template = fs.readFileSync(
    path.join(PROMPTS_DIR, "pick_core_samples.md"),
    "utf-8",
  );
  return template.replace("{articles_summary}", articlesSummary);
}

function applyCleaningRules(
  articles: CorpusArticle[],
  rules: CleaningRules,
): CorpusArticle[] {
  return articles.map((article) => {
    let text = article.markdown;

    for (const r of rules.regex_replace) {
      text = text.replace(new RegExp(r.pattern, "g"), r.replacement);
    }

    for (const s of rules.string_strip) {
      text = text.split(s).join("");
    }

    for (const section of rules.section_strip) {
      const startIdx = text.indexOf(section.start_marker);
      if (startIdx >= 0) {
        const endIdx = text.indexOf(section.end_marker, startIdx);
        if (endIdx >= 0) {
          text =
            text.slice(0, startIdx) +
            text.slice(endIdx + section.end_marker.length);
        }
      }
    }

    return {
      ...article,
      markdown: text,
      word_count: wordCount(text, article.language),
    };
  });
}

function randomSample<T>(arr: T[], n: number): T[] {
  const copy = [...arr];
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j]!, copy[i]!];
  }
  return copy.slice(0, n);
}

const CoreSampleResponseSchema = z.object({
  samples: z.array(
    z.object({ corpus_article_id: z.string(), justification: z.string() }),
  ),
});

export interface InitAuthorOptions {
  name: string;
  corpusPath: string;
  progress: ProgressSink | null;
  llm: AnthropicClient;
  repo: AuthorRepository;
  modelWrite?: string;
  modelLearn?: string;
}

export async function initAuthor(options: InitAuthorOptions): Promise<Author> {
  const {
    name,
    corpusPath,
    progress,
    llm,
    repo,
    modelWrite = "claude-sonnet-4-6",
    modelLearn = "claude-opus-4-6",
  } = options;

  let slug = normalizeWhitespace(name.toLowerCase().replace(/[ .]/g, "-"));
  slug = slug.replace(/[^a-z0-9-]/g, "");

  const authorId: AuthorID = slug;

  // A1: Derive cleaning rules
  if (progress) await progress.onStageStart(LLMCallStage.DERIVE_CLEANING_RULES);

  const rawArticles = await repo.importCorpus(corpusPath);
  if (rawArticles.length === 0) {
    throw new InvalidCorpusFormat("No valid articles found in corpus");
  }

  const langSample = randomSample(
    rawArticles,
    Math.min(20, rawArticles.length),
  );
  const preferredLanguage = detectLanguage(langSample.map((a) => a.markdown));

  const author: Author = {
    id: authorId,
    name,
    slug,
    preferred_language: preferredLanguage,
    created_at: now(),
  };

  const sample = randomSample(rawArticles, Math.min(5, rawArticles.length));
  let excerpts = "";
  for (const a of sample) {
    const text = a.markdown;
    const preview =
      text.slice(0, 800) +
      "\n...\n" +
      (text.length > 400 ? text.slice(-400) : "");
    excerpts += `\n--- ${a.title ?? "untitled"} ---\n${preview}\n`;
  }

  const [cleaningRules, cleaningMeta] = await llm.extract(
    deriveCleaningRulesPrompt(excerpts),
    {
      model: modelWrite,
      schema: CleaningRulesSchema,
      temperature: 0.0,
    },
  );

  if (progress)
    await progress.onStageFinish(LLMCallStage.DERIVE_CLEANING_RULES, {
      cost: cleaningMeta.cost,
    });

  const total = rawArticles.length;
  const cleanedArticles: CorpusArticle[] = [];
  for (let idx = 0; idx < rawArticles.length; idx++) {
    const article = rawArticles[idx]!;
    if (progress)
      await progress.onCleaningArticle(idx + 1, total, article.title ?? null);
    const cleaned = applyCleaningRules([article], cleaningRules);
    cleanedArticles.push(...cleaned);
  }

  const ruleSet: CleaningRuleSet = {
    id: newId(),
    author_id: authorId,
    rules: cleaningRules,
    derived_from: sample.map((a) => a.id),
    derived_at: now(),
    model_used: modelWrite,
  };

  await repo.saveAuthorProfile(author);
  await repo.saveCleanedCorpus(authorId, cleanedArticles);
  await repo.saveCleaningRules(authorId, ruleSet);

  // A2: Pick core samples
  if (progress) await progress.onStageStart(LLMCallStage.PICK_CORE_SAMPLES);

  let articlesSummary = "";
  for (const a of cleanedArticles) {
    const preview = a.markdown.slice(0, 200);
    articlesSummary += `\n--- ${a.id} | ${a.title ?? "untitled"} ---\n${preview}\n`;
  }

  const [coreResponse, coreMeta] = await llm.extract(
    pickCoreSamplesPrompt(articlesSummary),
    {
      model: modelLearn,
      schema: CoreSampleResponseSchema,
      temperature: 0.0,
    },
  );

  if (progress)
    await progress.onStageFinish(LLMCallStage.PICK_CORE_SAMPLES, {
      cost: coreMeta.cost,
    });

  const coreEntries: CoreSampleEntry[] = coreResponse.samples
    .slice(0, 5)
    .map((e) => ({
      corpus_article_id: e.corpus_article_id,
      justification: e.justification,
    }));

  const coreSelection: CoreSampleSelection = {
    id: newId(),
    samples: coreEntries,
    selected_at: now(),
    model_used: modelLearn,
  };

  await repo.saveCoresamples(authorId, coreSelection);

  // A3: Compute corpus stats
  const statsDict = computeLooStats(cleanedArticles);

  const corpusStats: CorpusStatistics = {
    id: newId(),
    author_id: authorId,
    ngram_overlap_p95: statsDict.ngram_overlap_p95,
    word_count_p5: statsDict.word_count_p5,
    word_count_p95: statsDict.word_count_p95,
    loo_hits_raw: statsDict.loo_hits_raw,
    computed_at: now(),
  };

  await repo.saveCorpusStats(authorId, corpusStats);

  return author;
}
