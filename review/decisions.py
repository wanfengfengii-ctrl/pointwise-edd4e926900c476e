from dataclasses import dataclass
import sqlite3

from editing.readback import read_revision
from intake.participants import require_participant
from intake.rounds import get_round
from intake.storage import require_text


DECISIONS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS review_decisions (
    edition_id INTEGER NOT NULL,
    round_id INTEGER NOT NULL,
    revision_id INTEGER NOT NULL,
    reviewer TEXT NOT NULL,
    decision TEXT NOT NULL,
    PRIMARY KEY (round_id, revision_id, reviewer),
    FOREIGN KEY (edition_id, round_id) REFERENCES review_rounds(edition_id, round_id),
    FOREIGN KEY (edition_id, revision_id) REFERENCES revisions(edition_id, revision_id),
    FOREIGN KEY (round_id, reviewer) REFERENCES round_participants(round_id, name)
);
'''


@dataclass(frozen=True)
class ReviewDecision:
    round_id: int
    revision_id: int
    reviewer: str
    decision: str


def record_decision(
    database: sqlite3.Connection, round_id: int, revision_id: int, reviewer: object, decision: object
) -> ReviewDecision:
    round_ = get_round(database, round_id)
    revision = read_revision(database, round_.edition_id, revision_id)
    reviewer = require_participant(database, round_id, reviewer)
    decision = require_text(decision, 'decision')
    database.execute(
        '''INSERT INTO review_decisions (edition_id, round_id, revision_id, reviewer, decision)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT (round_id, revision_id, reviewer) DO UPDATE SET decision = excluded.decision''',
        (round_.edition_id, round_id, revision.revision_id, reviewer, decision),
    )
    return ReviewDecision(round_id, revision.revision_id, reviewer, decision)


def list_revision_decisions(
    database: sqlite3.Connection, round_id: int, revision_id: int
) -> list[ReviewDecision]:
    rows = database.execute(
        '''SELECT d.round_id, d.revision_id, d.reviewer, d.decision
           FROM review_decisions AS d JOIN round_participants AS p
             ON p.round_id = d.round_id AND p.name = d.reviewer
           WHERE d.round_id = ? AND d.revision_id = ? ORDER BY p.ordinal''',
        (round_id, revision_id),
    )
    return [ReviewDecision(**dict(row)) for row in rows]
