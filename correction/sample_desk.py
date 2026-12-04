import argparse
from pathlib import Path

from intake.http_service import LibraryRequestHandler, serve as serve_library


class DeskHandler(LibraryRequestHandler):
    def _dispatch(self, method):
        if method == "GET" and self.path == "/ready":
            return 200, {"ready": True}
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
