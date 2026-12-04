import argparse
from contextlib import closing
from pathlib import Path

from intake.http_service import LibraryRequestHandler, LibraryServer
from intake.storage import ServiceError, initialize_schema, open_database, transaction


_STATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS station_identity (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    station TEXT NOT NULL CHECK (station IN ('a', 'b'))
);
"""


class StationHandler(LibraryRequestHandler):
    def _dispatch(self, method):
        if method == "GET" and self.path == "/ready":
            return 200, {"ready": True, "station": self.server.station}
        raise ServiceError("route_not_found", "Unknown HTTP endpoint", 404)


def serve(database, station, host="127.0.0.1", port=0):
    if station not in ("a", "b") or host != "127.0.0.1":
        raise ValueError("Use station a or b and the loopback host")
    database_path = Path(database).absolute()
    with closing(open_database(database_path)) as connection:
        initialize_schema(connection, (_STATION_SCHEMA,))
        with transaction(connection, write=True):
            connection.execute(
                "INSERT OR IGNORE INTO station_identity (singleton, station) VALUES (1, ?)",
                (station,),
            )
            identity = connection.execute("SELECT station FROM station_identity WHERE singleton = 1").fetchone()
            if identity["station"] != station:
                raise ValueError("This database belongs to the other station")
    server = LibraryServer((host, port), database_path)
    server.station = station
    server.RequestHandlerClass = StationHandler
    return server


def main():
    parser = argparse.ArgumentParser(description="Library print station")
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--station", required=True, choices=("a", "b"))
    parser.add_argument("--host", default="127.0.0.1", choices=("127.0.0.1",))
    parser.add_argument("--port", required=True, type=int)
    args = parser.parse_args()
    with serve(args.database, args.station, args.host, args.port) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
