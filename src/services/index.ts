/** Service layer protocols. Mirrors src/copycake/services/__init__.py. */

import type { LLMCallMetadata, LLMCallStage } from '../domain/models.js';

/** Unidirectional: service → CLI. Fire-and-forget progress notifications. */
export interface ProgressSink {
  onStageStart(stage: LLMCallStage): Promise<void>;
  onStageFinish(stage: LLMCallStage, options: { cost: number }): Promise<void>;
  onLlmCall(metadata: LLMCallMetadata): Promise<void>;
  onCleaningArticle(current: number, total: number, title: string | null): Promise<void>;
}
