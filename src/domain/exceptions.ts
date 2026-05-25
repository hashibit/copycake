/** Business exceptions. Mirrors src/copycake/domain/exceptions.py. */

export class InputTooThin extends Error {
  readonly effectiveChars: number;
  constructor(effectiveChars: number) {
    super(`Input too thin: ${effectiveChars} chars (need ≥500)`);
    this.name = 'InputTooThin';
    this.effectiveChars = effectiveChars;
  }
}

export class SpecAmbiguous extends Error {
  readonly reason: string;
  constructor(reason = 'no_writeable_candidates') {
    super(`Spec ambiguous: ${reason}`);
    this.name = 'SpecAmbiguous';
    this.reason = reason;
  }
}

export class MechanicalFailed extends Error {
  readonly failures: unknown[];
  readonly draftForInspection: string;
  constructor(failures: unknown[], draftForInspection: string) {
    super(`Mechanical failed: ${failures.length} checks still fail`);
    this.name = 'MechanicalFailed';
    this.failures = failures;
    this.draftForInspection = draftForInspection;
  }
}

export class LLMUnavailable extends Error {
  constructor(message = 'LLM API unavailable after retries') {
    super(message);
    this.name = 'LLMUnavailable';
  }
}

export class LLMOutputError extends Error {
  readonly rawOutput: string;
  constructor(rawOutput: string) {
    super(`LLM output did not match schema: ${rawOutput.slice(0, 200)}`);
    this.name = 'LLMOutputError';
    this.rawOutput = rawOutput;
  }
}

export class InvalidCorpusFormat extends Error {
  readonly line: number;
  constructor(message: string, line = 0) {
    super(`Invalid corpus format at line ${line}: ${message}`);
    this.name = 'InvalidCorpusFormat';
    this.line = line;
  }
}

export class StorageError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'StorageError';
  }
}
