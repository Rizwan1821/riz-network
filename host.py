"""Foreground static site host. Only the local terminal controls service state."""
import argparse
import hashlib
import json
import os
import re
import socket
import stat
from datetime import datetime, timezone
import threading
from contextlib import suppress
from collections import Counter
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import MappingProxyType

ADDRESS = "127.0.0.1"
MAX_BYTES = 8 * 1024 * 1024
TYPES = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8", ".png": "image/png",
    ".ico": "image/x-icon", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".woff2": "font/woff2",
}


@dataclass(frozen=True)
class Build:
    files: MappingProxyType
    size: int
    digest: str

    def summary(self):
        return {"files": len(self.files), "bytes": self.size, "sha256": self.digest}


def read_regular(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Only regular files are allowed.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags | getattr(os, "O_BINARY", 0)), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Linked or special file rejected.")
        data = stream.read(limit + 1)
        if len(data) > limit or len(data) != info.st_size:
            raise ValueError("File changed or exceeds the deployment budget.")
        return data


def stage(root):
    """Read an operator-maintained allowlist once. Requests never touch disk."""
    if root.is_symlink() or root.is_junction() or not root.is_dir():
        raise ValueError("Choose a real, dedicated build directory.")
    root = root.resolve()
    entries = json.loads(read_regular(root / "site.json", 65536).decode("utf-8"))
    if not isinstance(entries, list) or not 1 <= len(entries) <= 256 or "index.html" not in entries:
        raise ValueError("List index.html and up to 255 additional assets in site.json.")
    files, names = {}, set()
    size = 0
    digest = hashlib.sha256()
    for item in entries:
        if not isinstance(item, str) or len(item) > 192 or item.lower() in names:
            raise ValueError("Use unique portable asset names.")
        parts = item.split("/")
        path = root
        for part in parts:
            if (not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", part)
                    or part.endswith(".")
                    or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", part)):
                raise ValueError("Invalid asset name.")
            path = path / part
            if path.is_symlink() or path.is_junction():
                raise ValueError("Linked asset rejected.")
        suffix = path.suffix.lower()
        if suffix not in TYPES or not path.resolve().is_relative_to(root):
            raise ValueError("Unsupported or external asset.")
        data = read_regular(path, MAX_BYTES - size)
        if item == "index.html" and not data.strip():
            raise ValueError("Empty index.html.")
        size += len(data)
        names.add(item.lower())
        files["/" + item] = (TYPES[suffix], data)
        digest.update(item.encode("ascii") + b"\0" + hashlib.sha256(data).digest())
    return Build(MappingProxyType(files), size, digest.hexdigest())


class StaticHandler(BaseHTTPRequestHandler):
    server_version = "RIZ"
    sys_version = ""

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.respond(False)

    def do_GET(self):
        self.respond(True)

    def respond(self, body):
        host = self.headers.get_all("Host")
        if host != [f"{ADDRESS}:{self.server.server_port}"]:
            return self.send_error(403)
        route = self.path.partition("?")[0]
        build = self.server.site.current
        asset = build.files.get("/index.html" if route == "/" else route)
        if asset is None:
            return self.send_error(404)
        mime, data = asset
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                         "font-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; "
                         "worker-src 'none'; sandbox allow-scripts")
        self.end_headers()
        if body:
            self.wfile.write(data)

    def log_request(self, code="-", size="-"):
        with self.server.site.lock:
            self.server.site.results[str(code)] += 1


class LocalServer(HTTPServer):
    allow_reuse_address = os.name != "nt"
    request_queue_size = 8

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def process_request(self, request, client_address):
        with self.site.lock:
            if self.site.stopping or len(self.site.active) >= 8:
                self.site.results["rejected"] += 1
                self.close_request(request)
                return
            self.site.active.add(request)
        try:
            request.settimeout(2)
            worker = threading.Thread(target=self.handle_one, args=(request, client_address), daemon=True)
            worker.start()
        except (RuntimeError, OSError):
            with self.site.lock:
                self.site.active.discard(request)
            raise

    def handle_one(self, request, address):
        try:
            self.finish_request(request, address)
        except OSError:
            self.handle_error(request, address)
        finally:
            self.shutdown_request(request)
            with self.site.lock:
                self.site.active.discard(request)

    def handle_error(self, request, client_address):
        with self.site.lock:
            self.site.results["errors"] += 1


class Site:
    """One serial command stream. Keep a single previous snapshot for rollback."""

    def __init__(self, root, port):
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError("Use an unprivileged port from 1024 to 65535.")
        self.root, self.port = root, port
        self.current = stage(root)
        self.previous = self.server = None
        self.results, self.lock = Counter(), threading.Lock()
        self.active, self.stopping = set(), False

    def start(self):
        if self.server:
            raise ValueError("Already running.")
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            raise ValueError("Run the host as an unprivileged user.")
        server = LocalServer((ADDRESS, self.port), StaticHandler)
        self.stopping = False
        server.site = self
        self.thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        try:
            self.thread.start()
        except BaseException:
            server.server_close()
            raise
        self.server = server

    def stop(self):
        if self.server:
            with self.lock:
                self.stopping = True
                for request in self.active:
                    with suppress(OSError):
                        request.shutdown(socket.SHUT_RDWR)
            self.server.shutdown()
            self.thread.join()
            self.server.server_close()
            self.server = None

    def command(self, action):
        if action == "preview":
            return dict(stage(self.root).summary(), action=action)
        if action == "start":
            self.start()
        elif action == "stop":
            self.stop()
        elif action == "restart":
            self.stop()
            self.start()
        elif action == "deploy":
            candidate = stage(self.root)
            self.previous, self.current = self.current, candidate
        elif action == "rollback":
            if not self.previous:
                raise ValueError("No previous build.")
            self.current, self.previous = self.previous, None
        elif action != "status":
            raise ValueError("Unknown host command.")
        with self.lock:
            return dict(self.current.summary(), action=action,
                        utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        running=bool(self.server),
                        port=self.port, rollback=bool(self.previous), responses=dict(self.results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--control", action="store_true", help="Open the local command prompt")
    args = parser.parse_args()
    try:
        site = Site(args.root, args.port)
    except (ValueError, OSError, RecursionError):
        parser.error("Check the port, site.json and the listed static assets.")
    print(json.dumps(site.command("status")), flush=True)
    if not args.control:
        return
    print(f"Local site http://{ADDRESS}:{site.port}/ - stopped", flush=True)
    print("Commands: start stop restart preview deploy rollback status quit", flush=True)
    try:
        while True:
            action = input().strip()
            if action == "quit":
                break
            try:
                print(json.dumps(site.command(action)), flush=True)
            except (ValueError, OSError, RecursionError):
                print("Command failed. Check the build, port availability and current status.", flush=True)
    except (EOFError, KeyboardInterrupt):
        pass
    finally:
        site.stop()


if __name__ == "__main__":
    main()
