from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterable, Iterator


class ServiceError(ValueError):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


def require_id(value: object, field: str) -> int:
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise ServiceError('invalid_id', f'{field} must be a positive integer ID')
    return value


def require_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ServiceError('invalid_text', f'{field} must contain text')
    return value


def open_database(path: str | Path) -> sqlite3.Connection:
    database = sqlite3.connect(path, timeout=5, isolation_level=None)
    database.row_factory = sqlite3.Row
    database.execute('PRAGMA foreign_keys = ON')
    return database


def initialize_schema(database: sqlite3.Connection, schemas: Iterable[str]) -> None:
    script = '\n'.join(('BEGIN IMMEDIATE;', *schemas, 'COMMIT;'))
    try:
        database.executescript(script)
    except BaseException:
        database.rollback()
        raise


@contextmanager
def transaction(database: sqlite3.Connection, *, write: bool) -> Iterator[None]:
    database.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        database.commit()
    except BaseException:
        database.rollback()
        raise
