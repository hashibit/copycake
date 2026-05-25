/**
 * Storage — filesystem-based repositories for Author and Article aggregates.
 * Mirrors src/copycake/infra/storage.py.
 */

import fs from 'fs';
import fsp from 'fs/promises';
import path from 'path';
import crypto from 'crypto';

import {
  AuthorSchema,
  CorpusArticleSchema,
  CleaningRuleSetSchema,
  CoreSampleSelectionSchema,
  CorpusStatisticsSchema,
  ArticleSchema,
  ArticleStatus,
  toJsonString,
  type Author,
  type AuthorID,
  type ArticleID,
  type Article,
  type CorpusArticle,
  type CleaningRuleSet,
  type CoreSampleSelection,
  type CorpusStatistics,
  type LLMCall,
  type TopicCandidate,
} from '../domain/models.js';
import { StorageError } from '../domain/exceptions.js';
import { DEFAULT_SURFACE_TELLS } from '../domain/checks.js';
import { now } from './clock.js';

// ── AuthorRepository interface ───────────────────────────────────────────────

export interface AuthorRepository {
  importCorpus(source: string): Promise<CorpusArticle[]>;
  saveCleaningRules(authorId: AuthorID, ruleSet: CleaningRuleSet): Promise<void>;
  loadCleaningRules(authorId: AuthorID): Promise<CleaningRuleSet | null>;
  saveCoresamples(authorId: AuthorID, selection: CoreSampleSelection): Promise<void>;
  loadCoreSamples(authorId: AuthorID): Promise<CoreSampleSelection | null>;
  saveCorpusStats(authorId: AuthorID, stats: CorpusStatistics): Promise<void>;
  loadCorpusStats(authorId: AuthorID): Promise<CorpusStatistics | null>;
  loadCorpus(authorId: AuthorID): Promise<CorpusArticle[]>;
  loadCleanedCorpus(authorId: AuthorID): Promise<CorpusArticle[]>;
  saveCleanedCorpus(authorId: AuthorID, articles: CorpusArticle[]): Promise<void>;
  listAuthors(): Promise<Author[]>;
  loadAuthor(slug: string): Promise<Author | null>;
  saveAuthorProfile(author: Author): Promise<void>;
  loadSurfaceTells(authorId: AuthorID): Promise<string[]>;
  saveCorpusHash(authorId: AuthorID, hash: string): Promise<void>;
  findAuthorByCorpusHash(hash: string): Promise<Author | null>;
}

// ── ArticleRepository interface ──────────────────────────────────────────────

export interface ArticleRepository {
  saveArticle(article: Article): Promise<void>;
  loadArticle(articleId: ArticleID): Promise<Article | null>;
  listArticles(authorId: AuthorID): Promise<Article[]>;
  appendIndex(authorId: AuthorID, article: Article): Promise<void>;
  saveLlmCall(authorId: AuthorID, articleId: ArticleID, call: LLMCall): Promise<void>;
  saveCandidates(authorId: AuthorID, articleId: ArticleID, candidates: TopicCandidate[]): Promise<void>;
  articleDir(authorSlug: string, articleId: ArticleID): string;
  repairOrphans(authorSlug: string): Promise<void>;
}

// ── FileAuthorRepository ─────────────────────────────────────────────────────

export class FileAuthorRepository implements AuthorRepository {
  constructor(private readonly baseDir: string) {}

  private authorDir(slug: string): string {
    return path.join(this.baseDir, 'authors', slug);
  }

  async importCorpus(source: string): Promise<CorpusArticle[]> {
    const content = await fsp.readFile(source, 'utf-8');
    const articles: CorpusArticle[] = [];

    for (const [lineNo, rawLine] of content.split('\n').entries()) {
      const line = rawLine.trim();
      if (!line) continue;
      try {
        const data = JSON.parse(line) as Record<string, unknown>;
        const inner = (data['data'] as Record<string, unknown> | undefined) ?? data;
        if (typeof inner !== 'object' || inner === null) throw new Error('Invalid line format');
        const md = (inner['markdown'] as string | undefined) ?? '';
        articles.push({
          id: `ca_${articles.length}`,
          author_id: '',
          markdown: md,
          language: 'en',
          word_count: md.split(/\s+/).filter(Boolean).length,
        });
      } catch (e) {
        throw new StorageError(`Corpus line ${lineNo + 1}: ${e}`);
      }
    }

    return articles;
  }

