/**
 * Topic proposer — B1: raw_input → TopicCandidate[].
 * Mirrors src/copycake/services/topic_proposer.py.
 */

import fs from "fs";
import path from "path";
import { z } from "zod";
import { LLMCallStage, type TopicCandidate } from "../domain/models.js";
import { PROMPTS_DIR, type AnthropicClient } from "../infra/llm.js";
import type { ProgressSink } from "./index.js";

function proposeTopicsPrompt(userInput: string): string {
  const template = fs.readFileSync(
    path.join(PROMPTS_DIR, "propose_topics.md"),
    "utf-8",
  );
  return template.replace("{user_input}", userInput);
}

const ResponseSchema = z.object({
  candidates: z.array(
    z.object({
      topic: z.string(),
      angle: z.string(),
      target_audience: z.string(),
      facts: z.array(
        z.object({ claim: z.string(), verbatim_quote: z.string() }),
      ),
      gaps: z.array(z.string()),
      rationale: z.string(),
    }),
  ),
});

export async function proposeTopics(
  rawInput: string,
  llm: AnthropicClient,
  options: { model?: string; progress?: ProgressSink } = {},
): Promise<TopicCandidate[]> {
  const { model = "claude-sonnet-4-6", progress } = options;
  const prompt = proposeTopicsPrompt(rawInput);

  if (progress) await progress.onStageStart(LLMCallStage.PROPOSE_TOPICS);

  const [response, meta] = await llm.extract(prompt, {
    model,
    schema: ResponseSchema,
  });

  if (progress)
    await progress.onStageFinish(LLMCallStage.PROPOSE_TOPICS, {
      cost: meta.cost,
    });

  return response.candidates.slice(0, 5).map((c) => ({
    topic: c.topic,
    angle: c.angle,
    target_audience: c.target_audience,
    facts: c.facts.map((f) => ({
      claim: f.claim,
      verbatim_quote: f.verbatim_quote,
    })),
    gaps: c.gaps,
    rationale: c.rationale,
  }));
}
