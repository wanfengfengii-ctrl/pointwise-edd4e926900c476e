from dataclasses import asdict, dataclass
import json
import sqlite3

from intake.imports import read_import
from issue.eligibility import SigningEligibility
from review.decisions import ReviewDecision
from review.projection import ProjectedAnnotation, build_review_view


@dataclass(frozen=True)
class ProofSnapshot:
    edition_id: int
    round_id: int
    revision_id: int
    round_start_revision_id: int
    text: str
    annotations: list[ProjectedAnnotation]
    decisions: list[ReviewDecision]
    import_batch: str
    replaces_proof_id: int | None
    correction_reason: str | None


def build_snapshot(
    database: sqlite3.Connection,
    eligibility: SigningEligibility,
    replaces_proof_id: int | None,
    correction_reason: str | None,
) -> ProofSnapshot:
    round_ = eligibility.round
    view = build_review_view(database, round_.round_id, eligibility.revision.revision_id)
    imported = read_import(database, view.edition_id)
    return ProofSnapshot(
        edition_id=view.edition_id,
        round_id=view.round_id,
        revision_id=view.revision_id,
        round_start_revision_id=round_.start_revision_id,
        text=view.text,
        annotations=view.annotations,
        decisions=eligibility.readiness.decisions,
        import_batch=imported.batch,
        replaces_proof_id=replaces_proof_id,
        correction_reason=correction_reason,
    )


def encode_snapshot(snapshot: ProofSnapshot) -> str:
    return json.dumps(asdict(snapshot), ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def decode_snapshot(payload: str) -> ProofSnapshot:
    fields = json.loads(payload)
    fields['annotations'] = [ProjectedAnnotation(**item) for item in fields['annotations']]
    fields['decisions'] = [ReviewDecision(**item) for item in fields['decisions']]
    return ProofSnapshot(**fields)
