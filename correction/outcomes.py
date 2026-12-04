import sqlite3

from correction.history import ProofReplacement, append_replacement
from correction.requests import ErratumRequest
from issue.proofs import SignedProof


def record_signed_correction(
    database: sqlite3.Connection, request: ErratumRequest, proof: SignedProof
) -> ProofReplacement:
    snapshot = proof.snapshot
    if (
        snapshot.round_id != request.round_id
        or snapshot.edition_id != request.edition_id
        or snapshot.round_start_revision_id != request.old_revision_id
        or snapshot.replaces_proof_id != request.old_proof_id
        or snapshot.correction_reason != request.reason
    ):
        raise RuntimeError('The signed correction does not match its reproof request')
    replacement = ProofReplacement(request.old_proof_id, proof.proof_id, request.round_id)
    append_replacement(database, replacement)
    return replacement
