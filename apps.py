"""Private application supervisor. Terminal only, Linux Docker Engine and Nginx."""
import argparse
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time

from health import http_status


class Failure(Exception):
    """Safe to display. Never include engine output or application input."""


@dataclass(frozen=True)
class Release:
    image: str
    port: int
    environment: bytes = field(repr=False)

    @classmethod
    def read(cls, path):
        if path.is_symlink() or not path.is_file():
            raise Failure("Use an owner-only regular manifest.")
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            meta = os.fstat(f.fileno())
            if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1
                    or meta.st_uid != os.getuid() or meta.st_mode & 0o077):
                raise Failure("Protect the manifest with mode 0600 and a single link.")
            raw = f.read(16385)
        if len(raw) > 16384:
            raise Failure("Manifest exceeds 16 KiB.")
        try:
            obj = json.loads(raw)
            if not isinstance(obj, dict) or set(obj) - {"image", "port", "environment"}:
                raise ValueError
            image, port = obj["image"], obj["port"]
            if not re.fullmatch(r"sha256:[a-f0-9]{64}", image) or type(port) is not int or not 1024 <= port <= 65535:
                raise ValueError
            env = obj.get("environment", {})
            if not isinstance(env, dict) or len(env) > 32:
                raise ValueError
            for name, value in env.items():
                if not re.fullmatch(r"APP_[A-Z0-9_]{1,48}", name) or not re.fullmatch(r"[ -~]{1,1024}", value):
                    raise ValueError
            return cls(image, port, "".join(f"{k}={v}\n" for k, v in env.items()).encode())
        except (KeyError, ValueError, TypeError, RecursionError):
            raise Failure("Invalid image ID, application port or environment.") from None


class Journal:
    def __init__(self):
        self.lock = threading.Lock()
        self.entries = deque(maxlen=200)

    def record(self, event, revision, code=None, duration=None):
        row = dict(at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   event=event, revision=revision)
        if code is not None:
            row.update(status=code, seconds=duration)
        with self.lock:
            self.entries.append(row)

    def snapshot(self):
        with self.lock:
            return list(self.entries)


def engine(*args, data=None):
    try:
        result = subprocess.run(
            ["docker", "--host", "unix:///var/run/docker.sock", *args],
            input=data or b"", stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=20, check=True, env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent"},
        )
        return result.stdout.decode().strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise Failure("Local Docker operation failed. Check the daemon and application image.") from None


def endpoint(ip, port):
    addr = ipaddress.IPv4Address(ip)
    if not addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_unspecified:
        raise Failure("Expected a private application bridge.")
    return str(addr), port


@dataclass
class Instance:
    release: Release
    address: tuple = ()
    name: str = field(default_factory=lambda: "rizapp-" + secrets.token_hex(12))
    network: str = ""
    container: str = ""
    uncertain: str = ""

    def resolve_pending(self):
        # Docker can finish a request after its CLI connection is lost.
        if not self.uncertain:
            return
        network = self.uncertain == "network"
        command = ("network", "ls") if network else ("ps", "-a")
        template = "{{.ID}} {{.Name}}" if network else "{{.ID}} {{.Names}}"
        rows = engine(*command, "--no-trunc", "--filter", "label=riz.instance=" + self.name,
                      "--format", template)
        identifier = ""
        if rows:
            match = re.fullmatch(r"([a-f0-9]{64}) " + re.escape(self.name), rows)
            if not match:
                raise Failure("Ambiguous resource inventory. Review the instance label.")
            identifier = match[1]
        known = getattr(self, self.uncertain)
        if identifier and known and known != identifier:
            raise Failure("Resource identity changed. Review the instance label.")
        setattr(self, self.uncertain, identifier)
        self.uncertain = ""

    def create(self):
        image = self.release.image
        if engine("image", "inspect", "--format", "{{json .Config.Volumes}}", image) not in ("null", "{}"):
            raise Failure("Images declaring volumes are unsupported.")
        self.uncertain = "network"
        self.network = engine("network", "create", "--internal", "--label", "riz.instance=" + self.name, self.name)
        self.uncertain = "container"
        self.container = engine(
            "create", "--pull=never", "--name", self.name, "--label", "riz.instance=" + self.name,
            "--network", self.name, "--restart=no", "--read-only", "--cap-drop=ALL",
            "--user", "65532:65532", "--security-opt=no-new-privileges:true", "--no-healthcheck",
            "--memory=256m", "--memory-swap=256m", "--cpus=0.5", "--pids-limit=96",
            "--ulimit", "nofile=512:512", "--ulimit", "core=0", "--log-driver=none",
            "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=16m,mode=1777",
            "--env-file", "/dev/stdin", image, data=self.release.environment,
        )
        self.uncertain = ""
        engine("start", self.container)
        ip = engine("inspect", "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", self.container)
        self.address = endpoint(ip, self.release.port)

    def remove(self):
        self.resolve_pending()
        if self.container:
            self.uncertain = "container"
            engine("rm", "-f", self.container)
            self.container = ""
            self.uncertain = ""
        if self.network:
            self.uncertain = "network"
            engine("network", "rm", self.network)
            self.network = ""
            self.uncertain = ""