  private async readJsonlCorpus(filePath: string): Promise<CorpusArticle[]> {
    if (!fs.existsSync(filePath)) return [];
    const content = await fsp.readFile(filePath, 'utf-8');
    const articles: CorpusArticle[] = [];

    for (const rawLine of content.split('\n')) {
      const line = rawLine.trim();
      if (!line) continue;
      try {
        const data = JSON.parse(line) as Record<string, unknown>;
        const inner = (data['data'] as Record<string, unknown> | undefined) ?? data;
        if (typeof inner !== 'object' || inner === null) continue;

        if ('id' in inner) {
          articles.push(CorpusArticleSchema.parse(inner));
        } else {
          const md = (inner['markdown'] as string | undefined) ?? '';
          articles.push({
            id: `ca_${articles.length}`,
            author_id: '',
            markdown: md,
            language: 'en',
            word_count: md.split(/\s+/).filter(Boolean).length,
          });
        }
      } catch {
        continue;
      }
    }

    return articles;
  }

  private async writeJson(filePath: string, data: unknown): Promise<void> {
    await fsp.mkdir(path.dirname(filePath), { recursive: true });
    await fsp.writeFile(filePath, toJsonString(data), 'utf-8');
  }

  private async readJson(filePath: string): Promise<unknown | null> {
    if (!fs.existsSync(filePath)) return null;
    const content = await fsp.readFile(filePath, 'utf-8');
    return JSON.parse(content) as unknown;
  }

  private async writeJsonl(filePath: string, items: unknown[]): Promise<void> {
    await fsp.mkdir(path.dirname(filePath), { recursive: true });
    const lines = items.map((item) => toJsonString(item, 0)).join('\n') + '\n';
    await fsp.writeFile(filePath, lines, 'utf-8');
  }

  private async readJsonl(filePath: string): Promise<unknown[]> {
    if (!fs.existsSync(filePath)) return [];
    const content = await fsp.readFile(filePath, 'utf-8');
    const items: unknown[] = [];
    for (const rawLine of content.split('\n')) {
      const line = rawLine.trim();
      if (line) {
        try {
          items.push(JSON.parse(line));
        } catch {
          continue;
        }
      }
    }
    return items;
  }

  async saveCleaningRules(authorId: AuthorID, ruleSet: CleaningRuleSet): Promise<void> {
    const filePath = path.join(this.baseDir, 'authors', authorId, 'cleaning_rules.json');
    await this.writeJson(filePath, ruleSet);
  }

  async loadCleaningRules(authorId: AuthorID): Promise<CleaningRuleSet | null> {
    const filePath = path.join(this.baseDir, 'authors', authorId, 'cleaning_rules.json');
    const data = await this.readJson(filePath);
    if (data === null) return null;
    return CleaningRuleSetSchema.parse(data);
  }

  async saveCoresamples(authorId: AuthorID, selection: CoreSampleSelection): Promise<void> {
    const filePath = path.join(this.baseDir, 'authors', authorId, 'core_samples.json');
    await this.writeJson(filePath, selection);
  }

  async loadCoreSamples(authorId: AuthorID): Promise<CoreSampleSelection | null> {
    const filePath = path.join(this.baseDir, 'authors', authorId, 'core_samples.json');
    const data = await this.readJson(filePath);
    if (data === null) return null;
    return CoreSampleSelectionSchema.parse(data);
  }

