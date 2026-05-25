/**
 * Corpus loader — loads cleaned corpus with 8-gram cache.
 * Mirrors src/copycake/services/corpus_loader.py.
 */

import { eightGrams } from '../domain/ngram.js';
import type { CorpusArticle } from '../domain/models.js';
import type { AuthorRepository } from '../infra/storage.js';

export class CorpusLoader {
  private corpus: CorpusArticle[] | null = null;
  private grams: Set<string> | null = null;

  constructor(private readonly repo: AuthorRepository) {}

  async load(authorId: string): Promise<CorpusArticle[]> {
    if (!this.corpus) {
      this.corpus = await this.repo.loadCleanedCorpus(authorId);
    }
    return this.corpus;
  }

  async getCorpusGrams(authorId: string): Promise<Set<string>> {
    if (!this.grams) {
      const articles = await this.load(authorId);
      this.grams = new Set<string>();
      for (const article of articles) {
        for (const gram of eightGrams(article.markdown, article.language)) {
          this.grams.add(gram);
        }
      }
    }
    return this.grams;
  }

  async getCoreSamplesText(authorId: string): Promise<string> {
    const core = await this.repo.loadCoreSamples(authorId);
    if (!core) return '';

    const articles = await this.load(authorId);
    const byId = new Map(articles.map((a) => [a.id, a]));

    const parts: string[] = [];
    for (const entry of core.samples) {
      const article = byId.get(entry.corpus_article_id);
      if (article) {
        parts.push(`--- Sample: ${article.title ?? 'untitled'} ---\n${article.markdown}`);
      }
    }

    return parts.join('\n\n');
  }
}