def ready(address, port):
    try:
        with socket.create_connection(address, timeout=0.45) as conn:
            status = http_status(conn, f"127.0.0.1:{port}", "/health", time.monotonic() + 0.8)
            return status is not None and 200 <= status < 300
    except OSError:
        return False


def wait_ready(address, port, seconds=8):
    deadline = time.monotonic() + seconds
    while not ready(address, port):
        if time.monotonic() >= deadline:
            raise Failure("Application failed its HEAD /health check.")
        time.sleep(0.15)


def configuration(port, address):
    ip, upstream = address
    return f"""daemon off;
master_process off;
pid nginx.pid;
error_log stderr crit;
events {{ worker_connections 128; }}
http {{
  client_body_temp_path bodies;
  proxy_temp_path responses;
  fastcgi_temp_path fastcgi;
  uwsgi_temp_path uwsgi;
  scgi_temp_path scgi;
  log_format limited '$status $request_time';
  access_log /dev/stdout limited;
  client_max_body_size 2m;
  client_header_timeout 5s;
  client_body_timeout 10s;
  keepalive_timeout 5s;
  map $http_origin $origin_allowed {{
    default 0;
    "" 1;
    "http://127.0.0.1:{port}" 1;
  }}
  map $http_sec_fetch_site $site_allowed {{
    default 0;
    "" 1;
    none 1;
    same-origin 1;
  }}
  server {{
    listen 127.0.0.1:{port};
    if ($http_host != "127.0.0.1:{port}") {{ return 403; }}
    if ($origin_allowed = 0) {{ return 403; }}
    if ($site_allowed = 0) {{ return 403; }}
    add_header Cross-Origin-Resource-Policy same-origin always;
    add_header Content-Security-Policy "frame-ancestors 'none'" always;
    location / {{
      proxy_pass http://{ip}:{upstream};
      proxy_set_header Host $http_host;
      proxy_set_header X-Forwarded-For $remote_addr;
      proxy_set_header X-Forwarded-Host $http_host;
      proxy_set_header X-Forwarded-Proto http;
      proxy_set_header Forwarded "";
      proxy_ignore_headers X-Accel-Redirect;
      proxy_connect_timeout 1s;
      proxy_read_timeout 15s;
      proxy_max_temp_file_size 0;
    }}
  }}
}}
"""


class Proxy:
    def __init__(self, folder, port, journal):
        self.folder, self.port, self.journal = folder, port, journal
        self.args = ["nginx", "-e", "stderr", "-p", str(folder) + "/", "-c", "site.conf"]
        self.process = None

    def validate(self, app):
        (self.folder / "site.conf").write_text(configuration(self.port, app.address))
        result = subprocess.run(self.args + ["-t"], timeout=5, capture_output=True)
        if result.returncode:
            raise Failure("Nginx configuration check failed.")

    def collect(self, stream, revision):
        with stream:
            for line in stream:
                match = re.fullmatch(rb"([1-5][0-9]{2}) ([0-9]{1,10}\.[0-9]{3})\n", line)
                if match:
                    self.journal.record("request", revision, int(match[1]), float(match[2]))

    def start(self, app):
        self.process = subprocess.Popen(self.args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        stdin=subprocess.DEVNULL)
        self.reader = threading.Thread(target=self.collect, args=(self.process.stdout, app.name), daemon=True)
        self.reader.start()
        wait_ready(("127.0.0.1", self.port), self.port, 3)
        if self.process.poll() is not None:
            raise Failure("Proxy failed to start.")

    def stop(self):
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)
            self.reader.join(timeout=1)
            self.process = None