  async saveCorpusStats(authorId: AuthorID, stats: CorpusStatistics): Promise<void> {
    const filePath = path.join(this.baseDir, 'authors', authorId, 'corpus_stats.json');
    await this.writeJson(filePath, stats);
  }

  async loadCorpusStats(authorId: AuthorID): Promise<CorpusStatistics | null> {
    const filePath = path.join(this.baseDir, 'authors', authorId, 'corpus_stats.json');
    const data = await this.readJson(filePath);
    if (data === null) return null;
    return CorpusStatisticsSchema.parse(data);
  }

  async loadCorpus(authorId: AuthorID): Promise<CorpusArticle[]> {
    const filePath = path.join(this.baseDir, 'authors', authorId, 'corpus.jsonl');
    return this.readJsonlCorpus(filePath);
  }

  async loadCleanedCorpus(authorId: AuthorID): Promise<CorpusArticle[]> {
    const filePath = path.join(this.baseDir, 'authors', authorId, 'cleaned_corpus.jsonl');
    return this.readJsonlCorpus(filePath);
  }

  async saveCleanedCorpus(authorId: AuthorID, articles: CorpusArticle[]): Promise<void> {
    const filePath = path.join(this.baseDir, 'authors', authorId, 'cleaned_corpus.jsonl');
    await this.writeJsonl(filePath, articles);
  }

  async listAuthors(): Promise<Author[]> {
    const authorsDir = path.join(this.baseDir, 'authors');
    if (!fs.existsSync(authorsDir)) return [];

    const authors: Author[] = [];
    const entries = await fsp.readdir(authorsDir, { withFileTypes: true });
    const dirs = entries.filter((e) => e.isDirectory()).sort((a, b) => a.name.localeCompare(b.name));

    for (const dir of dirs) {
      const profilePath = path.join(authorsDir, dir.name, 'profile.json');
      if (fs.existsSync(profilePath)) {
        const data = await this.readJson(profilePath);
        authors.push(AuthorSchema.parse(data));
      }
    }

    return authors;
  }

  async loadAuthor(slug: string): Promise<Author | null> {
    const filePath = path.join(this.authorDir(slug), 'profile.json');
    const data = await this.readJson(filePath);
    if (data === null) return null;
    return AuthorSchema.parse(data);
  }

  async saveAuthorProfile(author: Author): Promise<void> {
    const filePath = path.join(this.authorDir(author.slug), 'profile.json');
    await this.writeJson(filePath, author);
  }

  async loadSurfaceTells(authorId: AuthorID): Promise<string[]> {
    const filePath = path.join(this.authorDir(authorId), 'surface_tells.txt');
    if (!fs.existsSync(filePath)) return DEFAULT_SURFACE_TELLS;
    const content = await fsp.readFile(filePath, 'utf-8');
    const tells = content
      .split('\n')
      .map((l) => l.trim())
      .filter((l) => l && !l.startsWith('#'));
    return tells.length > 0 ? tells : DEFAULT_SURFACE_TELLS;
  }

  async saveCorpusHash(authorId: AuthorID, hash: string): Promise<void> {
    const filePath = path.join(this.baseDir, 'authors', authorId, 'corpus_hash.txt');
    await fsp.mkdir(path.dirname(filePath), { recursive: true });
    await fsp.writeFile(filePath, hash, 'utf-8');
  }

  async findAuthorByCorpusHash(hash: string): Promise<Author | null> {
    const authorsDir = path.join(this.baseDir, 'authors');
    if (!fs.existsSync(authorsDir)) return null;

    const entries = await fsp.readdir(authorsDir, { withFileTypes: true });
    const dirs = entries.filter((e) => e.isDirectory()).sort((a, b) => a.name.localeCompare(b.name));

    for (const dir of dirs) {
      const hashFile = path.join(authorsDir, dir.name, 'corpus_hash.txt');
      if (!fs.existsSync(hashFile)) continue;
      const stored = (await fsp.readFile(hashFile, 'utf-8')).trim();
      if (stored === hash) {
        const profilePath = path.join(authorsDir, dir.name, 'profile.json');
        if (fs.existsSync(profilePath)) {
          const data = await this.readJson(profilePath);
          return AuthorSchema.parse(data);
        }
      }
    }

    return null;
  }
}

