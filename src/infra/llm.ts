/**
 * Anthropic SDK client — text generation and structured JSON extraction.
 * Mirrors src/copycake/infra/llm.py.
 */

import path from "path";
import Anthropic from "@anthropic-ai/sdk";
import { z } from "zod";
import { LLMUnavailable, LLMOutputError } from "../domain/exceptions.js";
import type { LLMCallMetadata } from "../domain/models.js";
import { now } from "./clock.js";

export const PROMPTS_DIR = path.resolve(process.cwd(), "src", "prompts");

// Approximate per-model rates (input / output per 1M tokens, in USD)
const RATES: Record<string, [number, number]> = {
  "claude-opus-4-6": [15.0, 75.0],
  "claude-sonnet-4-6": [3.0, 15.0],
  "claude-haiku-4-5-20251001": [0.8, 4.0],
};

function estimateCost(
  model: string,
  inputTokens: number,
  outputTokens: number,
): number {
  const baseModel = model.includes("/") ? model.split("/").pop()! : model;
  const rates = RATES[baseModel];
  if (!rates) return 0;
  const [inputRate, outputRate] = rates;
  return (
    (inputTokens / 1_000_000) * inputRate +
    (outputTokens / 1_000_000) * outputRate
  );
}

export class AnthropicClient {
  private readonly client: Anthropic;
  private readonly maxRetries: number;

  constructor(options: { maxRetries?: number } = {}) {
    this.maxRetries = options.maxRetries ?? 3;

    const apiKey = process.env["ANTHROPIC_API_KEY"] ?? "";
    const authToken = process.env["ANTHROPIC_AUTH_TOKEN"] ?? "";
    const baseURL =
      process.env["ANTHROPIC_BASE_URL"] ?? process.env["ANTHROPIC_API_BASE"];

    const defaultHeaders: Record<string, string> = {};
    if (authToken) {
      defaultHeaders["Authorization"] = `Bearer ${authToken}`;
    }

    this.client = new Anthropic({
      apiKey: apiKey || "sk-placeholder",
      baseURL: baseURL ?? undefined,
      defaultHeaders: Object.keys(defaultHeaders).length
        ? defaultHeaders
        : undefined,
    });
  }

  private async rawCall(
    messages: Array<{ role: "user" | "assistant"; content: string }>,
    options: { model: string; temperature?: number; maxTokens?: number },
  ): Promise<{ content: string; inputTokens: number; outputTokens: number }> {
    let lastError: Error | null = null;

    for (let attempt = 0; attempt < this.maxRetries; attempt++) {
      try {
        const response = await this.client.messages.create({
          model: options.model,
          messages,
          temperature: options.temperature ?? 0.0,
          max_tokens: options.maxTokens ?? 4000,
        });

        const content = response.content
          .filter((b): b is Anthropic.TextBlock => b.type === "text")
          .map((b) => b.text)
          .join(" ");

        const inputTokens = response.usage.input_tokens;
        const outputTokens = response.usage.output_tokens;

        return { content, inputTokens, outputTokens };
      } catch (e) {
        lastError = e instanceof Error ? e : new Error(String(e));
        if (attempt < this.maxRetries - 1) {
          await new Promise((r) => setTimeout(r, 2 ** attempt * 1000));
        }
      }
    }

    throw new LLMUnavailable(
      `LLM call failed after ${this.maxRetries} retries: ${lastError?.message}`,
    );
  }

  async generate(
    prompt: string,
    options: { model: string; temperature?: number; maxTokens?: number },
  ): Promise<[string, LLMCallMetadata]> {
    const started = now();
    const { content, inputTokens, outputTokens } = await this.rawCall(
      [{ role: "user", content: prompt }],
      options,
    );
    const finished = now();
    const latencyMs = finished.getTime() - started.getTime();

    const metadata: LLMCallMetadata = {
      model: options.model,
      input_tokens: inputTokens,
      output_tokens: outputTokens,
      latency_ms: latencyMs,
      cost: estimateCost(options.model, inputTokens, outputTokens),
      started_at: started,
      finished_at: finished,
    };

    return [content, metadata];
  }

  async extract<T>(
    prompt: string,
    options: { model: string; schema: z.ZodType<T>; temperature?: number },
  ): Promise<[T, LLMCallMetadata]> {
    const [content, metadata] = await this.generate(prompt, {
      model: options.model,
      temperature: options.temperature ?? 0.0,
    });

    try {
      const result = parseJson(content, options.schema);
      return [result, metadata];
    } catch {
      const strictPrompt = `Return ONLY valid JSON matching this schema. No markdown, no explanation.\n\n${prompt}`;
      const [retryContent, retryMeta] = await this.generate(strictPrompt, {
        model: options.model,
        temperature: options.temperature ?? 0.0,
      });
      try {
        const result = parseJson(retryContent, options.schema);
        return [result, retryMeta];
      } catch {
        throw new LLMOutputError(retryContent.slice(0, 500));
      }
    }
  }
}

function parseJson<T>(content: string, schema: z.ZodType<T>): T {
  const cleaned = content.trim();

  // Strip markdown code fences
  if (cleaned.includes("```")) {
    const parts = cleaned.split("```");
    for (const part of parts) {
      let p = part.trim();
      if (p.startsWith("json")) p = p.slice(4).trim();
      if (p && (p[0] === "{" || p[0] === "[")) {
        try {
          return schema.parse(JSON.parse(p));
        } catch {
          // continue
        }
      }
    }
  }

  // Try direct parse
  try {
    return schema.parse(JSON.parse(cleaned));
  } catch {
    // continue
  }

  // Find JSON object/array boundary
  const start = (() => {
    const i = cleaned.indexOf("{");
    const j = cleaned.indexOf("[");
    if (i < 0) return j;
    if (j < 0) return i;
    return Math.min(i, j);
  })();

  if (start < 0) throw new Error("No valid JSON found");

  for (let i = start; i < cleaned.length; i++) {
    if (cleaned[i] === "{" || cleaned[i] === "[") {
      try {
        const obj = JSON.parse(cleaned.slice(i));
        return schema.parse(obj);
      } catch {
        // continue
      }
    }
  }

  throw new Error("No valid JSON found");
}
