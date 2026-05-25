/**
 * Corpus statistics — leave-one-out (LOO) 8-gram analysis and word count percentiles.
 * Pure functions, no I/O. Mirrors src/copycake/domain/loo.py.
 */

import { eightGrams, ngramOverlapHits } from './ngram.js';
import { wordCount } from './textUtils.js';
import type { CorpusArticle } from './models.js';

function percentile(sortedValues: number[], p: number): number {
  if (sortedValues.length === 0) return 0;
  const k = (sortedValues.length - 1) * (p / 100);
  const f = Math.floor(k);
  const c = f + 1;
  if (c >= sortedValues.length) return sortedValues[f]!;
  const d0 = sortedValues[f]! * (c - k);
  const d1 = sortedValues[c]! * (k - f);
  return Math.floor(d0 + d1);
}

export interface LooStats {
  loo_hits_raw: number[];
  ngram_overlap_p95: number;
  word_count_p5: number;
  word_count_p95: number;
}

/** Compute leave-one-out 8-gram statistics and word count percentiles. */
export function computeLooStats(articles: CorpusArticle[]): LooStats {
  const allGrams = articles.map((a) => eightGrams(a.markdown, a.language));

  const looHits: number[] = [];
  for (let i = 0; i < allGrams.length; i++) {
    const others = new Set<string>();
    for (let j = 0; j < allGrams.length; j++) {
      if (j !== i) {
        for (const g of allGrams[j]!) others.add(g);
      }
    }
    looHits.push(ngramOverlapHits(allGrams[i]!, others));
  }

  const sortedHits = [...looHits].sort((a, b) => a - b);
  const sortedWords = articles
    .map((a) => wordCount(a.markdown, a.language))
    .sort((a, b) => a - b);

  return {
    loo_hits_raw: looHits,
    ngram_overlap_p95: percentile(sortedHits, 95),
    word_count_p5: percentile(sortedWords, 5),
    word_count_p95: percentile(sortedWords, 95),
  };
}
