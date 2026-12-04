"""Paper sample groups and merge adjudication at the library desk.

Each group binds one old signature (station ``b``) and its direct corrected
signature (station ``a``) into two single-use sample orders.  The stations
hold the orders and their hand-over receipts; the desk assembles the group
over HTTP and later adjudicates exactly one merge per group from what the
stations actually delivered.
"""
from dataclasses import dataclass
import json
import sqlite3
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from correction.history import read_replacement
from intake.storage import ServiceError, require_id
from issue.archive import read_proof
from issue.sample_orders import REFERENCE_PATTERN


SAMPLE_GROUPS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS sample_groups (
    group_id TEXT PRIMARY KEY,
    old_proof_id INTEGER NOT NULL REFERENCES proofs(proof_id),
    new_proof_id INTEGER NOT NULL REFERENCES proofs(proof_id),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ready')),
    ready_announced INTEGER NOT NULL DEFAULT 0 CHECK (ready_announced IN (0, 1))
);

CREATE TABLE IF NOT EXISTS sample_group_orders (
    order_id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL REFERENCES sample_groups(group_id),
    station TEXT NOT NULL CHECK (station IN ('a', 'b')),
    proof_id INTEGER NOT NULL REFERENCES proofs(proof_id),
    provisioned INTEGER NOT NULL DEFAULT 0 CHECK (provisioned IN (0, 1)),
    UNIQUE (proof_id)
);

