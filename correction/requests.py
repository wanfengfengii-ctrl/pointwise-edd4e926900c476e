from dataclasses import dataclass
import sqlite3

from intake.storage import ServiceError


ERRATUM_REQUESTS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS erratum_requests (
    round_id INTEGER PRIMARY KEY,
    edition_id INTEGER NOT NULL,
    old_proof_id INTEGER NOT NULL REFERENCES proofs(proof_id),
    old_revision_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    FOREIGN KEY (edition_id, round_id) REFERENCES review_rounds(edition_id, round_id),
    FOREIGN KEY (edition_id, old_revision_id) REFERENCES revisions(edition_id, revision_id)
);
'''


@dataclass(frozen=True)
class ErratumRequest:
    round_id: int
    edition_id: int
    old_proof_id: int
    old_revision_id: int
    reason: str


def validate_correction_reason(reason: object) -> str:
    if not isinstance(reason, str) or not reason.strip():
        raise ServiceError('invalid_reason', 'A correction requires a nonblank reason')
    return reason.strip()


def register_request(database: sqlite3.Connection, request: ErratumRequest) -> None:
    database.execute(
        '''INSERT INTO erratum_requests (round_id, edition_id, old_proof_id, old_revision_id, reason)
           VALUES (?, ?, ?, ?, ?)''',
        (request.round_id, request.edition_id, request.old_proof_id, request.old_revision_id, request.reason),
    )


def get_round_request(database: sqlite3.Connection, round_id: int) -> ErratumRequest | None:
    row = database.execute(
        '''SELECT round_id, edition_id, old_proof_id, old_revision_id, reason
           FROM erratum_requests WHERE round_id = ?''',
        (round_id,),
    ).fetchone()
    return None if row is None else ErratumRequest(**dict(row))