class Supervisor:
    def __init__(self, folder, port):
        if not 1024 <= port <= 65535:
            raise Failure("Choose an unprivileged port.")
        self.port = port
        self.log = Journal()
        self.proxy = Proxy(folder, port, self.log)
        self.active = self.previous = None
        self.pending = []

    def switch(self, app):
        wait_ready(app.address, self.port)
        self.proxy.validate(app)
        old = self.active
        self.proxy.stop()
        try:
            self.proxy.start(app)
        except Exception:
            self.proxy.stop()
            if old:
                self.proxy.validate(old)
                self.proxy.start(old)
                self.log.record("restored", old.name)
            raise
        self.active, self.previous = app, old

    def discard(self, app):
        if app:
            try:
                app.remove()
            except Failure:
                self.pending.append(app)
                self.log.record("cleanup-pending", app.name)

    def deploy(self, release):
        if self.pending:
            raise Failure("Retry cleanup before deploying.")
        if not self.active:
            with socket.socket() as test:
                test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                test.bind(("127.0.0.1", self.port))
        candidate = Instance(release)
        stale = self.previous
        try:
            candidate.create()
            self.switch(candidate)
        except BaseException:
            self.log.record("failed", candidate.name)
            self.discard(candidate)
            raise
        self.log.record("deployed", candidate.name)
        self.discard(stale)

    def retry_cleanup(self):
        pending, self.pending = self.pending, []
        for item in pending:
            self.discard(item)

    def stop(self):
        self.proxy.stop()
        self.retry_cleanup()
        for item in [self.active, self.previous]:
            if item:
                self.log.record("stop", item.name)
                self.discard(item)
        self.active = self.previous = None

    def command(self, action, path):
        if action == "preview":
            release = Release.read(path)
            return dict(image=release.image, port=self.port, upstream_port=release.port,
                        environment_entries=release.environment.count(b"\n"), bind="127.0.0.1")
        if action == "logs":
            return self.log.snapshot()
        if action in ("deploy", "start"):
            if action == "start" and self.active:
                raise Failure("A release is already active.")
            self.deploy(Release.read(path))
        elif action == "restart" and self.active:
            self.deploy(self.active.release)
        elif action == "rollback" and self.previous:
            self.switch(self.previous)
            self.log.record("rollback", self.active.name)
        elif action == "cleanup":
            self.retry_cleanup()
        elif action in ("stop", "remove"):
            self.stop()
        elif action != "status":
            raise Failure("Command unavailable in this state.")
        return dict(active=self.active.name if self.active else None,
                    previous=self.previous.name if self.previous else None,
                    cleanup=[item.name for item in self.pending],
                    healthy=bool(self.active and self.proxy.process and self.proxy.process.poll() is None
                                 and ready(("127.0.0.1", self.port), self.port)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--control", action="store_true")
    args = parser.parse_args()
    if sys.platform != "linux" or os.getuid() == 0:
        parser.error("Use an unprivileged Linux application operator account.")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="riz-app-") as folder:
        service = Supervisor(Path(folder), args.port)
        try:
            print(json.dumps(service.command("preview", args.manifest)), flush=True)
            if not args.control:
                return
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
            print("preview start deploy restart rollback status logs cleanup stop remove quit", flush=True)
            for line in sys.stdin:
                action = line.strip()
                if action == "quit":
                    break
                try:
                    print(json.dumps(service.command(action, args.manifest)), flush=True)
                except Failure as exc:
                    print(str(exc), flush=True)
                except (OSError, ValueError, subprocess.SubprocessError):
                    print("Operation failed. Check the port, manifest and local dependencies.", flush=True)
        except KeyboardInterrupt:
            pass
        finally:
            service.stop()
            if service.pending:
                print("Cleanup pending for", [i.name for i in service.pending], file=sys.stderr)
                raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (Failure, OSError):
        raise SystemExit("Cannot open the application manifest or listener.")