CREATE TABLE IF NOT EXISTS sample_group_merges (
    group_id TEXT PRIMARY KEY REFERENCES sample_groups(group_id),
    merge_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('pending', 'merged', 'rejected')),
    receipts TEXT NOT NULL DEFAULT '[]',
    remaining TEXT
);
'''

_STATION_ORDER_PATH = '/sample-orders/{order_id}'


def require_reference(value: object, field: str) -> str:
    if not isinstance(value, str) or REFERENCE_PATTERN.fullmatch(value) is None:
        raise ServiceError(
            'invalid_reference',
            f'{field} must be 1 to 64 ASCII letters, digits, underscores or hyphens',
        )
    return value


_OPENER = build_opener(ProxyHandler({}))


def _call_station(base_url: str, method: str, path: str, payload: dict | None = None) -> tuple[int, dict] | None:
    """Return the station response, or ``None`` when the station cannot answer."""
    body = None
    headers = {}
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers = {'Content-Type': 'application/json'}
    request = Request(base_url + path, data=body, headers=headers, method=method)
    try:
        with _OPENER.open(request, timeout=2) as response:
            return response.getcode(), json.load(response)
    except HTTPError as error:
        try:
            with error:
                return error.getcode(), json.load(error)
        except (ValueError, HTTPException):
            return error.getcode(), {}
    except (URLError, HTTPException, OSError, ValueError):
        return None


@dataclass(frozen=True)
class SampleOrder:
    order_id: str
    group_id: str
    station: str
    proof_id: int
    provisioned: bool


def _order_payload(order: SampleOrder) -> dict:
    return {'order_id': order.order_id, 'station': order.station, 'proof_id': order.proof_id}


def _group_row(database: sqlite3.Connection, group_id: str) -> sqlite3.Row:
    row = database.execute(
        'SELECT group_id, old_proof_id, new_proof_id, status, ready_announced '
        'FROM sample_groups WHERE group_id = ?',
        (group_id,),
    ).fetchone()
    if row is None:
        raise ServiceError('group_not_found', 'Unknown sample group', 404)
    return row


def _orders(database: sqlite3.Connection, group_id: str) -> list[SampleOrder]:
    rows = database.execute(
        'SELECT order_id, group_id, station, proof_id, provisioned '
        'FROM sample_group_orders WHERE group_id = ? ORDER BY station',
        (group_id,),
    ).fetchall()
    return [SampleOrder(row['order_id'], row['group_id'], row['station'], row['proof_id'], bool(row['provisioned']))
            for row in rows]


def _next_order_ids(database: sqlite3.Connection, count: int) -> list[str]:
    row = database.execute('SELECT COUNT(*) AS used FROM sample_group_orders').fetchone()
    start = (row['used'] or 0) + 1
    return [f'paper-{start + offset}' for offset in range(count)]


def _provision(database: sqlite3.Connection, station_urls: dict[str, str], order: SampleOrder) -> bool:
    if order.provisioned:
        return True
    response = _call_station(
        station_urls[order.station], 'POST', '/sample-orders',
        {'order_id': order.order_id, 'group_id': order.group_id, 'proof_id': order.proof_id},
    )
    if response is None:
        return False
    status, payload = response
    if status not in (200, 201):
        raise ServiceError('station_refused_order', 'The print station rejected the sample order', 502)
    database.execute('UPDATE sample_group_orders SET provisioned = 1 WHERE order_id = ?', (order.order_id,))
    return True


def _ready_payload(database: sqlite3.Connection, group_id: str) -> dict:
    return {
        'group_id': group_id,
        'status': 'ready',
        'orders': [_order_payload(order) for order in _orders(database, group_id)],
    }


def assemble_group(
    database: sqlite3.Connection, station_urls: dict[str, str], data: dict
) -> tuple[int, dict]:
    group_id = require_reference(data.get('group_id'), 'group_id')
    old_proof_id = require_id(data.get('old_proof_id'), 'old_proof_id')
    new_proof_id = require_id(data.get('new_proof_id'), 'new_proof_id')
    row = database.execute(
        'SELECT group_id, old_proof_id, new_proof_id, status, ready_announced '
        'FROM sample_groups WHERE group_id = ?',
        (group_id,),
    ).fetchone()
    if row is not None:
        if row['old_proof_id'] != old_proof_id or row['new_proof_id'] != new_proof_id:
            raise ServiceError('group_conflict', 'This group number was accepted with different signatures', 409)
    else:
        read_proof(database, old_proof_id)
        read_proof(database, new_proof_id)
        try:
            replacement = read_replacement(database, new_proof_id)
        except ServiceError as error:
            if error.status == 404:
                raise ServiceError('no_correction_link', 'The signatures have no direct correction relationship', 409) from error
            raise
        if replacement.old_proof_id != old_proof_id:
            raise ServiceError('no_correction_link', 'The signatures have no direct correction relationship', 409)
        for proof_id in (old_proof_id, new_proof_id):
            enrolled = database.execute(
                'SELECT group_id FROM sample_group_orders WHERE proof_id = ?', (proof_id,)
            ).fetchone()
            if enrolled is not None and enrolled['group_id'] != group_id:
                raise ServiceError('proof_already_grouped', 'This signature already belongs to another group', 409)
        database.execute(
            'INSERT INTO sample_groups (group_id, old_proof_id, new_proof_id) VALUES (?, ?, ?)',
            (group_id, old_proof_id, new_proof_id),
        )
        (a_order, b_order) = _next_order_ids(database, 2)
        for order_id, station, proof_id in ((a_order, 'a', new_proof_id), (b_order, 'b', old_proof_id)):
            database.execute(
                'INSERT INTO sample_group_orders (order_id, group_id, station, proof_id) VALUES (?, ?, ?, ?)',
                (order_id, group_id, station, proof_id),
            )
    orders = _orders(database, group_id)
    all_provisioned = True
    for order in orders:
        if not _provision(database, station_urls, order):
            all_provisioned = False
    if not all_provisioned:
        database.execute("UPDATE sample_groups SET status = 'pending' WHERE group_id = ?", (group_id,))
        return 202, {'group_id': group_id, 'status': 'pending'}
    row = _group_row(database, group_id)
    database.execute("UPDATE sample_groups SET status = 'ready' WHERE group_id = ?", (group_id,))
    if row['ready_announced']:
        return 200, _ready_payload(database, group_id)
    database.execute('UPDATE sample_groups SET ready_announced = 1 WHERE group_id = ?', (group_id,))
    return 201, _ready_payload(database, group_id)


def _merge_row(database: sqlite3.Connection, group_id: str) -> sqlite3.Row | None:
    return database.execute(
        'SELECT group_id, merge_id, status, receipts, remaining FROM sample_group_merges WHERE group_id = ?',
        (group_id,),
    ).fetchone()


def _merge_payload(row: sqlite3.Row) -> dict:
    return {
        'group_id': row['group_id'],
        'merge_id': row['merge_id'],
        'status': row['status'],
        'receipts': json.loads(row['receipts']),
        'remaining': None if row['remaining'] is None else json.loads(row['remaining']),
    }


_MERGE_STATUS = {'merged': 200, 'pending': 202, 'rejected': 409}


def _station_evidence(
    station_urls: dict[str, str], orders: list[SampleOrder]
) -> dict[str, dict] | None:
    evidence: dict[str, dict] = {}
    for order in orders:
        response = _call_station(station_urls[order.station], 'GET', _STATION_ORDER_PATH.format(order_id=order.order_id))
        if response is None:
            return None
        status, payload = response
        if status != 200 or not isinstance(payload.get('deliveries'), list):
            return None
        evidence[order.station] = payload
    return evidence


def _receipt_for(order: SampleOrder, payload: dict, station: str) -> dict | None:
    for delivery in payload.get('deliveries', []):
        if delivery.get('order_id') != order.order_id:
            continue
        if delivery.get('station') != station or delivery.get('proof_id') != order.proof_id:
            raise ServiceError('station_receipt_mismatch', 'The station receipt does not match its order', 502)
        return {
            'order_id': order.order_id, 'station': delivery['station'],
            'proof_id': delivery['proof_id'], 'delivery_id': delivery['delivery_id'],
        }
    return None


def _disqualify(station_urls: dict[str, str], order: SampleOrder) -> bool:
    response = _call_station(
        station_urls[order.station], 'POST', f'/sample-orders/{order.order_id}/disqualify', {}
    )
    return response is not None and response[0] == 200


def _adjudicate(
    database: sqlite3.Connection, station_urls: dict[str, str], group_id: str, orders: list[SampleOrder]
) -> tuple[dict, list[SampleOrder]] | None:
    evidence = _station_evidence(station_urls, orders)
    if evidence is None:
        return None
    by_station = {order.station: order for order in orders}
    receipts: dict[str, dict] = {}
    for station, order in by_station.items():
        receipt = _receipt_for(order, evidence[station], station)
        if receipt is not None:
            receipts[station] = receipt
    delivered = set(receipts)
    if delivered == {'a', 'b'}:
        return {
            'group_id': group_id, 'merge_id': None, 'status': 'rejected',
            'receipts': [receipts['a'], receipts['b']], 'remaining': None,
        }, []
    remaining = None
    disqualified: list[SampleOrder] = []
    if not delivered:
        remaining = _order_payload(by_station['a'])
        disqualified.append(by_station['b'])
    elif 'b' in delivered:
        disqualified.append(by_station['a'])
    else:
        disqualified.append(by_station['b'])
    return {
        'group_id': group_id, 'merge_id': None, 'status': 'merged',
        'receipts': [receipts[station] for station in sorted(delivered)],
        'remaining': remaining,
    }, disqualified


def _remember_pending(database: sqlite3.Connection, group_id: str, merge_id: str, row) -> None:
    if row is None:
        database.execute(
            "INSERT INTO sample_group_merges (group_id, merge_id, status) VALUES (?, ?, 'pending')",
            (group_id, merge_id),
        )


def request_merge(
    database: sqlite3.Connection, station_urls: dict[str, str], group_id: str, data: dict
) -> tuple[int, dict]:
    merge_id = require_reference(data.get('merge_id'), 'merge_id')
    _group_row(database, group_id)
    existing = _merge_row(database, group_id)
    if existing is not None:
        if existing['merge_id'] != merge_id:
            raise ServiceError('merge_conflict', 'This group already started a different merge', 409)
        if existing['status'] != 'pending':
            return _MERGE_STATUS[existing['status']], _merge_payload(existing)
        row = existing
    else:
        other = database.execute(
            'SELECT group_id FROM sample_group_merges WHERE merge_id = ?', (merge_id,)
        ).fetchone()
        if other is not None:
            raise ServiceError('merge_conflict', 'This merge number was accepted for another group', 409)
        row = None
    group = _group_row(database, group_id)
    if group['status'] != 'ready':
        _remember_pending(database, group_id, merge_id, row)
        return 202, {'group_id': group_id, 'merge_id': merge_id, 'status': 'pending'}
    orders = _orders(database, group_id)
    outcome = _adjudicate(database, station_urls, group_id, orders)
    if outcome is None:
        _remember_pending(database, group_id, merge_id, row)
        return 202, {'group_id': group_id, 'merge_id': merge_id, 'status': 'pending'}
    verdict, disqualified = outcome
    for order in disqualified:
        if not _disqualify(station_urls, order):
            _remember_pending(database, group_id, merge_id, row)
            return 202, {'group_id': group_id, 'merge_id': merge_id, 'status': 'pending'}
    verdict['merge_id'] = merge_id
    receipts = json.dumps(verdict['receipts'], ensure_ascii=False, sort_keys=True)
    remaining = None if verdict['remaining'] is None else json.dumps(verdict['remaining'], ensure_ascii=False, sort_keys=True)
    if row is None:
        database.execute(
            'INSERT INTO sample_group_merges (group_id, merge_id, status, receipts, remaining) VALUES (?, ?, ?, ?, ?)',
            (group_id, merge_id, verdict['status'], receipts, remaining),
        )
    else:
        database.execute(
            'UPDATE sample_group_merges SET status = ?, receipts = ?, remaining = ? WHERE group_id = ?',
            (verdict['status'], receipts, remaining, group_id),
        )
    return _MERGE_STATUS[verdict['status']], verdict


def read_merge(database: sqlite3.Connection, group_id: str, merge_id: str) -> tuple[int, dict]:
    _group_row(database, group_id)
    existing = _merge_row(database, group_id)
    if existing is None or existing['merge_id'] != merge_id:
        raise ServiceError('merge_not_found', 'Unknown merge', 404)
    return 200, _merge_payload(existing)
