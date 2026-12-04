import sqlite3

from editing.revisions import Revision, get_head, get_revision
from intake.documents import get_edition
from intake.storage import require_id


def read_revision(database: sqlite3.Connection, edition_id: int, revision_id: int) -> Revision:
    get_edition(database, edition_id)
    return get_revision(database, edition_id, require_id(revision_id, 'revision_id'))


def read_current_revision(database: sqlite3.Connection, edition_id: int) -> Revision:
    return get_head(database, edition_id)
