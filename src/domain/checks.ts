/**
 * Mechanical checks — pure function, no I/O.
 * Hard constraints for draft validation. Empty return array = all pass.
 * Mirrors src/copycake/domain/checks.py.
 */

import { eightGrams, ngramOverlapHits } from './ngram.js';
import { wordCount } from './textUtils.js';
import { CheckName, type CheckFailure } from './models.js';

export const DEFAULT_SURFACE_TELLS: string[] = [
  'in conclusion',
  "let's dive in",
  'I hope this helps',
  "it's important to note",
  'at the end of the day',
  "in today's fast-paced world",
  'the bottom line',
  'without further ado',
  'in this article we will',
  'as we have seen',
];

export interface CorpusStats {
  ngram_overlap_p95: number;
  word_count_p5: number;
  word_count_p95: number;
}

/** B0: return effective character count if < 500, else null. */
export function checkInputGate(rawInput: string): number | null {
  const effective = rawInput.trim().length;
  return effective < 500 ? effective : null;
}

/** B1.5: return true if candidates list is empty (should fail). */
export function checkCandidates(candidates: unknown[]): boolean {
  return candidates.length === 0;
}

/** Run all mechanical checks on draft. Returns array of failures; empty = all pass. */
export function mechanicalChecks(
  draft: string,
  corpusGrams: Set<string>,
  surfaceTells: string[],
  cleaningRulesMarkers: string[],
  stats: CorpusStats,
  lang = 'en',
): CheckFailure[] {
  const failures: CheckFailure[] = [];

  // 1. N-gram overlap
  const draftGrams = eightGrams(draft, lang);
  const overlap = ngramOverlapHits(draftGrams, corpusGrams);
  const threshold = stats.ngram_overlap_p95;
  if (overlap > threshold) {
    failures.push({ check: CheckName.NGRAM_OVERLAP, details: { overlap, threshold } });
  }

  // 2. Surface tells
  const draftLower = draft.toLowerCase();
  const matchedTells = surfaceTells.filter((t) => draftLower.includes(t.toLowerCase()));
  if (matchedTells.length > 0) {
    failures.push({ check: CheckName.SURFACE_TELLS, details: { matched_tells: matchedTells } });
  }

  // 3. Footer leakage
  const leaked = cleaningRulesMarkers.filter((m) => draft.includes(m));
  if (leaked.length > 0) {
    failures.push({ check: CheckName.FOOTER_LEAKAGE, details: { leaked_markers: leaked } });
  }

  // 4. Word count floor
  const wc = wordCount(draft, lang);
  const floor = stats.word_count_p5;
  if (wc < floor) {
    failures.push({ check: CheckName.WORD_COUNT_FLOOR, details: { word_count: wc, floor } });
  }

  // 5. Word count ceiling
  const ceiling = stats.word_count_p95;
  if (wc > ceiling) {
    failures.push({ check: CheckName.WORD_COUNT_CEILING, details: { word_count: wc, ceiling } });
  }

  return failures;
}
