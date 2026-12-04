from dataclasses import dataclass
import sqlite3

from editing.readback import read_revision
from intake.participants import require_participant
from intake.rounds import current_round
from intake.storage import ServiceError, require_text


ANNOTATIONS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS annotations (
    annotation_id INTEGER PRIMARY KEY,
    edition_id INTEGER NOT NULL,
    round_id INTEGER NOT NULL,
    author TEXT NOT NULL,
    source_revision_id INTEGER NOT NULL,
    start INTEGER NOT NULL CHECK (start >= 0),
    end INTEGER NOT NULL CHECK (end > start),
    note TEXT NOT NULL,
    FOREIGN KEY (edition_id, round_id) REFERENCES review_rounds(edition_id, round_id),
    FOREIGN KEY (round_id, author) REFERENCES round_participants(round_id, name),
    FOREIGN KEY (edition_id, source_revision_id) REFERENCES revisions(edition_id, revision_id)
);
CREATE INDEX IF NOT EXISTS annotations_in_round ON annotations(round_id, annotation_id);
'''


@dataclass(frozen=True)
class Annotation:
    annotation_id: int
    round_id: int
    author: str
    source_revision_id: int
    start: int
    end: int
    note: str


def record_annotation(
    database: sqlite3.Connection,
    edition_id: int,
    author: object,
    revision_id: int,
    start: object,
    end: object,
    note: object,
) -> Annotation:
    round_ = current_round(database, edition_id)
    author = require_participant(database, round_.round_id, author)
    source = read_revision(database, edition_id, revision_id)
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(source.text):
        raise ServiceError('invalid_selection', 'Select a nonempty range within the source revision')
    note = require_text(note, 'note')
    cursor = database.execute(
        '''INSERT INTO annotations (edition_id, round_id, author, source_revision_id, start, end, note)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (edition_id, round_.round_id, author, source.revision_id, start, end, note),
    )
    return Annotation(cursor.lastrowid, round_.round_id, author, source.revision_id, start, end, note)


def list_round_annotations(database: sqlite3.Connection, round_id: int) -> list[Annotation]:
    rows = database.execute(
        '''SELECT annotation_id, round_id, author, source_revision_id, start, end, note
           FROM annotations WHERE round_id = ? ORDER BY annotation_id''',
        (round_id,),
    )
    return [Annotation(**dict(row)) for row in rows]
