/**
 * InitAuthorCommand — orchestrates author initialization.
 * Mirrors src/copycake/app/commands/init_author.py.
 */

import type { Author } from '../../domain/models.js';
import type { AnthropicClient } from '../../infra/llm.js';
import type { AuthorRepository } from '../../infra/storage.js';
import type { ProgressSink } from '../../services/index.js';
import { initAuthor } from '../../services/initAuthor.js';

export class InitAuthorCommand {
  constructor(
    private readonly llm: AnthropicClient,
    private readonly repo: AuthorRepository,
    private readonly modelWrite = 'claude-sonnet-4-6',
    private readonly modelLearn = 'claude-opus-4-6',
  ) {}

  async execute(
    name: string,
    corpusPath: string,
    progress: ProgressSink | null = null,
  ): Promise<Author> {
    return initAuthor({
      name,
      corpusPath,
      progress,
      llm: this.llm,
      repo: this.repo,
      modelWrite: this.modelWrite,
      modelLearn: this.modelLearn,
    });
  }
}
