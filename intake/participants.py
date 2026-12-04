import sqlite3

from intake.storage import ServiceError, require_text


PARTICIPANTS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS round_participants (
    round_id INTEGER NOT NULL REFERENCES review_rounds(round_id),
    name TEXT NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    PRIMARY KEY (round_id, name),
    UNIQUE (round_id, ordinal)
);
'''


def validate_participants(participants: object) -> list[str]:
    if not isinstance(participants, list) or not participants:
        raise ServiceError('invalid_participants', 'Supply at least one required participant')
    names = [require_text(name, 'participant').strip() for name in participants]
    if len(set(names)) != len(names):
        raise ServiceError('duplicate_participant', 'A participant appears more than once')
    return names


def register_participants(
    database: sqlite3.Connection, round_id: int, participants: list[str]
) -> None:
    database.executemany(
        'INSERT INTO round_participants (round_id, name, ordinal) VALUES (?, ?, ?)',
        [(round_id, name, ordinal) for ordinal, name in enumerate(participants)],
    )


def required_participants(database: sqlite3.Connection, round_id: int) -> list[str]:
    rows = database.execute(
        'SELECT name FROM round_participants WHERE round_id = ? ORDER BY ordinal', (round_id,)
    )
    return [row['name'] for row in rows]


def require_participant(database: sqlite3.Connection, round_id: int, name: object) -> str:
    name = require_text(name, 'participant').strip()
    row = database.execute(
        'SELECT name FROM round_participants WHERE round_id = ? AND name = ?',
        (round_id, name),
    ).fetchone()
    if row is None:
        raise ServiceError('not_a_participant', 'This person is not a member of the round', 403)
    return name
