"""Business exceptions."""


class InputTooThin(Exception):
    """B0: raw_input has fewer than 500 non-whitespace characters."""

    def __init__(self, effective_chars: int) -> None:
        self.effective_chars = effective_chars
        super().__init__(f"Input too thin: {effective_chars} chars (need ≥500)")


class SpecAmbiguous(Exception):
    """B1.5: ingest produced zero writeable candidates."""

    def __init__(self, reason: str = "no_writeable_candidates") -> None:
        self.reason = reason
        super().__init__(f"Spec ambiguous: {reason}")


class MechanicalFailed(Exception):
    """B4: 2 rounds of rewrite still fail mechanical checks."""

    def __init__(self, failures: list, draft_for_inspection: str) -> None:
        self.failures = failures
        self.draft_for_inspection = draft_for_inspection
        super().__init__(f"Mechanical failed: {len(failures)} checks still fail")


class LLMUnavailable(Exception):
    """LLM API rate limit / 503 after retries."""

    def __init__(self, message: str = "LLM API unavailable after retries") -> None:
        super().__init__(message)


class LLMOutputError(Exception):
    """LLM output did not match expected schema."""

    def __init__(self, raw_output: str) -> None:
        self.raw_output = raw_output
        super().__init__(f"LLM output did not match schema: {raw_output[:200]}")


class InvalidCorpusFormat(Exception):
    """corpus.jsonl is not valid."""

    def __init__(self, message: str, line: int = 0) -> None:
        self.line = line
        super().__init__(f"Invalid corpus format at line {line}: {message}")


class StorageError(Exception):
    """Filesystem / permission error."""

    pass
