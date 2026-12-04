from dataclasses import dataclass
import sqlite3

from issue.archive import read_proof
from issue.proofs import SignedProof


HANDOVER_SCHEMA = '''
CREATE TABLE IF NOT EXISTS proof_claims (
    proof_id INTEGER PRIMARY KEY REFERENCES proofs(proof_id),
    first_claimed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
'''


@dataclass(frozen=True)
class ClaimReceipt:
    proof_id: int
    first_claimed_at: str


def claim_proof(database: sqlite3.Connection, proof_id: int) -> tuple[SignedProof, ClaimReceipt]:
    proof = read_proof(database, proof_id)
    database.execute(
        'INSERT INTO proof_claims (proof_id) VALUES (?) ON CONFLICT (proof_id) DO NOTHING',
        (proof_id,),
    )
    row = database.execute(
        'SELECT first_claimed_at FROM proof_claims WHERE proof_id = ?', (proof_id,)
    ).fetchone()
    return proof, ClaimReceipt(proof_id, row['first_claimed_at'])
