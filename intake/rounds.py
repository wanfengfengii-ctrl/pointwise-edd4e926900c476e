from dataclasses import dataclass
import sqlite3

from editing.readback import read_revision
from intake.documents import get_edition
from intake.participants import register_participants, validate_participants
from intake.storage import ServiceError


ROUNDS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS review_rounds (
    round_id INTEGER PRIMARY KEY,
    edition_id INTEGER NOT NULL REFERENCES editions(edition_id),
    start_revision_id INTEGER NOT NULL,
    UNIQUE (edition_id, round_id),
    FOREIGN KEY (edition_id, start_revision_id) REFERENCES revisions(edition_id, revision_id)
);
CREATE TABLE IF NOT EXISTS edition_round_heads (
    edition_id INTEGER PRIMARY KEY REFERENCES editions(edition_id),
    round_id INTEGER NOT NULL,
    FOREIGN KEY (edition_id, round_id) REFERENCES review_rounds(edition_id, round_id)
);
'''


@dataclass(frozen=True)
class ReviewRound:
    round_id: int
    edition_id: int
    start_revision_id: int


def open_round(
    database: sqlite3.Connection, edition_id: int, revision_id: int, participants: object
) -> ReviewRound:
    revision = read_revision(database, edition_id, revision_id)
    names = validate_participants(participants)
    cursor = database.execute(
        'INSERT INTO review_rounds (edition_id, start_revision_id) VALUES (?, ?)',
        (edition_id, revision.revision_id),
    )
    round_id = cursor.lastrowid
    register_participants(database, round_id, names)
    database.execute(
        '''INSERT INTO edition_round_heads (edition_id, round_id) VALUES (?, ?)
           ON CONFLICT (edition_id) DO UPDATE SET round_id = excluded.round_id''',
        (edition_id, round_id),
    )
    return ReviewRound(round_id, edition_id, revision.revision_id)


def get_round(database: sqlite3.Connection, round_id: int) -> ReviewRound:
    row = database.execute(
        'SELECT round_id, edition_id, start_revision_id FROM review_rounds WHERE round_id = ?',
        (round_id,),
    ).fetchone()
    if row is None:
        raise ServiceError('round_not_found', 'Unknown review round', 404)
    return ReviewRound(**dict(row))


def current_round(database: sqlite3.Connection, edition_id: int) -> ReviewRound:
    get_edition(database, edition_id)
    row = database.execute(
        'SELECT round_id FROM edition_round_heads WHERE edition_id = ?', (edition_id,)
    ).fetchone()
    if row is None:
        raise ServiceError('round_not_open', 'No review round has been opened for this edition', 404)
    return get_round(database, row['round_id'])
