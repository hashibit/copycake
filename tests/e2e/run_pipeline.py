"""End-to-end test: init author + generate article with custom API."""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

# Load .env from project root
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
env_path = PROJECT_ROOT / ".env"
if env_path.exists():
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())

CUSTOM_API_BASE = os.environ.get("ANTHROPIC_API_BASE", "https://coding.dashscope.aliyuncs.com/apps/anthropic")
CUSTOM_API_KEY = os.environ.get("ANTHROPIC_API_KEY", os.environ.get("ANTHROPIC_AUTH_TOKEN", ""))
MODEL = os.environ.get("ANTHROPIC_MODEL", "qwen3.6-plus")

sys.path.insert(0, str(PROJECT_ROOT / "src"))

from copycake.domain.checks import check_input_gate, mechanical_checks
from copycake.domain.loo import compute_loo_stats
from copycake.domain.models import CorpusArticle
from copycake.domain.ngram import eight_grams

CORPUS_PATH = Path("/Users/jiechen/work/code/cpp/dev/sensei/blog.lawrencejones.dev/blog.lawrencejones.dev.jsonl")
RAW_MATERIAL = Path(__file__).parent.parent / "raw_material.txt"


def load_corpus(path: Path) -> list[CorpusArticle]:
    articles = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                inner = data.get("data", data)
                md = inner.get("markdown", "")
                meta = inner.get("metadata", {})
                articles.append(CorpusArticle(
                    id=f"ca_{len(articles)}",
                    author_id="author_test",
                    markdown=md,
                    title=meta.get("og:title") or meta.get("title"),
                    language=meta.get("language", "en"),
                    word_count=len(md.split()),
                ))
            except Exception as e:
                print(f"  Skipping line: {e}")
    return articles


async def llm(prompt: str, *, model: str = MODEL, temp: float = 0.0, max_tok: int = 4000) -> str:
    from anthropic import AsyncAnthropic

    client = AsyncAnthropic(
        api_key=CUSTOM_API_KEY,
        base_url=CUSTOM_API_BASE,
    )
    resp = await client.messages.create(
        model=model,
        max_tokens=max_tok,
        temperature=temp,
        messages=[{"role": "user", "content": prompt}],
    )
    return " ".join(b.text for b in resp.content if hasattr(b, "text"))