/** Compute SHA-256 of a file. */
export async function filesha256(filePath: string): Promise<string> {
  const content = await fsp.readFile(filePath);
  return crypto.createHash('sha256').update(content).digest('hex');
}

// ── FileArticleRepository ────────────────────────────────────────────────────

export class FileArticleRepository implements ArticleRepository {
  constructor(
    private readonly baseDir: string,
    private readonly slug: string,
  ) {}

  private outputDir(): string {
    return path.join(this.baseDir, 'outputs', this.slug);
  }

  private indexPath(): string {
    return path.join(this.outputDir(), 'index.jsonl');
  }

  private articleDirname(article: Article): string {
    const ts = article.created_at
      .toISOString()
      .replace(/[-:T.Z]/g, '')
      .slice(0, 14);
    return `${ts}-${article.slug}`;
  }

  articleDir(_authorSlug: string, articleId: ArticleID): string {
    return path.join(this.baseDir, 'outputs', this.slug, articleId);
  }

  async saveArticle(article: Article): Promise<void> {
    const outDir = this.outputDir();
    await fsp.mkdir(outDir, { recursive: true });

    const dirname = this.articleDirname(article);
    const tmpDir = path.join(outDir, `${dirname}.tmp`);
    const finalDir = path.join(outDir, dirname);

    await fsp.mkdir(tmpDir, { recursive: true });

    await fsp.writeFile(path.join(tmpDir, 'raw_input.txt'), article.raw_input, 'utf-8');

    if (article.chosen_spec) {
      await fsp.writeFile(
        path.join(tmpDir, 'spec.json'),
        toJsonString(article.chosen_spec),
        'utf-8',
      );
    }

    if (article.candidates?.length) {
      await fsp.writeFile(
        path.join(tmpDir, 'candidates.json'),
        toJsonString(article.candidates),
        'utf-8',
      );
    }

    if (article.draft_markdown) {
      await fsp.writeFile(path.join(tmpDir, 'draft.md'), article.draft_markdown, 'utf-8');
    }

    if (article.mech_history) {
      await fsp.writeFile(
        path.join(tmpDir, 'mech_history.json'),
        toJsonString(article.mech_history),
        'utf-8',
      );
    }

    if (fs.existsSync(finalDir)) {
      await fsp.rm(finalDir, { recursive: true, force: true });
    }
    await fsp.rename(tmpDir, finalDir);
  }

  async loadArticle(articleId: ArticleID): Promise<Article | null> {
    const artDir = path.join(this.baseDir, 'outputs', this.slug, articleId);
    if (!fs.existsSync(artDir)) return null;

    let rawInput = '';
    const rawPath = path.join(artDir, 'raw_input.txt');
    if (fs.existsSync(rawPath)) rawInput = await fsp.readFile(rawPath, 'utf-8');

    let chosenSpec = null;
    const specPath = path.join(artDir, 'spec.json');
    if (fs.existsSync(specPath)) {
      chosenSpec = JSON.parse(await fsp.readFile(specPath, 'utf-8'));
    }

    let candidates: TopicCandidate[] = [];
    const candPath = path.join(artDir, 'candidates.json');
    if (fs.existsSync(candPath)) {
      candidates = JSON.parse(await fsp.readFile(candPath, 'utf-8')) as TopicCandidate[];
    }

    let draftMarkdown: string | null = null;
    const draftPath = path.join(artDir, 'draft.md');
    if (fs.existsSync(draftPath)) draftMarkdown = await fsp.readFile(draftPath, 'utf-8');

    let mechHistory = null;
    const mechPath = path.join(artDir, 'mech_history.json');
    if (fs.existsSync(mechPath)) {
      mechHistory = JSON.parse(await fsp.readFile(mechPath, 'utf-8'));
    }

    const artDirName = path.basename(artDir);
    const slug = artDirName.includes('-') ? artDirName.split('-').slice(1).join('-') : artDirName;

    return {
      id: articleId,
      slug,
      author_id: '',
      raw_input: rawInput,
      language: 'en',
      status: draftMarkdown ? ArticleStatus.OK : ArticleStatus.CANCELLED,
      candidates,
      chosen_spec: chosenSpec,
      core_samples_used: [],
      mech_history: mechHistory,
      draft_markdown: draftMarkdown,
      draft_word_count: draftMarkdown ? draftMarkdown.split(/\s+/).filter(Boolean).length : null,
      translations: [],
      created_at: dirMtime(artDir),
      finished_at: null,
    };
  }

