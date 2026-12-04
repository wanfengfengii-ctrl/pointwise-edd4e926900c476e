from dataclasses import dataclass
import sqlite3

from intake.storage import ServiceError
from issue.eligibility import check_signing_eligibility
from issue.snapshots import ProofSnapshot, build_snapshot, encode_snapshot


PROOFS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS proofs (
    proof_id INTEGER PRIMARY KEY,
    edition_id INTEGER NOT NULL,
    round_id INTEGER NOT NULL,
    revision_id INTEGER NOT NULL,
    snapshot TEXT NOT NULL,
    FOREIGN KEY (edition_id, round_id) REFERENCES review_rounds(edition_id, round_id),
    FOREIGN KEY (edition_id, revision_id) REFERENCES revisions(edition_id, revision_id)
);
'''


@dataclass(frozen=True)
class SignedProof:
    proof_id: int
    snapshot: ProofSnapshot


@dataclass(frozen=True)
class PendingProof:
    missing: list[str]


def issue_proof(
    database: sqlite3.Connection,
    round_id: int,
    revision_id: int,
    *,
    replaces_proof_id: int | None = None,
    correction_reason: str | None = None,
) -> SignedProof | PendingProof:
    eligibility = check_signing_eligibility(database, round_id, revision_id)
    if eligibility.readiness.missing:
        return PendingProof(eligibility.readiness.missing)
    snapshot = build_snapshot(database, eligibility, replaces_proof_id, correction_reason)
    cursor = database.execute(
        'INSERT INTO proofs (edition_id, round_id, revision_id, snapshot) VALUES (?, ?, ?, ?)',
        (snapshot.edition_id, snapshot.round_id, snapshot.revision_id, encode_snapshot(snapshot)),
    )
    return SignedProof(cursor.lastrowid, snapshot)


def load_proof_record(database: sqlite3.Connection, proof_id: int) -> sqlite3.Row:
    row = database.execute(
        'SELECT proof_id, snapshot FROM proofs WHERE proof_id = ?', (proof_id,)
    ).fetchone()
    if row is None:
        raise ServiceError('proof_not_found', 'Unknown proof signature', 404)
    return row
