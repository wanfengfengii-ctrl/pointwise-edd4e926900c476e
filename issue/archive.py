import sqlite3

from issue.proofs import SignedProof, load_proof_record
from issue.snapshots import decode_snapshot


def read_proof(database: sqlite3.Connection, proof_id: int) -> SignedProof:
    row = load_proof_record(database, proof_id)
    return SignedProof(row['proof_id'], decode_snapshot(row['snapshot']))
