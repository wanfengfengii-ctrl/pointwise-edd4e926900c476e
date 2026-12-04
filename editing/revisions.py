from dataclasses import dataclass
import sqlite3

from intake.documents import Edition, get_edition
from intake.storage import ServiceError


REVISIONS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS revisions (
    revision_id INTEGER PRIMARY KEY,
    edition_id INTEGER NOT NULL REFERENCES editions(edition_id),
    parent_revision_id INTEGER,
    text TEXT NOT NULL,
    UNIQUE (edition_id, revision_id),
    UNIQUE (parent_revision_id),
    FOREIGN KEY (edition_id, parent_revision_id) REFERENCES revisions(edition_id, revision_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_initial_revision
    ON revisions(edition_id) WHERE parent_revision_id IS NULL;
CREATE TABLE IF NOT EXISTS revision_heads (
    edition_id INTEGER PRIMARY KEY REFERENCES editions(edition_id),
    revision_id INTEGER NOT NULL,
    FOREIGN KEY (edition_id, revision_id) REFERENCES revisions(edition_id, revision_id)
);
'''


@dataclass(frozen=True)
class Revision:
    edition_id: int
    revision_id: int
    parent_revision_id: int | None
    text: str


def _store_revision(
    database: sqlite3.Connection, edition_id: int, parent_revision_id: int | None, text: str
) -> Revision:
    cursor = database.execute(
        'INSERT INTO revisions (edition_id, parent_revision_id, text) VALUES (?, ?, ?)',
        (edition_id, parent_revision_id, text),
    )
    revision = Revision(edition_id, cursor.lastrowid, parent_revision_id, text)
    database.execute(
        '''INSERT INTO revision_heads (edition_id, revision_id) VALUES (?, ?)
           ON CONFLICT (edition_id) DO UPDATE SET revision_id = excluded.revision_id''',
        (edition_id, revision.revision_id),
    )
    return revision


def create_initial_revision(database: sqlite3.Connection, edition: Edition, text: str) -> Revision:
    return _store_revision(database, edition.edition_id, None, text)


def get_revision(database: sqlite3.Connection, edition_id: int, revision_id: int) -> Revision:
    row = database.execute(
        'SELECT edition_id, revision_id, parent_revision_id, text FROM revisions WHERE revision_id = ?',
        (revision_id,),
    ).fetchone()
    if row is None:
        raise ServiceError('revision_not_found', 'Unknown revision', 404)
    if row['edition_id'] != edition_id:
        raise ServiceError('foreign_revision', 'The revision belongs to another edition')
    return Revision(**dict(row))


def get_head(database: sqlite3.Connection, edition_id: int) -> Revision:
    get_edition(database, edition_id)
    row = database.execute(
        'SELECT revision_id FROM revision_heads WHERE edition_id = ?', (edition_id,)
    ).fetchone()
    if row is None:
        raise RuntimeError('Edition has no revision head')
    return get_revision(database, edition_id, row['revision_id'])


def require_current_revision(
    database: sqlite3.Connection, edition_id: int, base_revision_id: int
) -> Revision:
    head = get_head(database, edition_id)
    if head.revision_id == base_revision_id:
        return head
    get_revision(database, edition_id, base_revision_id)
    raise ServiceError('stale_revision', 'The edit base is no longer current', 409)


def append_revision(database: sqlite3.Connection, base: Revision, text: str) -> Revision:
    return _store_revision(database, base.edition_id, base.revision_id, text)
