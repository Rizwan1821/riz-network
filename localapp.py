"""Small, loopback-only HTTP transport for one trusted desktop."""

import argparse
import base64
import binascii
import hmac
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import threading
from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

MAX_BODY = 9 * 1024 * 1024
STATIC = Path(__file__).resolve().parent / "web"


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def text(value, label="Text", limit=200, required=True):
    if (
        not isinstance(value, str)
        or len(value) > limit
        or (required and not value.strip())
        or "\x00" in value
    ):
        raise ValueError(f"{label} must be text up to {limit} characters.")
    return value.strip()


def choice(value, options):
    if value not in options:
        raise ValueError("Choose an available option.")
    return value


def iso_day(value):
    return date.fromisoformat(text(value, "Date", 10)).isoformat()


def decode_file(value, max_bytes=5_000_000):
    try:
        out = base64.b64decode(value, validate=True)
    except (TypeError, ValueError, binascii.Error) as error:
        raise ValueError("Invalid file encoding.") from error
    if not 0 < len(out) <= max_bytes:
        raise ValueError("The file is empty or exceeds the size limit.")
    return out


def require(actor, *roles):
    if actor not in roles:
        raise PermissionError("This action requires a different role.")


@contextmanager
def database(path):
    with closing(sqlite3.connect(path, timeout=8)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA secure_delete = ON")
        with db:
            yield db


def location(name, data, demo):
    os.umask(0o077)
    folder = data or Path.home() / ".local" / "share" / name / (
        "demo" if demo else "personal"
    )
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker = folder / "mode.txt"
    mode = name + ("/demo" if demo else "/personal")
    try:
        with marker.open("x", encoding="utf-8") as stream:
            stream.write(mode)
    except FileExistsError:
        if marker.read_text(encoding="utf-8") != mode:
            raise ValueError("Pick a separate data folder for this mode and product.")
    return folder


def serve(product_class, name, configure=None):
    parser = argparse.ArgumentParser(description=name)
    parser.add_argument("--data", type=Path, help="Private application data folder")
    parser.add_argument(
        "--demo", action="store_true", help="Use synthetic demo records"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Local port (default: automatically assigned)",
    )
    if configure:
        configure(parser)
    args = parser.parse_args()
    try:
        folder = location(name, args.data, args.demo)
        product = product_class(folder, args)
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")
    roles = {secrets.token_urlsafe(32): role for role in product.roles}
    lock = threading.RLock()

    class Handler(BaseHTTPRequestHandler):
        server_version = "LocalWorkbench"

        def log_message(self, *unused):
            pass

        def reply(self, status, body, mime="application/json"):
            if mime == "application/json":
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header(
                "Content-Type",
                mime + ("; charset=utf-8" if mime.startswith("text/") else ""),
            )
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host") != address:
                return self.reply(403, {"error": "Invalid host."})
            path = urlsplit(self.path).path
            if path not in {"/", "/app.js", "/client.js", "/style.css", "/icon.svg"}:
                return self.reply(404, {"error": "Unknown page."})
            file = STATIC / ("index.html" if path == "/" else path[1:])
            if not file.is_file():
                return self.reply(404, {"error": "Missing asset."})
            self.reply(
                200,
                file.read_bytes(),
                mimetypes.guess_type(file)[0] or "application/octet-stream",
            )

        def do_POST(self):
            origin = self.headers.get("Origin")
            if self.headers.get("Host") != address or (
                origin and origin != "http://" + address
            ):
                return self.reply(403, {"error": "Invalid origin."})
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "Send JSON."})
            if not re.fullmatch(r"/api/[a-z][a-z0-9_-]{0,40}", self.path):
                return self.reply(404, {"error": "Unknown operation."})
            token = self.headers.get("X-Session", "")
            role = next(
                (
                    r
                    for key, r in roles.items()
                    if hmac.compare_digest(key.encode(), token.encode())
                ),
                None,
            )
            if role is None:
                return self.reply(
                    403, {"error": "Open the complete link printed in the terminal."}
                )
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 1 <= size <= MAX_BODY:
                    return self.reply(413, {"error": "Request exceeds size limit."})
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError("Expected a JSON object.")
                with lock:
                    result = product.action(role, self.path[5:], body)
                    if self.path == "/api/state":
                        result["mode"] = "demo" if args.demo else "personal"
                self.reply(200, result)
            except PermissionError as error:
                self.reply(403, {"error": str(error)})
            except (
                ValueError,
                KeyError,
                TypeError,
                OverflowError,
                sqlite3.IntegrityError,
            ) as error:
                self.reply(400, {"error": str(error)[:220]})
            except Exception:
                self.reply(
                    500,
                    {
                        "error": "Local operation failed. Check storage or system dependencies."
                    },
                )

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    address = "127.0.0.1:" + str(server.server_port)
    for token, role in roles.items():
        print(f"{role}: http://{address}/#session={token}", flush=True)
    try:
        if hasattr(product, "start"):
            product.start()
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if hasattr(product, "stop"):
            product.stop()
        server.server_close()
