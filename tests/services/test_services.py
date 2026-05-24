"""Tests for services with fake LLM and in-memory repos."""

from __future__ import annotations

import pytest

from copycake.domain.checks import check_input_gate
from copycake.domain.models import Fact, TopicCandidate
from copycake.services.topic_proposer import propose_topics


@pytest.mark.asyncio
async def test_propose_topics_returns_candidates(fake_llm):
    from copycake.domain.models import TopicCandidate

    # Configure fake to return valid candidates
    from pydantic import BaseModel

    class CandidateItem(BaseModel):
        topic: str
        angle: str
        target_audience: str
        facts: list[dict]
        gaps: list[str]
        rationale: str

    class Response(BaseModel):
        candidates: list[CandidateItem]

    fake_llm._json_response = Response(
        candidates=[
            CandidateItem(
                topic="AI writing tools",
                angle="AI writing tools will replace editors",
                target_audience="developers",
                facts=[{"claim": "AI is improving", "verbatim_quote": "test"}],
                gaps=["needs counter-example"],
                rationale="Distinct angle on AI writing",
            )
        ]
    )

    candidates = await propose_topics(
        raw_input="AI writing tools are getting better at mimicking human style.",
        llm=fake_llm,
        model="claude-sonnet-4-6",
    )
    assert len(candidates) == 1
    assert candidates[0].topic == "AI writing tools"


@pytest.mark.asyncio
async def test_input_gate_thin_input():
    result = check_input_gate("too short")
    assert result is not None  # Should return effective_chars


@pytest.mark.asyncio
async def test_input_gate_sufficient_input():
    result = check_input_gate("x" * 600)
    assert result is None
