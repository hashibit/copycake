/** Text utilities — pure functions. Mirrors src/copycake/domain/text_utils.py. */

const CJK_LANGS = new Set(['zh', 'ja', 'ko']);

/** Split text into tokens appropriate for the given language. */
export function tokenize(text: string, lang = 'en'): string[] {
  if (CJK_LANGS.has(lang)) {
    return Array.from(text.toLowerCase().replace(/ /g, ''));
  }
  return text.toLowerCase().split(/\s+/).filter(Boolean);
}

/** Count tokens in text for the given language. */
export function wordCount(text: string, lang = 'en'): number {
  return tokenize(text, lang).length;
}

/** Collapse multiple whitespace into single spaces, strip. */
export function normalizeWhitespace(text: string): string {
  return text.replace(/\s+/g, ' ').trim();
}

/** Convert text to a URL-safe slug. */
export function slugify(text: string, maxLen = 48): string {
  let s = text.toLowerCase();
  s = s.replace(/[^a-z0-9]+/g, '-');
  s = s.replace(/^-+|-+$/g, '');
  return s.slice(0, maxLen).replace(/-+$/, '');
}

/** Detect the dominant language from a list of text samples. */
export function detectLanguage(texts: string[]): string {
  let cjkChars = 0;
  let asciiChars = 0;

  for (const text of texts) {
    for (const ch of text) {
      const cp = ch.codePointAt(0) ?? 0;
      if (
        (cp >= 0x4e00 && cp <= 0x9fff) || // CJK Unified Ideographs
        (cp >= 0x3040 && cp <= 0x30ff) || // Hiragana / Katakana
        (cp >= 0xac00 && cp <= 0xd7af)    // Hangul
      ) {
        cjkChars++;
      } else if (cp < 128 && /[a-zA-Z]/.test(ch)) {
        asciiChars++;
      }
    }
  }

  if (cjkChars === 0 && asciiChars === 0) return 'en';

  const ratio = cjkChars / (cjkChars + asciiChars);
  if (ratio > 0.3) {
    const sample = texts.slice(0, 5).join(' ');
    const hasKana = /[\u3040-\u30ff]/.test(sample);
    return hasKana ? 'ja' : 'zh';
  }

  return 'en';
}
