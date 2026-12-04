from dataclasses import dataclass
import sqlite3

from editing.readback import read_revision
from editing.revisions import Revision
from intake.rounds import ReviewRound, get_round
from review.readiness import ReviewReadiness, assess_readiness


@dataclass(frozen=True)
class SigningEligibility:
    round: ReviewRound
    revision: Revision
    readiness: ReviewReadiness


def check_signing_eligibility(
    database: sqlite3.Connection, round_id: int, revision_id: int
) -> SigningEligibility:
    round_ = get_round(database, round_id)
    revision = read_revision(database, round_.edition_id, revision_id)
    readiness = assess_readiness(database, round_id, revision.revision_id)
    return SigningEligibility(round_, revision, readiness)
