from dataclasses import dataclass
import sqlite3

from intake.storage import ServiceError


REPLACEMENTS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS proof_replacements (
    new_proof_id INTEGER PRIMARY KEY REFERENCES proofs(proof_id),
    old_proof_id INTEGER NOT NULL REFERENCES proofs(proof_id),
    round_id INTEGER NOT NULL REFERENCES erratum_requests(round_id),
    CHECK (new_proof_id != old_proof_id)
);
'''


@dataclass(frozen=True)
class ProofReplacement:
    old_proof_id: int
    new_proof_id: int
    round_id: int


def append_replacement(database: sqlite3.Connection, replacement: ProofReplacement) -> None:
    database.execute(
        'INSERT INTO proof_replacements (old_proof_id, new_proof_id, round_id) VALUES (?, ?, ?)',
        (replacement.old_proof_id, replacement.new_proof_id, replacement.round_id),
    )


def read_replacement(database: sqlite3.Connection, new_proof_id: int) -> ProofReplacement:
    row = database.execute(
        'SELECT old_proof_id, new_proof_id, round_id FROM proof_replacements WHERE new_proof_id = ?',
        (new_proof_id,),
    ).fetchone()
    if row is None:
        raise ServiceError('replacement_not_found', 'There is no replacement for this signature', 404)
    return ProofReplacement(**dict(row))
