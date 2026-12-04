import argparse
from pathlib import Path
import re
from urllib.parse import urlsplit

from correction.sample_groups import assemble_group, read_merge, request_merge, require_reference
from intake.http_service import LibraryRequestHandler, serve as serve_library
from intake.storage import ServiceError


_REFERENCE = r'([A-Za-z0-9_-]{1,64})'


def _assemble(server):
    return lambda database, data: assemble_group(database, server.station_urls, data)


def _merge(server):
    return lambda database, data, group_id: request_merge(database, server.station_urls, group_id, data)


def _read(database, _, group_id, merge_id):
    return read_merge(database, group_id, merge_id)


_SAMPLE_ROUTES = (
    ('POST', '/sample-groups', _assemble),
    ('POST', f'/sample-groups/{_REFERENCE}/merges', _merge),
    ('GET', f'/sample-groups/{_REFERENCE}/merges/{_REFERENCE}', lambda server: _read),
)


class DeskHandler(LibraryRequestHandler):
    def _dispatch(self, method: str) -> tuple[int, dict]:
        if method == 'GET' and self.path == '/ready':
            return 200, {'ready': True}
        try:
            path = urlsplit(self.path).path
        except ValueError as error:
            raise ServiceError('invalid_path', 'Invalid request path') from error
        for verb, pattern, make_action in _SAMPLE_ROUTES:
            match = re.fullmatch(pattern, path)
            if verb != method or match is None:
                continue
            references = tuple(require_reference(value, 'reference') for value in match.groups())
            return self._invoke(method, make_action(self.server), *references)
        return super()._dispatch(method)


def serve(database, host="127.0.0.1", port=0, *, station_a, station_b):
    if host != "127.0.0.1":
        raise ValueError("Use the loopback host")
    server = serve_library(database, host, port)
    server.station_urls = {"a": station_a, "b": station_b}
    server.RequestHandlerClass = DeskHandler
    return server


def main():
    parser = argparse.ArgumentParser(description="Library proofing desk")
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--host", default="127.0.0.1", choices=("127.0.0.1",))
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--station-a", default="http://127.0.0.1:18761")
    parser.add_argument("--station-b", default="http://127.0.0.1:18762")
    args = parser.parse_args()
    with serve(args.database, args.host, args.port, station_a=args.station_a, station_b=args.station_b) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
