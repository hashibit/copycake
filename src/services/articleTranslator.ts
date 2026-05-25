/**
 * Article translator — post-generation translation into additional languages.
 * Mirrors src/copycake/services/article_translator.py.
 */

import fs from "fs";
import path from "path";
import {
  LLMCallStage,
  type Article,
  type ArticleTranslation,
} from "../domain/models.js";

import { wordCount } from "../domain/textUtils.js";
import { PROMPTS_DIR, type AnthropicClient } from "../infra/llm.js";
import { now } from "../infra/clock.js";
import type { ProgressSink } from "./index.js";

const LANGUAGE_NAMES: Record<string, string> = {
  en: "English",
  zh: "Simplified Chinese",
  ja: "Japanese",
  ko: "Korean",
  fr: "French",
  de: "German",
  es: "Spanish",
  pt: "Portuguese",
};

function languageName(lang: string): string {
  return LANGUAGE_NAMES[lang] ?? lang;
}

function translatePrompt(draft: string, targetLanguage: string): string {
  const template = fs.readFileSync(
    path.join(PROMPTS_DIR, "translate_article.md"),
    "utf-8",
  );
  return template
    .replace("{target_language}", languageName(targetLanguage))
    .replace("{draft}", draft);
}

export async function translateArticle(
  article: Article,
  targetLanguages: string[],
  llm: AnthropicClient,
  options: { progress?: ProgressSink; model?: string } = {},
): Promise<Article> {
  if (!article.draft_markdown) return article;

  const { model = "claude-sonnet-4-6", progress } = options;
  const existingLangs = new Set(
    (article.translations ?? []).map((t) => t.language),
  );

  const translations: ArticleTranslation[] = [...(article.translations ?? [])];

  for (const lang of targetLanguages) {
    if (lang === article.language || existingLangs.has(lang)) continue;

    if (progress) await progress.onStageStart(LLMCallStage.TRANSLATE_ARTICLE);

    const prompt = translatePrompt(article.draft_markdown, lang);
    const [translatedDraft, meta] = await llm.generate(prompt, {
      model,
      temperature: 0.3,
    });

    if (progress)
      await progress.onStageFinish(LLMCallStage.TRANSLATE_ARTICLE, {
        cost: meta.cost,
      });

    translations.push({
      language: lang,
      draft_markdown: translatedDraft,
      word_count: wordCount(translatedDraft, lang),
      translated_at: now(),
    });
    existingLangs.add(lang);
  }

  return { ...article, translations };
}
