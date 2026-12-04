"""Shared result shape and end-to-end entry point."""

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path


class Outcome(StrEnum):
    ANSWER = "answer"
    CLARIFY = "clarify"
    REFUSE_RECOMMENDATION = "refuse_recommendation"
    HANDOVER = "handover"


@dataclass
class Turn:
    transcript: str
    outcome: Outcome
    text: str
    sources: list[str] = field(default_factory=list)


def run_audio(path: Path) -> Turn:
    raise NotImplementedError("pipeline not built yet")
