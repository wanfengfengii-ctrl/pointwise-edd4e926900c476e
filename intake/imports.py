from dataclasses import dataclass
import sqlite3

from editing.lineage import record_initial_lineage
from editing.revisions import Revision, create_initial_revision
from intake.documents import Edition, create_edition, get_edition
from intake.storage import ServiceError, require_text


IMPORTS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS manuscript_imports (
    edition_id INTEGER PRIMARY KEY REFERENCES editions(edition_id),
    batch TEXT NOT NULL,
    original_utf8 BLOB NOT NULL
);
'''


@dataclass(frozen=True)
class ImportRecord:
    edition_id: int
    batch: str
    original_utf8: bytes

    @property
    def text(self) -> str:
        return self.original_utf8.decode('utf-8')


def import_manuscript(
    database: sqlite3.Connection, batch: object, original_utf8: bytes
) -> tuple[Edition, Revision]:
    batch = require_text(batch, 'batch')
    try:
        text = original_utf8.decode('utf-8')
    except UnicodeDecodeError as error:
        raise ServiceError('invalid_utf8', 'The manuscript must be valid UTF-8') from error
    require_text(text, 'manuscript')
    edition = create_edition(database)
    database.execute(
        'INSERT INTO manuscript_imports (edition_id, batch, original_utf8) VALUES (?, ?, ?)',
        (edition.edition_id, batch, original_utf8),
    )
    revision = create_initial_revision(database, edition, text)
    record_initial_lineage(database, revision)
    return edition, revision


def read_import(database: sqlite3.Connection, edition_id: int) -> ImportRecord:
    get_edition(database, edition_id)
    row = database.execute(
        'SELECT edition_id, batch, original_utf8 FROM manuscript_imports WHERE edition_id = ?',
        (edition_id,),
    ).fetchone()
    if row is None:
        raise RuntimeError('Edition has no import record')
    return ImportRecord(**dict(row))
