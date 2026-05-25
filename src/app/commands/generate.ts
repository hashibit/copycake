/**
 * GenerateCommand — orchestrates per-article generation.
 * Mirrors src/copycake/app/commands/generate.py.
 */

import { checkCandidates, checkInputGate } from '../../domain/checks.js';
import { InputTooThin, SpecAmbiguous } from '../../domain/exceptions.js';
import type { Article, AuthorID, TopicCandidate } from '../../domain/models.js';
import type { AnthropicClient } from '../../infra/llm.js';
import type { ArticleRepository, AuthorRepository } from '../../infra/storage.js';
import type { ProgressSink } from '../../services/index.js';
import { proposeTopics } from '../../services/topicProposer.js';
import { generateArticle } from '../../services/articleGenerator.js';
import { translateArticle } from '../../services/articleTranslator.js';
import type { CorpusLoader } from '../../services/corpusLoader.js';

export class GenerateCommand {
  constructor(
    private readonly llm: AnthropicClient,
    private readonly authorRepo: AuthorRepository,
    private readonly articleRepo: ArticleRepository,
    private readonly corpusLoader: CorpusLoader,
    private readonly modelWrite = 'claude-sonnet-4-6',
    private readonly modelLearn = 'claude-opus-4-6',
  ) {}

  async propose(rawInput: string, progress: ProgressSink | null = null): Promise<TopicCandidate[]> {
    const thin = checkInputGate(rawInput);
    if (thin !== null) throw new InputTooThin(thin);

    const candidates = await proposeTopics(rawInput, this.llm, {
      model: this.modelWrite,
      progress: progress ?? undefined,
    });

    if (checkCandidates(candidates)) throw new SpecAmbiguous('no_writeable_candidates');

    return candidates;
  }

  async execute(options: {
    authorId: AuthorID;
    authorSlug: string;
    rawInput: string;
    chosen: TopicCandidate[];
    translationLangs?: string[];
    progress?: ProgressSink | null;
  }): Promise<Article[]> {
    const { authorId, authorSlug, rawInput, chosen, translationLangs, progress = null } = options;

    const author = await this.authorRepo.loadAuthor(authorSlug);
    const lang = author?.preferred_language ?? 'en';

    const corpusGrams = await this.corpusLoader.getCorpusGrams(authorId);
    const coreSamplesText = await this.corpusLoader.getCoreSamplesText(authorId);

    const stats = await this.authorRepo.loadCorpusStats(authorId);
    if (!stats) throw new SpecAmbiguous('no_corpus_stats');

    const corpusStats = {
      ngram_overlap_p95: stats.ngram_overlap_p95,
      word_count_p5: stats.word_count_p5,
      word_count_p95: stats.word_count_p95,
    };

    const surfaceTells = await this.authorRepo.loadSurfaceTells(authorId);
    const cleaningRules = await this.authorRepo.loadCleaningRules(authorId);
    const cleaningMarkers = cleaningRules?.rules.string_strip ?? [];

    const results: Article[] = [];
    for (const cand of chosen) {
      let article = await generateArticle({
        authorId,
        rawInput,
        chosenCandidate: cand,
        coreSamplesText,
        corpusGrams,
        surfaceTells,
        cleaningMarkers,
        corpusStats,
        lang,
        progress,
        llm: this.llm,
        articleRepo: this.articleRepo,
        modelLearn: this.modelLearn,
        modelWrite: this.modelWrite,
      });

      if (translationLangs?.length && article.draft_markdown) {
        article = await translateArticle(article, translationLangs, this.llm, {
          progress: progress ?? undefined,
          model: this.modelWrite,
        });
      }

      results.push(article);
      await this.articleRepo.saveArticle(article);
      await this.articleRepo.appendIndex(authorId, article);
    }

    return results;
  }
}
