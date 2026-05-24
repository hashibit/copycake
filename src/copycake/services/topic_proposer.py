"""Topic proposer — B1: raw_input → list[TopicCandidate]."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel

from copycake.domain.models import Fact, TopicCandidate

if TYPE_CHECKING:
    from copycake.infra.llm import AnthropicClient


class CandidateResponse(BaseModel):
    candidates: list[dict]


def _propose_topics_prompt(user_input: str) -> str:
    path = Path(__file__).parent.parent / "prompts" / "propose_topics.md"
    return path.read_text(encoding="utf-8").format(user_input=user_input)


async def propose_topics(
    raw_input: str,
    llm: AnthropicClient,
    model: str = "claude-sonnet-4-6",
    progress=None,
) -> list[TopicCandidate]:
    """Extract writeable article candidates from raw input.

    Returns list[TopicCandidate] (max 5).
    """
    from copycake.domain.models import LLMCallStage

    prompt = _propose_topics_prompt(raw_input)

    class CandidateItem(BaseModel):
        topic: str
        angle: str
        target_audience: str
        facts: list[dict]
        gaps: list[str]
        rationale: str

    class Response(BaseModel):
        candidates: list[CandidateItem]

    if progress:
        await progress.on_stage_start(LLMCallStage.PROPOSE_TOPICS)

    response, meta = await llm.extract(
        prompt,
        model=model,
        schema=Response,
        temperature=0.0,
    )

    if progress:
        await progress.on_stage_finish(LLMCallStage.PROPOSE_TOPICS, cost=meta.cost)

    return [
        TopicCandidate(
            topic=c.topic,
            angle=c.angle,
            target_audience=c.target_audience,
            facts=[
                Fact(claim=f.get("claim", ""), verbatim_quote=f.get("verbatim_quote", ""))
                for f in c.facts
            ],
            gaps=c.gaps,
            rationale=c.rationale,
        )
        for c in response.candidates
    ][:5]
