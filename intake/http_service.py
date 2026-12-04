import argparse
import base64
import binascii
from contextlib import closing
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

from correction.history import REPLACEMENTS_SCHEMA, read_replacement
from correction.outcomes import record_signed_correction
from correction.reproof import open_reproof
from correction.requests import ERRATUM_REQUESTS_SCHEMA, get_round_request
from correction.sample_groups import SAMPLE_GROUPS_SCHEMA
from editing.commands import EditRequest, submit_edit
from editing.lineage import LINEAGE_SCHEMA
from editing.readback import read_current_revision, read_revision
from editing.revisions import REVISIONS_SCHEMA
from intake.documents import EDITIONS_SCHEMA
from intake.imports import IMPORTS_SCHEMA, import_manuscript, read_import
from intake.participants import PARTICIPANTS_SCHEMA, required_participants
from intake.rounds import ROUNDS_SCHEMA, ReviewRound, current_round, get_round, open_round
from intake.storage import ServiceError, initialize_schema, open_database, require_id, transaction
from issue.archive import read_proof
from issue.handover import HANDOVER_SCHEMA, claim_proof
from issue.proofs import PROOFS_SCHEMA, PendingProof, issue_proof
from review.annotations import ANNOTATIONS_SCHEMA, record_annotation
from review.decisions import DECISIONS_SCHEMA, list_revision_decisions, record_decision
from review.projection import build_review_view


_SCHEMAS = (
    EDITIONS_SCHEMA, IMPORTS_SCHEMA, REVISIONS_SCHEMA, LINEAGE_SCHEMA,
    ROUNDS_SCHEMA, PARTICIPANTS_SCHEMA, ANNOTATIONS_SCHEMA, DECISIONS_SCHEMA,
    PROOFS_SCHEMA, HANDOVER_SCHEMA, ERRATUM_REQUESTS_SCHEMA, REPLACEMENTS_SCHEMA,
    SAMPLE_GROUPS_SCHEMA,
)
_MAX_REQUEST_BYTES = 2 * 1024 * 1024


def _round_payload(database: sqlite3.Connection, round_: ReviewRound) -> dict:
    correction = get_round_request(database, round_.round_id)
    return {
        **asdict(round_),
        'participants': required_participants(database, round_.round_id),
        'correction': asdict(correction) if correction else None,
    }


def open_edition(database: sqlite3.Connection, batch: object, content: bytes, participants: object) -> dict:
    edition, initial = import_manuscript(database, batch, content)
    round_ = open_round(database, edition.edition_id, initial.revision_id, participants)
    return {'edition_id': edition.edition_id, 'revision': asdict(initial), 'round': _round_payload(database, round_)}


def _manuscript_bytes(data: dict) -> bytes:
    has_text = 'text' in data
    has_encoded = 'content_b64' in data
    if has_text == has_encoded:
        raise ServiceError('invalid_manuscript', 'Supply exactly one of text and content_b64')
    if has_text:
        if not isinstance(data['text'], str):
            raise ServiceError('invalid_manuscript', 'Manuscript text must be a string')
        return data['text'].encode('utf-8')
    encoded = data['content_b64']
    if not isinstance(encoded, str):
        raise ServiceError('invalid_base64', 'content_b64 must be a Base64 string')
    try:
        return base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as error:
        raise ServiceError('invalid_base64', 'content_b64 must be valid Base64') from error


def _import_only(database, data):
    edition, revision = import_manuscript(database, data.get('batch'), _manuscript_bytes(data))
    return 201, {'edition_id': edition.edition_id, 'revision': asdict(revision)}


def _import_and_open(database, data):
    return 201, open_edition(database, data.get('batch'), _manuscript_bytes(data), data.get('participants'))


def _read_import(database, _, edition_id):
    record = read_import(database, edition_id)
    return 200, {'edition_id': edition_id, 'batch': record.batch, 'text': record.text}


def _open_round(database, data, edition_id):
    round_ = open_round(database, edition_id, data.get('revision_id'), data.get('participants'))
    return 201, _round_payload(database, round_)


def _read_round(database, _, round_id):
    return 200, _round_payload(database, get_round(database, round_id))


def _current_round(database, _, edition_id):
    return 200, _round_payload(database, current_round(database, edition_id))


def _edit(database, data, edition_id):
    request = EditRequest(
        data.get('base_revision_id'), data.get('operation'), data.get('start'), data.get('end'),
        data.get('target'), data.get('text'),
    )
    return 201, asdict(submit_edit(database, edition_id, request))


def _read_revision(database, _, edition_id, revision_id):
    return 200, asdict(read_revision(database, edition_id, revision_id))


def _current_revision(database, _, edition_id):
    return 200, asdict(read_current_revision(database, edition_id))


def _annotate(database, data, edition_id):
    annotation = record_annotation(
        database, edition_id, data.get('author'), data.get('revision_id'),
        data.get('start'), data.get('end'), data.get('note'),
    )
    return 201, {'annotation_id': annotation.annotation_id}


def _review(database, _, round_id, revision_id):
    return 200, asdict(build_review_view(database, round_id, revision_id))


def _decision(database, data, round_id):
    decision = record_decision(
        database, round_id, data.get('revision_id'), data.get('reviewer'), data.get('decision')
    )
    return 201, asdict(decision)


