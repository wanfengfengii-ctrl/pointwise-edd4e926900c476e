"""Paper sample orders and hand-over deliveries kept by a print station.

The station owns its own SQLite file.  An order is provisioned by the desk
while a sample group is assembled; from then on the station can accept a
single hand-over even when the desk is unreachable.  The desk later reads the
recorded delivery back over HTTP when it adjudicates the merge.
"""
from dataclasses import dataclass
import re
import sqlite3

from intake.storage import ServiceError, require_id


SAMPLE_ORDER_SCHEMA = '''
CREATE TABLE IF NOT EXISTS station_sample_orders (
    order_id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL,
    proof_id INTEGER NOT NULL,
    disqualified INTEGER NOT NULL DEFAULT 0 CHECK (disqualified IN (0, 1))
);

CREATE TABLE IF NOT EXISTS station_deliveries (
    delivery_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL UNIQUE REFERENCES station_sample_orders(order_id),
    proof_id INTEGER NOT NULL,
    station TEXT NOT NULL
);
'''

REFERENCE_PATTERN = re.compile(r'[A-Za-z0-9_-]{1,64}')


def require_reference(value: object, field: str) -> str:
    if not isinstance(value, str) or REFERENCE_PATTERN.fullmatch(value) is None:
        raise ServiceError(
            'invalid_reference',
            f'{field} must be 1 to 64 ASCII letters, digits, underscores or hyphens',
        )
    return value


@dataclass(frozen=True)
class StationOrder:
    order_id: str
    group_id: str
    proof_id: int
    disqualified: bool


def _order_payload(order: StationOrder, station: str, deliveries: list[dict]) -> dict:
    return {
        'order_id': order.order_id,
        'station': station,
        'proof_id': order.proof_id,
        'disqualified': order.disqualified,
        'deliveries': deliveries,
    }


def _read_order(database: sqlite3.Connection, order_id: str) -> StationOrder:
    row = database.execute(
        '''SELECT order_id, group_id, proof_id, disqualified
           FROM station_sample_orders WHERE order_id = ?''',
        (order_id,),
    ).fetchone()
    if row is None:
        raise ServiceError('order_not_found', 'Unknown sample order', 404)
    return StationOrder(row['order_id'], row['group_id'], row['proof_id'], bool(row['disqualified']))


def _deliveries(database: sqlite3.Connection, order_id: str, station: str) -> list[dict]:
    rows = database.execute(
        '''SELECT order_id, station, proof_id, delivery_id
           FROM station_deliveries WHERE order_id = ? ORDER BY rowid''',
        (order_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def register_order(database: sqlite3.Connection, station: str, data: dict) -> tuple[int, dict]:
    order_id = require_reference(data.get('order_id'), 'order_id')
    proof_id = require_id(data.get('proof_id'), 'proof_id')
    group_id = data.get('group_id')
    if group_id is None:
        group_id = ''
    else:
        group_id = require_reference(group_id, 'group_id')
    row = database.execute(
        'SELECT order_id, group_id, proof_id FROM station_sample_orders WHERE order_id = ?',
        (order_id,),
    ).fetchone()
    if row is not None:
        if row['proof_id'] != proof_id or row['group_id'] != group_id:
            raise ServiceError('order_conflict', 'This order was provisioned with different content', 409)
        order = _read_order(database, order_id)
        return 200, _order_payload(order, station, _deliveries(database, order_id, station))
    database.execute(
        'INSERT INTO station_sample_orders (order_id, group_id, proof_id) VALUES (?, ?, ?)',
        (order_id, group_id, proof_id),
    )
    order = _read_order(database, order_id)
    return 201, _order_payload(order, station, [])


def read_order(database: sqlite3.Connection, station: str, order_id: str) -> tuple[int, dict]:
    order = _read_order(database, order_id)
    return 200, _order_payload(order, station, _deliveries(database, order_id, station))


def deliver_sample(
    database: sqlite3.Connection, station: str, order_id: str, data: dict
) -> tuple[int, dict]:
    delivery_id = require_reference(data.get('delivery_id'), 'delivery_id')
    order = _read_order(database, order_id)
    recorded = database.execute(
        'SELECT order_id, station, proof_id, delivery_id FROM station_deliveries WHERE order_id = ?',
        (order_id,),
    ).fetchone()
    if recorded is not None:
        if recorded['delivery_id'] != delivery_id:
            raise ServiceError('delivery_conflict', 'This order was already handed over under another number', 409)
        return 200, {'receipt': dict(recorded)}
    by_number = database.execute(
        'SELECT order_id FROM station_deliveries WHERE delivery_id = ?', (delivery_id,)
    ).fetchone()
    if by_number is not None:
        raise ServiceError('delivery_conflict', 'This delivery number already belongs to another order', 409)
    if order.disqualified:
        raise ServiceError('order_disqualified', 'This order is no longer eligible for a first hand-over', 409)
    database.execute(
        'INSERT INTO station_deliveries (delivery_id, order_id, proof_id, station) VALUES (?, ?, ?, ?)',
        (delivery_id, order.order_id, order.proof_id, station),
    )
    receipt = {
        'order_id': order.order_id, 'station': station,
        'proof_id': order.proof_id, 'delivery_id': delivery_id,
    }
    return 200, {'receipt': receipt}


def disqualify_order(database: sqlite3.Connection, station: str, order_id: str) -> tuple[int, dict]:
    order = _read_order(database, order_id)
    database.execute(
        'UPDATE station_sample_orders SET disqualified = 1 WHERE order_id = ?', (order_id,)
    )
    order = _read_order(database, order_id)
    return 200, _order_payload(order, station, _deliveries(database, order_id, station))
