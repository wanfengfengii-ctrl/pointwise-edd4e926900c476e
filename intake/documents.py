from dataclasses import dataclass
import sqlite3

from intake.storage import ServiceError


EDITIONS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS editions (
    edition_id INTEGER PRIMARY KEY
);
'''


@dataclass(frozen=True)
class Edition:
    edition_id: int


def create_edition(database: sqlite3.Connection) -> Edition:
    cursor = database.execute('INSERT INTO editions DEFAULT VALUES')
    return Edition(cursor.lastrowid)


def get_edition(database: sqlite3.Connection, edition_id: int) -> Edition:
    row = database.execute(
        'SELECT edition_id FROM editions WHERE edition_id = ?', (edition_id,)
    ).fetchone()
    if row is None:
        raise ServiceError('edition_not_found', 'Unknown edition', 404)
    return Edition(row['edition_id'])