def _decisions(database, _, round_id, revision_id):
    round_ = get_round(database, round_id)
    revision = read_revision(database, round_.edition_id, revision_id)
    decisions = list_revision_decisions(database, round_id, revision.revision_id)
    return 200, {'decisions': [asdict(decision) for decision in decisions]}


def _sign(database, data, round_id):
    correction = get_round_request(database, round_id)
    proof = issue_proof(
        database, round_id, data.get('revision_id'),
        replaces_proof_id=correction.old_proof_id if correction else None,
        correction_reason=correction.reason if correction else None,
    )
    if isinstance(proof, PendingProof):
        return 200, {'status': 'pending', 'missing': proof.missing}
    if correction is not None:
        record_signed_correction(database, correction, proof)
    return 201, {'status': 'signed', 'proof': asdict(proof)}


def _read_proof(database, _, proof_id):
    return 200, asdict(read_proof(database, proof_id))


def _claim(database, _, proof_id):
    proof, receipt = claim_proof(database, proof_id)
    return 200, {'proof': asdict(proof), 'receipt': asdict(receipt)}


def _reproof(database, data, proof_id):
    return 201, _round_payload(database, open_reproof(database, proof_id, data.get('reason')))


def _replacement(database, _, proof_id):
    return 200, asdict(read_replacement(database, proof_id))


_ID = r'([0-9]{1,19})'
_ROUTES = (
    ('POST', '/editions/import', _import_only),
    ('POST', '/editions', _import_and_open),
    ('GET', f'/editions/{_ID}/import', _read_import),
    ('POST', f'/editions/{_ID}/rounds', _open_round),
    ('GET', f'/rounds/{_ID}', _read_round),
    ('GET', f'/editions/{_ID}/rounds/current', _current_round),
    ('POST', f'/editions/{_ID}/edits', _edit),
    ('GET', f'/editions/{_ID}/revisions/{_ID}', _read_revision),
    ('GET', f'/editions/{_ID}/revisions/current', _current_revision),
    ('POST', f'/editions/{_ID}/annotations', _annotate),
    ('GET', f'/rounds/{_ID}/review/{_ID}', _review),
    ('POST', f'/rounds/{_ID}/decisions', _decision),
    ('GET', f'/rounds/{_ID}/decisions/{_ID}', _decisions),
    ('POST', f'/rounds/{_ID}/proofs', _sign),
    ('GET', f'/proofs/{_ID}', _read_proof),
    ('POST', f'/proofs/{_ID}/claim', _claim),
    ('POST', f'/proofs/{_ID}/reproofs', _reproof),
    ('GET', f'/proofs/{_ID}/replacement', _replacement),
)


class LibraryRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self._handle('GET')

    def do_POST(self) -> None:
        self._handle('POST')

    def _read_object(self) -> dict:
        if self.headers.get_content_type() != 'application/json':
            raise ServiceError('invalid_content_type', 'Send an application/json body', 415)
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError as error:
            raise ServiceError('invalid_length', 'Invalid Content-Length') from error
        if length > _MAX_REQUEST_BYTES:
            raise ServiceError('request_too_large', 'The JSON request exceeds 2 MiB', 413)
        if length <= 0:
            raise ServiceError('invalid_json', 'Send a JSON object')
        try:
            payload = json.loads(self.rfile.read(length).decode('utf-8'))
            json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')
        except (ValueError, RecursionError) as error:
            raise ServiceError('invalid_json', 'The body must be valid UTF-8 JSON') from error
        if not isinstance(payload, dict):
            raise ServiceError('invalid_json', 'Send a JSON object')
        return payload

    def _invoke(self, method: str, action, *args) -> tuple[int, dict]:
        data = self._read_object() if method == 'POST' else {}
        with closing(open_database(self.server.database_path)) as database:
            with transaction(database, write=method == 'POST'):
                return action(database, data, *args)

    def _dispatch(self, method: str) -> tuple[int, dict]:
        try:
            path = urlsplit(self.path).path
        except ValueError as error:
            raise ServiceError('invalid_path', 'Invalid request path') from error
        for verb, pattern, action in _ROUTES:
            match = re.fullmatch(pattern, path)
            if verb != method or match is None:
                continue
            ids = tuple(require_id(int(value), 'path ID') for value in match.groups())
            return self._invoke(method, action, *ids)
        raise ServiceError('route_not_found', 'Unknown HTTP endpoint', 404)

    def _handle(self, method: str) -> None:
        try:
            status, result = self._dispatch(method)
        except ServiceError as error:
            status = error.status
            result = {'error': {'code': error.code, 'message': str(error)}}
        except (sqlite3.Error, RuntimeError) as error:
            self.log_error('Request failed: %s', error)
            status = 500
            result = {'error': {'code': 'service_failure', 'message': 'The operation could not be completed'}}
        body = json.dumps(result, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class LibraryServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], database_path: Path):
        self.database_path = database_path
        super().__init__(address, LibraryRequestHandler)


def serve(database: str | Path, host: str = '127.0.0.1', port: int = 0) -> LibraryServer:
    database_path = Path(database).absolute()
    with closing(open_database(database_path)) as connection:
        initialize_schema(connection, _SCHEMAS)
    return LibraryServer((host, port), database_path)


def main() -> None:
    parser = argparse.ArgumentParser(description='Library proofing service')
    parser.add_argument('--database', required=True, type=Path)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', default=8765, type=int)
    args = parser.parse_args()
    with serve(args.database, args.host, args.port) as server:
        host, port = server.server_address
        print(f'Listening on http://{host}:{port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
