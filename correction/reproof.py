import sqlite3

from correction.requests import ErratumRequest, register_request, validate_correction_reason
from intake.participants import required_participants
from intake.rounds import ReviewRound, open_round
from issue.archive import read_proof


def open_reproof(database: sqlite3.Connection, old_proof_id: int, reason: object) -> ReviewRound:
    reason = validate_correction_reason(reason)
    old = read_proof(database, old_proof_id)
    snapshot = old.snapshot
    names = required_participants(database, snapshot.round_id)
    round_ = open_round(database, snapshot.edition_id, snapshot.revision_id, names)
    register_request(
        database, ErratumRequest(round_.round_id, round_.edition_id, old.proof_id, snapshot.revision_id, reason)
    )
    return round_
