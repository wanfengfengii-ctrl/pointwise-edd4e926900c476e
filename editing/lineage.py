import json
import sqlite3

from editing.operations import EditPlan, Retained
from editing.revisions import Revision


LINEAGE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS revision_lineage (
    revision_id INTEGER PRIMARY KEY,
    edition_id INTEGER NOT NULL,
    identities TEXT NOT NULL,
    FOREIGN KEY (edition_id, revision_id) REFERENCES revisions(edition_id, revision_id)
);
'''

CharacterIdentity = tuple[int, int]


def _write(
    database: sqlite3.Connection, revision: Revision, identities: list[CharacterIdentity]
) -> None:
    if len(identities) != len(revision.text):
        raise RuntimeError('The lineage and the revision have different lengths')
    database.execute(
        'INSERT INTO revision_lineage (revision_id, edition_id, identities) VALUES (?, ?, ?)',
        (revision.revision_id, revision.edition_id, json.dumps(identities, separators=(',', ':'))),
    )


def record_initial_lineage(database: sqlite3.Connection, revision: Revision) -> None:
    identities = [(revision.revision_id, position) for position in range(len(revision.text))]
    _write(database, revision, identities)


def record_edit_lineage(
    database: sqlite3.Connection, base: Revision, revision: Revision, plan: EditPlan
) -> None:
    previous = read_lineage(database, base)
    identities: list[CharacterIdentity] = []
    for fragment in plan.fragments:
        if isinstance(fragment, Retained):
            identities.extend(previous[fragment.start:fragment.end])
        else:
            first = len(identities)
            identities.extend((revision.revision_id, first + offset) for offset in range(len(fragment.text)))
    _write(database, revision, identities)


def read_lineage(database: sqlite3.Connection, revision: Revision) -> list[CharacterIdentity]:
    row = database.execute(
        'SELECT identities FROM revision_lineage WHERE revision_id = ? AND edition_id = ?',
        (revision.revision_id, revision.edition_id),
    ).fetchone()
    if row is None:
        raise RuntimeError('Revision has no character lineage')
    return [(birth, offset) for birth, offset in json.loads(row['identities'])]
