/** N-gram utilities — pure functions. Mirrors src/copycake/domain/ngram.py. */

import { tokenize } from './textUtils.js';

/** Extract all 8-grams from text, tokenised according to language. */
export function eightGrams(text: string, lang = 'en'): Set<string> {
  const tokens = tokenize(text, lang);
  if (tokens.length < 8) return new Set();
  const grams = new Set<string>();
  for (let i = 0; i <= tokens.length - 8; i++) {
    grams.add(tokens.slice(i, i + 8).join('\x00'));
  }
  return grams;
}

/** Count how many 8-grams from set A appear in set B. */
export function ngramOverlapHits(a: Set<string>, b: Set<string>): number {
  let count = 0;
  for (const gram of a) {
    if (b.has(gram)) count++;
  }
  return count;
}
