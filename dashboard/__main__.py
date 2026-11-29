"""Serve the reviewed local evidence explorer on loopback."""

import argparse
import json
from pathlib import Path
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

from .evidence import FEATURES, Evidence, Selection


def application(evidence):
    html = Path(__file__).with_name("index.html").read_bytes()

    def serve(environ, respond):
        path = environ["PATH_INFO"]
        query = {key: values[0] for key, values in parse_qs(environ.get("QUERY_STRING", "")).items()}
        status, content_type = "200 OK", "application/json; charset=utf-8"
        try:
            if environ["REQUEST_METHOD"] != "GET":
                status, data = "405 Method Not Allowed", {"error": "Read-only service"}
            elif path == "/":
                respond(status, [("Content-Type", "text/html; charset=utf-8")])
                return [html]
            elif path == "/api/info":
                data = evidence.info()
            elif path == "/api/map":
                data = evidence.map_data(query["layer"], [int(query["start"]), int(query["end"])])
            elif path == "/api/feature":
                data = evidence.feature(query["feature"], query.get("cell"), max(0, int(query.get("offset", 0))),
                                        query.get("scenario"), query.get("budget"), query.get("strategy"))
            elif path in ("/api/cell", "/api/ask"):
                selection = Selection(query["release"], query["cell"], int(query["start"]), int(query["end"]))
                data = evidence.cell(selection) if path == "/api/cell" else evidence.answer(selection, query["question"][:500])
            else:
                status, data = "404 Not Found", {"error": "Unknown endpoint"}
        except (ValueError, KeyError) as exc:
            status, data = "400 Bad Request", {"error": str(exc)}
        respond(status, [("Content-Type", content_type), ("Cache-Control", "no-store")])
        return [json.dumps(data, allow_nan=False).encode()]

    return serve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--feature", action="append", default=[], metavar="F03=PATH")
    parser.add_argument("--allow-fixture", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        features = dict(pair.split("=", 1) for pair in args.feature)
        if set(features) - FEATURES.keys() or len(features) != len(args.feature):
            raise ValueError("Supply one directory per known feature")
        service = Evidence(args.release, features, allow_fixture=args.allow_fixture, review=args.review)
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))
    with make_server("127.0.0.1", args.port, application(service)) as server:
        print(f"Local GIS explorer at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
