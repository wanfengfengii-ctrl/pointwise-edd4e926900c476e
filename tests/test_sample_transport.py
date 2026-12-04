from functools import partial
from http.client import RemoteDisconnected
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from urllib.error import URLError
import unittest

from correction.sample_desk import serve as serve_desk
from issue.sample_station import serve as serve_station
from tests.http_client import LibraryHTTPTests, LocalLibrary


def drop_capable(handler):
    class FixtureHandler(handler):
        def _handle(self, method):
            if not self.server.take_dropped_reply(method, self.path):
                return super()._handle(method)
            output = self.wfile
            try:
                with BytesIO() as discarded:
                    self.wfile = discarded
                    return super()._handle(method)
            finally:
                self.wfile = output
                self.close_connection = True

    return FixtureHandler


class LocalNode(LocalLibrary):
    def __init__(self, database, factory):
        super().__init__(database)
        self.factory = factory
        self.port = 0
        self._lock = Lock()
        self._drops = set()

    def drop_next_reply(self, method, path):
        with self._lock:
            self._drops.add((method, path))

    def take_dropped_reply(self, method, path):
        key = (method, path)
        with self._lock:
            if key not in self._drops:
                return False
            self._drops.remove(key)
            return True

    def start(self):
        self.server = self.factory(self.database, port=self.port)
        self.port = self.server.server_address[1]
        self.server.take_dropped_reply = self.take_dropped_reply
        self.server.RequestHandlerClass = drop_capable(self.server.RequestHandlerClass)
        self.worker = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        self.worker.start()

    def stop(self):
        if self.server is not None:
            super().stop()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"


class SampleTransportTests(LibraryHTTPTests):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.a = self.enterContext(LocalNode(root / "press-a.sqlite3", partial(serve_station, station="a")))
        self.b = self.enterContext(LocalNode(root / "press-b.sqlite3", partial(serve_station, station="b")))
        desk = partial(serve_desk, station_a=self.a.url, station_b=self.b.url)
        self.library = self.enterContext(LocalNode(root / "desk.sqlite3", desk))

    def proof_pair(self):
        edition, first_round, original = self.open_manuscript("桥")
        for reviewer in ("甲", "乙"):
            self.decision(first_round, original, reviewer)
        old = self.sign(first_round, original)
        old_id = old["proof_id"]
        reproof = self.post(f"/proofs/{old_id}/reproofs", {"reason": "更正地名"})
        revision = self.edit(edition, original, "replace", 0, 1, text="渡")["revision_id"]
        for reviewer in ("甲", "乙"):
            self.decision(reproof["round_id"], revision, reviewer)
        return old, self.sign(reproof["round_id"], revision)

    def test_proofing_and_station_transport(self):
        self.assertEqual(self.get("/ready"), {"ready": True})
        original, corrected = self.proof_pair()
        old_id = original["proof_id"]
        new_id = corrected["proof_id"]
        link = self.get(f"/proofs/{new_id}/replacement")
        self.assertEqual((link["old_proof_id"], link["new_proof_id"]), (old_id, new_id))
        self.assertEqual([p["snapshot"]["text"] for p in (original, corrected)], ["桥", "渡"])

        self.a.drop_next_reply("GET", "/ready")
        with self.assertRaises(RemoteDisconnected):
            self.a.request("GET", "/ready")
        self.assertEqual(self.a.request("GET", "/ready"), (200, {"ready": True, "station": "a"}))
        self.assertEqual(self.b.request("GET", "/ready"), (200, {"ready": True, "station": "b"}))
        self.assertEqual(len({self.a.database, self.b.database, self.library.database}), 3)
        self.assertTrue(all(node.database.is_file() for node in (self.a, self.b, self.library)))
        self.b.stop()
        with self.assertRaises(URLError):
            self.library.opener.open(self.b.url + "/ready", timeout=2)
        receipts = [self.claim(old_id), self.claim(new_id)]
        self.b.start()
        self.assertEqual(self.b.request("GET", "/ready"), (200, {"ready": True, "station": "b"}))
        self.library.restart()
        self.assertEqual([self.claim(old_id), self.claim(new_id)], receipts)
        self.assertEqual(self.get(f"/proofs/{new_id}/replacement"), link)


if __name__ == "__main__":
    unittest.main()