  async listArticles(_authorId: AuthorID): Promise<Article[]> {
    const indexPath = this.indexPath();
    if (!fs.existsSync(indexPath)) return [];

    const content = await fsp.readFile(indexPath, 'utf-8');
    const articles: Article[] = [];

    for (const rawLine of content.split('\n')) {
      const line = rawLine.trim();
      if (!line) continue;
      try {
        articles.push(ArticleSchema.parse(JSON.parse(line)));
      } catch {
        continue;
      }
    }

    return articles;
  }

  async appendIndex(_authorId: AuthorID, article: Article): Promise<void> {
    const indexPath = this.indexPath();
    await fsp.mkdir(path.dirname(indexPath), { recursive: true });
    await fsp.appendFile(indexPath, toJsonString(article, 0) + '\n', 'utf-8');
  }

  async saveLlmCall(_authorId: AuthorID, articleId: ArticleID, call: LLMCall): Promise<void> {
    const artDir = path.join(this.baseDir, 'outputs', this.slug, articleId);
    await fsp.mkdir(artDir, { recursive: true });
    const llmPath = path.join(artDir, 'llm_calls.jsonl');
    await fsp.appendFile(llmPath, toJsonString(call, 0) + '\n', 'utf-8');
  }

  async saveCandidates(
    _authorId: AuthorID,
    articleId: ArticleID,
    candidates: TopicCandidate[],
  ): Promise<void> {
    const artDir = path.join(this.baseDir, 'outputs', this.slug, articleId);
    await fsp.mkdir(artDir, { recursive: true });
    await fsp.writeFile(
      path.join(artDir, 'candidates.json'),
      toJsonString(candidates),
      'utf-8',
    );
  }

  async repairOrphans(authorSlug: string): Promise<void> {
    const outDir = path.join(this.baseDir, 'outputs', authorSlug);
    if (!fs.existsSync(outDir)) return;

    const indexPath = path.join(outDir, 'index.jsonl');
    const indexedIds = new Set<string>();

    if (fs.existsSync(indexPath)) {
      const content = await fsp.readFile(indexPath, 'utf-8');
      for (const rawLine of content.split('\n')) {
        const line = rawLine.trim();
        if (line) {
          try {
            const data = JSON.parse(line) as Record<string, unknown>;
            if (typeof data['id'] === 'string') indexedIds.add(data['id']);
          } catch {
            continue;
          }
        }
      }
    }

    const entries = await fsp.readdir(outDir, { withFileTypes: true });
    for (const entry of entries) {
      if (entry.isDirectory() && !indexedIds.has(entry.name)) {
        const orphan: Article = {
          id: entry.name,
          slug: 'orphan',
          author_id: '',
          raw_input: '',
          language: 'en',
          status: ArticleStatus.CANCELLED,
          candidates: [],
          core_samples_used: [],
          mech_history: null,
          draft_markdown: null,
          translations: [],
          created_at: now(),
          finished_at: now(),
        };
        await this.appendIndex('', orphan);
      }
    }
  }
}

function dirMtime(dirPath: string): Date {
  try {
    return fs.statSync(dirPath).mtime;
  } catch {
    return now();
  }
}
