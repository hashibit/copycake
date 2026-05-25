/**
 * DI container — manual wiring, no framework.
 * Mirrors src/copycake/app/wiring.py.
 */

import path from 'path';
import fs from 'fs';
import * as dotenv from 'dotenv';
import { AnthropicClient } from '../infra/llm.js';
import { FileAuthorRepository, FileArticleRepository } from '../infra/storage.js';
import { configureLogging } from '../infra/log.js';

dotenv.config();

export interface AppContext {
  llm: AnthropicClient;
  authorRepo: FileAuthorRepository;
  articleRepo: FileArticleRepository;
  baseDir: string;
  modelLearn: string;
  modelWrite: string;
}

export function wire(baseDir?: string): AppContext {
  const base = baseDir ?? 'copycake-data';
  fs.mkdirSync(base, { recursive: true });

  configureLogging({ logFile: path.join(base, 'copycake.log'), devMode: false });

  const modelLearn =
    process.env['ANTHROPIC_LEARN_MODEL'] ??
    process.env['ANTHROPIC_MODEL'] ??
    'claude-opus-4-6';

  const modelWrite =
    process.env['ANTHROPIC_WRITE_MODEL'] ??
    process.env['ANTHROPIC_MODEL'] ??
    'claude-sonnet-4-6';

  const llm = new AnthropicClient();
  const authorRepo = new FileAuthorRepository(base);
  const articleRepo = new FileArticleRepository(base, '__pending__');

  return { llm, authorRepo, articleRepo, baseDir: base, modelLearn, modelWrite };
}

export function wireForArticle(ctx: AppContext, slug: string): AppContext {
  return {
    ...ctx,
    articleRepo: new FileArticleRepository(ctx.baseDir, slug),
  };
}
