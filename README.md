# CopyCake

Generate articles that sound like a specific author, from raw input material.

Feed it a corpus of someone's writing. Feed it raw notes, a transcript, a rough draft, anything. It produces a finished article in that author's voice.

```
corpus.jsonl          raw material
(author's articles)   (notes, transcripts, drafts)
       │                      │
       └──────────┬───────────┘
                  │
              CopyCake
                  │
                  ▼
         draft.md
  (finished article in the
   author's voice and style)
```

## Example

Take author's [article](https://blog.lawrencejones.dev/building-ai-skills-like-checklists/) for example.
You download his articles in a jsonl file `copurs.jsonl`, you have some materials like `tests/raw_material_zh.md` (it's just a random conversation with AI, but it's enough to generate a full-structured article with CopyCake!)

Start to generate...

```bash
# export ANTHROPIC_BASE_URL=xxx; export ANTHROPIC_MODEL=yyy; export ANTHROPIC_API_KEY=your-key
# uv run copycake oneshot corpus.jsonl --input tests/raw_material_zh.md

Initializing new author: 'author'
  → derive_cleaning_rules .................................... ✓
  [1/42] article 1
  [2/42] article 2
  [3/42] article 3
  [4/42] article 4
  [5/42] article 5
  [6/42] article 6
  [7/42] article 7
  [8/42] article 8
  [9/42] article 9
  [10/42] article 10
  [11/42] article 11
  [12/42] article 12
  [13/42] article 13
  [14/42] article 14
  [15/42] article 15
  [16/42] article 16
  [17/42] article 17
  [18/42] article 18
  [19/42] article 19
  [20/42] article 20
  [21/42] article 21
  [22/42] article 22
  [23/42] article 23
  [24/42] article 24
  [25/42] article 25
  [26/42] article 26
  [27/42] article 27
  [28/42] article 28
  [29/42] article 29
  [30/42] article 30
  [31/42] article 31
  [32/42] article 32
  [33/42] article 33
  [34/42] article 34
  [35/42] article 35
  [36/42] article 36
  [37/42] article 37
  [38/42] article 38
  [39/42] article 39
  [40/42] article 40
  [41/42] article 41
  [42/42] article 42
  → pick_core_samples .............................. ✓
Author created: author
  → propose_topics .......................................... ✓
  4 candidate(s) — using first: Why Naive RAG Fails in Modern Production

[1/1] Why Naive RAG Fails in Modern Production
  → generate_draft ....................... ✓
  Saved: copycake-data/outputs/author/20260524122242-why-naive-rag-fails-in-modern-production/draft.md (ok)

```

Bellow is the comparison:

| Origin Author's | Raw Material (conversations, txt, transcripts...) | Generated |
| ------------  | ------------ | ------------  |
| [Article](https://blog.lawrencejones.dev/building-ai-skills-like-checklists/) | [Material](https://github.com/hashibit/copy-cake/blob/main/tests/raw_material_zh.md) |[Article](https://github.com/hashibit/copy-cake/blob/main/tests/sample_article.md)


## How it works

**One-time setup per author:**

1. **Derive cleaning rules**: samples corpus articles, identifies site-template noise (footers, CTAs, navigation fragments), applies the rules to the full corpus.
2. **Pick core samples**: selects 5 articles from the cleaned corpus that together maximize topic diversity, length variance, and structural range. These become permanent style references for all future generation.
3. **Compute corpus statistics**: calculates 8-gram overlap distribution and word count range across the corpus. Used as thresholds in mechanical checks.

**Per-article generation:**

1. **Input gate**: rejects input under 500 characters.
2. **Propose topics**: extracts up to 5 distinct, opinionated article candidates from the raw input. Each candidate has a topic, angle, target audience, supporting facts (with verbatim quotes), and editorial gaps.
3. **Generate draft**: writes the article using the 5 core samples as in-context style references, constrained to the chosen candidate's facts.
4. **Mechanical checks**: validates ngram overlap with corpus, absence of AI surface tells, no footer leakage, and word count within corpus range.
5. **Rewrite** (if needed): up to 2 rounds. Pure-code fixes first, LLM rewrite for the rest. Still failing after 2 rounds → hard fail, no output.
6. **Save**: writes draft to `copycake-data/outputs/{author}/{timestamp}-{slug}/draft.md`.


## Requirements

- Python 3.14+
- [uv](https://docs.astral.sh/uv/)
- An Anthropic API key

## Installation

```bash
git clone <repo>
cd copycake
uv sync
```

Set your API key:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

Or put it in a `.env` file at the project root:

```
ANTHROPIC_API_KEY=sk-ant-...
```

## Development (TypeScript)

```bash
npm install
```

Run commands without building:

```bash
npx tsx src/cli.ts oneshot corpus.jsonl --input material.txt
npx tsx src/cli.ts generate --input material.txt
npx tsx src/cli.ts list-authors
```

Or via npm script (note the `--` separator):

```bash
npm run dev -- oneshot corpus.jsonl --input material.txt
```

Type check:

```bash
npm run typecheck
```

Build for production:

```bash
npm run build
npx copycake oneshot corpus.jsonl --input material.txt
```

## Corpus format

A `.jsonl` file (JSON Lines) — one JSON object per line, each representing one article. The only required field is `markdown`:

```jsonl
{"markdown": "Full text of article one in markdown..."}
{"markdown": "Full text of article two in markdown..."}
{"markdown": "Full text of article three in markdown..."}
```

Recommended minimum: 20 articles. The pipeline is designed around 50.

## Usage

### `oneshot` — everything in one command

The primary command. Accepts a corpus and raw input, initializes the author if needed (or reuses a cached profile if the same corpus was used before), then generates an article.

```bash
uv run copycake oneshot corpus.jsonl --input material.txt
```

```bash
# Pipe raw input via stdin
cat notes.txt | uv run copycake oneshot corpus.jsonl

# Override the inferred author name
uv run copycake oneshot corpus.jsonl --input material.txt --name "Jane Smith"
```

**Cache behavior**: the corpus file is hashed (SHA-256). If an author profile already exists for that exact corpus, the initialization pipeline is skipped entirely.

### `init` — initialize an author separately

```bash
uv run copycake init "Jane Smith" corpus.jsonl
```

Analyzes the corpus and stores the author profile under `copycake-data/authors/jane-smith/`.

### `generate` — generate from an existing author

```bash
uv run copycake generate --input material.txt

# Specify author by slug if multiple authors exist
uv run copycake generate --author jane-smith --input material.txt

# Paste input interactively
uv run copycake generate
```

### `list-authors` — list initialized authors

```bash
uv run copycake list-authors
```

### `tui` — interactive terminal UI

```bash
uv run copycake tui
```

## Output

Articles are saved to:

```
copycake-data/
└── outputs/
    └── {author-slug}/
        └── {YYYYMMDDHHMMSS}-{article-slug}/
            ├── draft.md          ← the article
            ├── raw_input.txt
            ├── spec.json         ← topic, angle, facts, gaps
            ├── candidates.json   ← all proposed candidates
            └── mech_history.json ← mechanical check/rewrite trace
```

## Models

| Stage | Model |
|-------|-------|
| Cleaning rules | `claude-sonnet-4-6` |
| Core sample selection | `claude-opus-4-6` |
| Topic proposal | `claude-sonnet-4-6` |
| Draft generation | `claude-opus-4-6` |
| Mechanical rewrite | `claude-sonnet-4-6` |

Override via environment variables:

```
ANTHROPIC_LEARN_MODEL=claude-opus-4-6
ANTHROPIC_WRITE_MODEL=claude-sonnet-4-6
```

## Mechanical checks

The pipeline enforces five hard constraints on every draft:

| Check | What it catches |
|-------|----------------|
| `ngram_overlap` | Draft 8-grams overlap the corpus above the baseline (copying) |
| `surface_tells` | AI clichés: "in conclusion", "let's dive in", "I hope this helps", etc. |
| `footer_leakage` | Site boilerplate that survived corpus cleaning |
| `word_count_floor` | Draft shorter than corpus p5 word count |
| `word_count_ceiling` | Draft longer than corpus p95 word count |

All thresholds are derived from the author's own corpus, not hardcoded values.

## Limitations

- **Input must have a defensible angle.** The topic proposal stage requires at least one opinionated stance in the raw input. Purely descriptive material (product descriptions, flat summaries, lifestyle posts) will produce zero candidates and hard-fail.
- **Raw input only — no URL fetching.** Paste the text directly. Fetch URLs externally first.
- **No fact verification.** The pipeline collects verbatim quotes as provenance metadata but does not validate them. Review the draft before publishing.
- **One author per instance.** Multiple authors share the same `copycake-data/` directory and are identified by slug.
