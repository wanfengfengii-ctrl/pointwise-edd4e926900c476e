from dataclasses import dataclass
import sqlite3

from editing.lineage import CharacterIdentity, read_lineage
from editing.readback import read_revision
from intake.rounds import get_round
from review.annotations import Annotation, list_round_annotations


@dataclass(frozen=True)
class ProjectedAnnotation:
    annotation_id: int
    author: str
    source_revision_id: int
    original_range: list[int]
    note: str
    ranges: list[list[int]]
    status: str


@dataclass(frozen=True)
class ReviewView:
    round_id: int
    edition_id: int
    revision_id: int
    text: str
    annotations: list[ProjectedAnnotation]


def project_annotation(
    annotation: Annotation,
    source_lineage: list[CharacterIdentity],
    target_lineage: list[CharacterIdentity],
) -> ProjectedAnnotation:
    selected = set(source_lineage[annotation.start:annotation.end])
    ranges: list[list[int]] = []
    retained = 0
    for position, identity in enumerate(target_lineage):
        if identity not in selected:
            continue
        retained += 1
        if ranges and ranges[-1][1] == position:
            ranges[-1][1] = position + 1
        else:
            ranges.append([position, position + 1])
    if retained == 0:
        status = '全部已删'
    elif retained == annotation.end - annotation.start:
        status = '完整'
    else:
        status = '部分已删'
    return ProjectedAnnotation(
        annotation.annotation_id, annotation.author, annotation.source_revision_id,
        [annotation.start, annotation.end], annotation.note, ranges, status,
    )


def build_review_view(database: sqlite3.Connection, round_id: int, revision_id: int) -> ReviewView:
    round_ = get_round(database, round_id)
    target = read_revision(database, round_.edition_id, revision_id)
    target_lineage = read_lineage(database, target)
    lineages = {target.revision_id: target_lineage}
    projected = []
    for annotation in list_round_annotations(database, round_id):
        source_id = annotation.source_revision_id
        if source_id not in lineages:
            source = read_revision(database, round_.edition_id, source_id)
            lineages[source_id] = read_lineage(database, source)
        projected.append(project_annotation(annotation, lineages[source_id], target_lineage))
    return ReviewView(round_id, round_.edition_id, target.revision_id, target.text, projected)