async def main():
    print("=" * 60)
    print("Copycake MVP — End-to-End Test")
    print("=" * 60)

    # ── Connectivity ──
    print("\nTesting LLM connectivity...", flush=True)
    try:
        r = await llm("Say hello in 3 words.", max_tok=20)
        print(f"  Response: {r.strip()}")
    except Exception as e:
        print(f"  FAILED: {e}")
        return
    print()

    # ── Load corpus ──
    print(f"Loading corpus ({CORPUS_PATH.name})...", flush=True)
    articles = load_corpus(CORPUS_PATH)
    print(f"  {len(articles)} articles, {sum(len(a.markdown) for a in articles):,} chars")

    # ── A1: Cleaning rules ──
    sample = articles[:5]
    excerpts = ""
    for a in sample:
        t = a.markdown
        excerpts += f"\n--- {a.title or '?'} ---\n{t[:800]}\n...\n{t[-400:] if len(t) > 400 else ''}\n"

    prompt = f"""Analyze these 5 article excerpts and output cleaning rules to remove site-template noise. Output JSON only:
{{"regex_replace": [], "string_strip": [], "section_strip": []}}

{excerpts}

Be conservative."""

    print("\nA1: Deriving cleaning rules...", flush=True)
    resp = await llm(prompt, max_tok=2000)
    start, end = resp.find("{"), resp.rfind("}") + 1
    rules = json.loads(resp[start:end])
    print(f"  regex_replace: {len(rules.get('regex_replace', []))}, string_strip: {len(rules.get('string_strip', []))}")

    # Apply cleaning
    cleaned = []
    for art in articles:
        text = art.markdown
        for r in rules.get("regex_replace", []):
            try:
                text = re.sub(r["pattern"], r["replacement"], text)
            except Exception:
                pass
        for s in rules.get("string_strip", []):
            text = text.replace(s, "")
        cleaned.append(CorpusArticle(
            id=art.id, author_id=art.author_id, markdown=text,
            title=art.title, language=art.language, word_count=len(text.split()),
        ))
    print(f"  Cleaned avg wc: {sum(a.word_count for a in cleaned) // len(cleaned)}")

    # ── A2: Core samples ──
    summary = "".join(f"\n--- {a.id} | {a.title or '?'} ---\n{a.markdown[:200]}" for a in cleaned)
    print("\nA2: Picking core samples...", flush=True)
    resp = await llm(
        f"Select 5 articles maximizing topic/length/structural diversity. Output JSON array:\n"
        f'[{{"corpus_article_id":"id","justification":"reason"}}]\n\nArticles:\n{summary}',
        max_tok=2000,
    )
    start, end = resp.find("["), resp.rfind("]") + 1
    samples = json.loads(resp[start:end])[:5]
    for s in samples:
        print(f"  - {s['corpus_article_id']}: {s['justification']}")

    # Core sample text
    by_id = {a.id: a for a in cleaned}
    core_text = "".join(
        f"\n--- {by_id[s['corpus_article_id']].title} ---\n{by_id[s['corpus_article_id']].markdown[:2000]}\n"
        for s in samples if s["corpus_article_id"] in by_id
    )

    # ── A3: Corpus stats ──
    print("\nA3: Computing corpus stats...", flush=True)
    stats = compute_loo_stats(cleaned)
    print(f"  ngram_p95={stats['ngram_overlap_p95']}, wc_p5={stats['word_count_p5']}, wc_p95={stats['word_count_p95']}")
    corpus_grams = set()
    for a in cleaned:
        corpus_grams |= eight_grams(a.markdown)
    print(f"  corpus 8-grams: {len(corpus_grams):,}")

    # ── B0: Input gate ──
    raw_input = RAW_MATERIAL.read_text(encoding="utf-8")
    gate = check_input_gate(raw_input)
    if gate is not None:
        print(f"\nB0: Input too thin ({gate} chars). Aborting.")
        return
    print(f"\nB0: Input gate passed ({len(raw_input):,} chars)")

    # ── B1: Ingest ──
    print("\nB1: Proposing topics...", flush=True)
    resp = await llm(
        f"""Enumerate writeable article candidates from this raw material. Output JSON:
{{"candidates":[{{"topic":"","angle":"","target_audience":"","facts":[{{"claim":"","verbatim_quote":""}}],"gaps":[],"rationale":""}}]}}

Raw input (first 6000 chars):
{raw_input[:6000]}""",
        max_tok=4000,
    )
    start, end = resp.find("{"), resp.rfind("}") + 1
    data = json.loads(resp[start:end])
    candidates = data.get("candidates", [])[:5]
    print(f"  {len(candidates)} candidates:")
    for i, c in enumerate(candidates):
        print(f"    {i+1}. {c['topic']} — {c['angle'][:80]}")
    if not candidates:
        print("  No candidates. Aborting.")
        return

    # ── B2: Generate ──
    cand = candidates[0]
    facts = "\n".join(f"- {f['claim']} (src: \"{f.get('verbatim_quote','')[:60]}\")" for f in cand.get("facts", []))
    print(f"\nB2: Generating draft (topic: {cand['topic']})...", flush=True)
    draft = await llm(
        f"""Write an article in the style of these core samples.

## Core Samples (style references)
{core_text[:5000]}

## Spec
Topic: {cand['topic']}
Angle: {cand['angle']}
Audience: {cand['target_audience']}
Facts: {facts}

## Constraints
- Word count: {stats['word_count_p5']}–{stats['word_count_p95']} words
- No AI cliché phrases
- Match the author's voice
- Output markdown""",
        temp=0.3,
        max_tok=8000,
    )
    wc = len(draft.split())
    print(f"  Draft: {wc} words")

    # ── B3: Mechanical checks ──
    print("\nB3: Mechanical checks...", flush=True)
    surface_tells = ["in conclusion", "let's dive in", "i hope this helps", "it's important to note"]
    failures = mechanical_checks(draft, corpus_grams, surface_tells, [], stats)
    if failures:
        for f in failures:
            print(f"  FAIL: {f.check} — {f.details}")
    else:
        print("  All passed!")

    # ── Save ──
    out = Path(__file__).parent / "test_output"
    out.mkdir(exist_ok=True)
    (out / "draft.md").write_text(draft, encoding="utf-8")
    print(f"\nDraft saved: {out / 'draft.md'}")
    print(f"\nPreview:\n{'─' * 40}")
    print(" ".join(draft.split()[:150]))
    print("\n...")
    print("\n" + "=" * 60)
    print("Test complete!")


if __name__ == "__main__":
    asyncio.run(main())
