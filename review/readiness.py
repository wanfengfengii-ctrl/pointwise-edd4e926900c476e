from dataclasses import dataclass
import sqlite3

from intake.participants import required_participants
from review.decisions import ReviewDecision, list_revision_decisions


@dataclass(frozen=True)
class ReviewReadiness:
    decisions: list[ReviewDecision]
    missing: list[str]


def assess_readiness(database: sqlite3.Connection, round_id: int, revision_id: int) -> ReviewReadiness:
    participants = required_participants(database, round_id)
    decisions = list_revision_decisions(database, round_id, revision_id)
    filed = {decision.reviewer for decision in decisions}
    return ReviewReadiness(decisions, [name for name in participants if name not in filed])
