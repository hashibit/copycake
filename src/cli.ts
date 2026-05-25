#!/usr/bin/env node
/**
 * CLI entry point — Commander commands.
 * Mirrors src/copycake/tui/cli.py (non-TUI commands only).
 */

import { program } from 'commander';
import * as readline from 'readline';
import crypto from 'crypto';
import fs from 'fs';
import * as fsp from 'fs/promises';
import { wire, wireForArticle } from './app/wiring.js';
import { InitAuthorCommand } from './app/commands/initAuthor.js';
import { GenerateCommand } from './app/commands/generate.js';
import { CorpusLoader } from './services/corpusLoader.js';
import { LLMCallStage, type LLMCallStage as LLMCallStageType } from './domain/models.js';
import type { ProgressSink } from './services/index.js';
import type { LLMCallMetadata } from './domain/models.js';

// ── Progress sink ────────────────────────────────────────────────────────────

class CliProgress implements ProgressSink {
  private ticker: NodeJS.Timeout | null = null;

  async onStageStart(stage: LLMCallStageType): Promise<void> {
    process.stdout.write(`  → ${stage} `);
    this.ticker = setInterval(() => process.stdout.write('.'), 3000);
  }

  async onStageFinish(_stage: LLMCallStageType, options: { cost: number }): Promise<void> {
    if (this.ticker) {
      clearInterval(this.ticker);
      this.ticker = null;
    }
    const costStr = options.cost > 0 ? ` $${options.cost.toFixed(4)}` : '';
    process.stdout.write(` ✓${costStr}\n`);
  }

  async onLlmCall(_metadata: LLMCallMetadata): Promise<void> {}

  async onCleaningArticle(current: number, total: number, title: string | null): Promise<void> {
    console.log(`  [${current}/${total}] ${title ?? `article ${current}`}`);
  }
}

// ── Helpers ──────────────────────────────────────────────────────────────────

async function readStdin(): Promise<string> {
  const rl = readline.createInterface({ input: process.stdin, terminal: false });
  const lines: string[] = [];
  for await (const line of rl) lines.push(line);
  return lines.join('\n');
}

async function corpusSha256(filePath: string): Promise<string> {
  const content = await fsp.readFile(filePath);
  return crypto.createHash('sha256').update(content).digest('hex');
}

async function proposeAndGenerate(
  ctx: ReturnType<typeof wire>,
  selected: { slug: string; id?: string },
  rawInput: string,
): Promise<void> {
  const wiredCtx = wireForArticle(ctx, selected.slug);
  const corpusLoader = new CorpusLoader(wiredCtx.authorRepo);
  const cmd = new GenerateCommand(
    wiredCtx.llm,
    wiredCtx.authorRepo,
    wiredCtx.articleRepo,
    corpusLoader,
    wiredCtx.modelWrite,
    wiredCtx.modelLearn,
  );

  const candidates = await cmd.propose(rawInput, new CliProgress());
  const chosen = [candidates[0]!];
  console.log(`  ${candidates.length} candidate(s) — using first: ${candidates[0]!.topic}`);

  const total = chosen.length;
  for (let i = 0; i < chosen.length; i++) {
    const cand = chosen[i]!;
    console.log(`\n[${i + 1}/${total}] ${cand.topic}`);
    const results = await cmd.execute({
      authorId: selected.slug,
      authorSlug: selected.slug,
      rawInput,
      chosen: [cand],
      progress: new CliProgress(),
    });
    for (const article of results) {
      if (article.draft_markdown) {
        const ts = article.created_at
          .toISOString()
          .replace(/[-:T.Z]/g, '')
          .slice(0, 14);
        const dirname = `${ts}-${article.slug}`;
        console.log(
          `  Saved: copycake-data/outputs/${selected.slug}/${dirname}/draft.md (${article.status})`,
        );
      } else {
        console.log(`  Status: ${article.status}`);
      }
    }
  }
}

// ── Commands ─────────────────────────────────────────────────────────────────

program.name('copycake').description('AI-assisted blog article generator').version('0.1.0');

program
  .command('init <name> <corpus>')
  .description('Initialize a new author with corpus')
  .action(async (name: string, corpus: string) => {
    const ctx = wire();
    const cmd = new InitAuthorCommand(
      ctx.llm,
      ctx.authorRepo,
      ctx.modelWrite,
      ctx.modelLearn,
    );
    const result = await cmd.execute(name, corpus, new CliProgress());
    console.log(`Author created: ${result.slug}`);
    console.log(`Profile: authors/${result.slug}/profile.json`);
  });

program
  .command('generate')
  .description('Generate article(s) from raw input')
  .option('-a, --author <slug>', 'Author slug (default: first)', '')
  .option('-i, --input <file>', 'Input text file')
  .action(async (opts: { author: string; input?: string }) => {
    const ctx = wire();
    const authors = await ctx.authorRepo.listAuthors();
    if (authors.length === 0) {
      console.error("No authors found. Run 'copycake init' first.");
      process.exit(1);
    }

    const selected = opts.author
      ? authors.find((a) => a.slug === opts.author)
      : authors[0];

    if (!selected) {
      console.error(`Author '${opts.author}' not found.`);
      process.exit(1);
    }

    let rawInput: string;
    if (opts.input) {
      rawInput = await fsp.readFile(opts.input, 'utf-8');
    } else {
      console.log('Paste your raw input (Ctrl-D to finish):');
      rawInput = await readStdin();
    }

    await proposeAndGenerate(ctx, selected, rawInput);
  });

program
  .command('oneshot <corpus>')
  .description('One-shot: init author from corpus (cached) then generate an article')
  .option('-i, --input <file>', 'Input text file')
  .option('-n, --name <name>', 'Author name', '')
  .action(async (corpus: string, opts: { input?: string; name: string }) => {
    const ctx = wire();

    const hash = await corpusSha256(corpus);
    let selected = await ctx.authorRepo.findAuthorByCorpusHash(hash);

    if (selected) {
      console.log(`Reusing cached author: ${selected.slug}`);
    } else {
      const authorName = opts.name.trim() || 'author';
      console.log(`Initializing new author: '${authorName}'`);
      const initCmd = new InitAuthorCommand(ctx.llm, ctx.authorRepo, ctx.modelWrite, ctx.modelLearn);
      selected = await initCmd.execute(authorName, corpus, new CliProgress());
      await ctx.authorRepo.saveCorpusHash(selected.slug, hash);
      console.log(`Author created: ${selected.slug}`);
    }

    let rawInput: string;
    if (opts.input) {
      rawInput = await fsp.readFile(opts.input, 'utf-8');
    } else {
      console.log('Paste your raw input (Ctrl-D to finish):');
      rawInput = await readStdin();
    }

    await proposeAndGenerate(ctx, selected, rawInput);
  });

program
  .command('list-authors')
  .description('List initialized authors')
  .action(async () => {
    const ctx = wire();
    const authors = await ctx.authorRepo.listAuthors();
    if (authors.length === 0) {
      console.log('No authors found.');
      return;
    }
    for (const a of authors) {
      console.log(`  ${a.slug}  (${a.name})`);
    }
  });

program.parseAsync(process.argv).catch((e: unknown) => {
  console.error(e instanceof Error ? e.message : String(e));
  process.exit(1);
});
