from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
import unittest

from intake.http_service import serve


class LocalLibrary:
    def __init__(self, database: Path):
        self.database = database
        self.server = None
        self.worker = None
        self.opener = build_opener(ProxyHandler({}))

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.stop()

    def start(self):
        self.server = serve(self.database)
        self.worker = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02})
        self.worker.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join(timeout=5)
        if self.worker.is_alive():
            raise RuntimeError('HTTP test server did not stop')
        self.server = None
        self.worker = None

    def restart(self):
        self.stop()
        self.start()

    def request(self, method, path, data=None):
        host, port = self.server.server_address
        body = None if data is None else json.dumps(data, ensure_ascii=False).encode('utf-8')
        headers = {'Content-Type': 'application/json'} if body is not None else {}
        request = Request(f'http://{host}:{port}{path}', data=body, headers=headers, method=method)
        try:
            response = self.opener.open(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.getcode(), json.load(response)

    def counts(self, *tables):
        # Table names are constants supplied by the regression tests.
        with closing(sqlite3.connect(self.database)) as database:
            return tuple(database.execute(f'SELECT count(*) FROM {name}').fetchone()[0] for name in tables)


class LibraryHTTPTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.library = self.enterContext(LocalLibrary(Path(directory) / 'work.sqlite3'))

    def call(self, method, path, *, status, data=None):
        actual_status, response = self.library.request(method, path, data)
        self.assertEqual(actual_status, status, response)
        return response

    def get(self, path):
        return self.call('GET', path, status=200)

    def post(self, path, data, status=201):
        return self.call('POST', path, status=status, data=data)

    def error(self, method, path, status, code, data=None):
        response = self.call(method, path, status=status, data=data)
        self.assertEqual(response['error']['code'], code)

    def open_manuscript(self, text, participants=('甲', '乙')):
        opened = self.post('/editions', {'batch': '馆刊-01', 'text': text, 'participants': list(participants)})
        return opened['edition_id'], opened['round']['round_id'], opened['revision']['revision_id']

    def edit(self, edition, base, operation, start, end, **options):
        return self.post(f'/editions/{edition}/edits', {
            'base_revision_id': base, 'operation': operation, 'start': start, 'end': end, **options,
        })

    def annotate(self, edition, revision, start, end, author='甲', note='核对原文'):
        return self.post(f'/editions/{edition}/annotations', {
            'author': author, 'revision_id': revision, 'start': start, 'end': end, 'note': note,
        })['annotation_id']

    def view(self, round_id, revision):
        return self.get(f'/rounds/{round_id}/review/{revision}')

    def decision(self, round_id, revision, reviewer, decision='已核对'):
        return self.post(f'/rounds/{round_id}/decisions', {
            'revision_id': revision, 'reviewer': reviewer, 'decision': decision,
        })

    def sign(self, round_id, revision, *, pending=False):
        response = self.post(f'/rounds/{round_id}/proofs', {'revision_id': revision}, 200 if pending else 201)
        self.assertEqual(response['status'], 'pending' if pending else 'signed')
        return response if pending else response['proof']

    def claim(self, proof_id):
        return self.post(f'/proofs/{proof_id}/claim', {}, 200)
