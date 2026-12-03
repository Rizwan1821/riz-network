"""Observe explicitly configured services and rehearse recovery in a fresh directory."""

import json
import os
import re
import shutil
import socket
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from backup import recover, snapshot
from localapp import database, serve, text, timestamp


def configure(parser):
    parser.add_argument("--source", type=Path, help="Small directory to back up")
    parser.add_argument(
        "--inventory", type=Path, help="Operator-maintained JSON service definitions"
    )
    parser.add_argument(
        "--key-file", type=Path, help="Privately protected backup passphrase file"
    )
    parser.add_argument(
        "--container-state",
        type=Path,
        help="Read-only JSON observations from your container inventory",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=0,
        help="Automatically probe every 15–3600 seconds; zero uses manual probes",
    )


def container_observations(path):
    if path is None:
        return []
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Container state must be a regular JSON file under 64 KiB.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or len(data) > 100:
        raise ValueError("Use up to 100 container observations.")
    result = []
    for item in data:
        at = datetime.fromisoformat(
            text(item["at"], "Observation timestamp", 40).replace("Z", "+00:00")
        )
        if not at.tzinfo:
            raise ValueError("Container timestamps require a UTC offset.")
        age = (datetime.now(timezone.utc) - at).total_seconds()
        name = text(item["name"], "Container name", 80)
        status = text(item["state"], "Container state", 30)
        result.append(
            {
                "name": name,
                "state": status,
                "at": at.isoformat(),
                "stale": not 0 <= age <= 300,
            }
        )
    return result


def telemetry(folder):
    disk = shutil.disk_usage(folder)
    mem = {}
    if Path("/proc/meminfo").is_file():
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            if k in ("MemAvailable", "MemTotal"):
                mem[k] = int(v.split()[0]) * 1024
    return {
        "disk_free": disk.free,
        "disk_total": disk.total,
        "memory_free": mem.get("MemAvailable"),
        "memory_total": mem.get("MemTotal"),
        "load1": round(os.getloadavg()[0], 2) if hasattr(os, "getloadavg") else None,
        "cores": os.cpu_count(),
    }


class Network:
    roles = ("operator",)

    def __init__(self, folder, args):
        self.folder = folder
        self.db = folder / "operations.sqlite"
        self.repo = folder / "snapshots"
        self.source = args.source
        self.password = (
            args.key_file.read_text().rstrip("\r\n") if args.key_file else ""
        )
        self.interval = getattr(args, "interval", 0)
        if self.interval and not 15 <= self.interval <= 3600:
            raise ValueError("Use an interval of 15–3600 seconds.")
        self.stopped = threading.Event()
        self.container_state = getattr(args, "container_state", None)
        if (
            self.source
            and args.key_file
            and args.key_file.resolve().is_relative_to(self.source.resolve())
        ):
            raise ValueError("Keep the recovery secret outside the source.")
        if args.demo:
            if args.source or args.key_file:
                raise ValueError(
                    "Use personal mode for your own source and recovery secret."
                )
            self.source = self.source or folder / "sample-config"
            self.source.mkdir(parents=True, exist_ok=True)
            fixture = self.source / "service.conf"
            if not args.source and not fixture.exists():
                fixture.write_text("mode=training\n", encoding="utf-8")
            self.password = self.password or "Public demo recovery passphrase"
        data = (
            json.loads(args.inventory.read_text())
            if args.inventory
            else (
                [
                    {"name": "Local web service", "port": 8000},
                    {"name": "Local metrics", "port": 9100},
                ]
                if args.demo
                else []
            )
        )
        if not isinstance(data, list) or len(data) > 24:
            raise ValueError("Use up to 24 local services.")
        self.services = {}
        for item in data:
            name = text(item["name"], "Service name", 64)
            port = int(item["port"])
            if name in self.services or not 1 <= port <= 65535:
                raise ValueError("Invalid or duplicate service.")
            self.services[name] = port
        with database(self.db) as db:
            db.executescript("""CREATE TABLE IF NOT EXISTS probe(id INTEGER PRIMARY KEY,service TEXT,at TEXT,up INTEGER,ms REAL);
            CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY,at TEXT,item TEXT,note TEXT);
            CREATE TABLE IF NOT EXISTS paused(name TEXT PRIMARY KEY);""")

    def start(self):
        if self.interval:

            def poll():
                while not self.stopped.wait(self.interval):
                    try:
                        self.action("operator", "probe", {})
                    except OSError:
                        continue

            threading.Thread(target=poll, name="local-probes", daemon=True).start()

    def stop(self):
        self.stopped.set()

    def action(self, actor, op, b):
        with database(self.db) as db:
            if op == "state":
                paused = {r[0] for r in db.execute("SELECT name FROM paused")}
                services = []
                for name, port in self.services.items():
                    rows = [
                        dict(r)
                        for r in db.execute(
                            "SELECT at,up,ms FROM probe WHERE service=? ORDER BY id DESC LIMIT 100",
                            (name,),
                        )
                    ]
                    services.append(
                        dict(
                            name=name,
                            port=port,
                            paused=name in paused,
                            last=rows[0] if rows else None,
                            count=len(rows),
                            samples=rows,
                            uptime=round(
                                100 * sum(r["up"] for r in rows) / len(rows), 1
                            )
                            if rows
                            else None,
                        )
                    )
                return {
                    "role": actor,
                    "metrics": telemetry(self.folder),
                    "services": services,
                    "containers": container_observations(self.container_state),
                    "ready": bool(self.source and self.password),
                    "snapshots": [
                        p.name
                        for p in sorted(
                            self.repo.glob("*.rzb"),
                            key=lambda p: p.stat().st_mtime,
                            reverse=True,
                        )
                    ],
                    "log": [
                        dict(r)
                        for r in db.execute(
                            "SELECT at,item,note FROM history ORDER BY id DESC LIMIT 100"
                        )
                    ],
                }
            if op == "probe":
                for name, port in self.services.items():
                    if db.execute(
                        "SELECT 1 FROM paused WHERE name=?", (name,)
                    ).fetchone():
                        continue
                    start = time.monotonic()
                    try:
                        with socket.create_connection(
                            ("127.0.0.1", port), timeout=0.35
                        ):
                            up = 1
                    except OSError:
                        up = 0
                    db.execute(
                        "INSERT INTO probe(service,at,up,ms) VALUES(?,?,?,?)",
                        (
                            name,
                            timestamp(),
                            up,
                            round((time.monotonic() - start) * 1000, 2),
                        ),
                    )
                    db.execute(
                        "DELETE FROM probe WHERE service=? AND id NOT IN(SELECT id FROM probe WHERE service=? ORDER BY id DESC LIMIT 100)",
                        (name, name),
                    )
                return {"ok": True}
            if op in ("toggle", "release"):
                name = b.get("name")
                if name not in self.services:
                    raise ValueError("Service must exist in the local inventory.")
                if op == "toggle":
                    if db.execute("DELETE FROM paused WHERE name=?", (name,)).rowcount:
                        note = "Monitoring resumed"
                    else:
                        db.execute("INSERT INTO paused VALUES(?)", (name,))
                        note = "Monitoring paused"
                else:
                    note = "Deployment record: " + text(b["note"], "Release", 180)
            elif op in ("backup", "verify", "restore"):
                if not self.source or not self.password:
                    raise ValueError("Configure a source and passphrase file.")
                if op == "backup":
                    result = snapshot(self.source, self.repo, self.password)
                    name = result["name"]
                else:
                    name = b.get("name", "")
                    if not re.fullmatch(r"[0-9a-f]{32}\.rzb", name):
                        raise ValueError("Choose a listed snapshot.")
                    destination = None
                    if op == "restore":
                        dest = self.folder / "restored"
                        dest.mkdir(exist_ok=True)
                        destination = dest / Path(name).stem
                        if destination.exists():
                            raise ValueError(
                                "This snapshot already has a restored copy."
                            )
                    result = recover(self.repo / name, self.password, destination)
                note = f"{op}: {result['files']} files, {result['bytes']} bytes"
            else:
                raise ValueError("Unknown operation.")
            db.execute(
                "INSERT INTO history(at,item,note) VALUES(?,?,?)",
                (timestamp(), name, note),
            )
            return {"name": name, "note": note}


def probe_report():
    """Check only the configured loopback endpoints using the normal store."""
    import argparse

    parser = argparse.ArgumentParser(prog="run.py probe")
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True,
                        help="New or existing personal data directory")
    parser.add_argument("--json", action="store_true", help="Write the report as JSON")
    args = parser.parse_args()
    args.demo = False
    args.source = args.key_file = None
    try:
        from localapp import location

        folder = location("riz-network", args.data, args.demo)
        network = Network(folder, args)
        network.action("operator", "probe", {})
        services = network.action("operator", "state", {})["services"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"Probe configuration or storage error: {error}\n")

    if args.json:
        print(json.dumps(services, indent=2))
    else:
        print("STATE         LOOPBACK ENDPOINT     LAST CONNECT     SERVICE")
        for service in services:
            last = service["last"]
            state = "paused" if service["paused"] else "open" if last["up"] else "closed"
            elapsed = "—" if service["paused"] else f"{last['ms']:.2f} ms"
            endpoint = f"127.0.0.1:{service['port']}"
            print(f"{state:<13} {endpoint:<21} {elapsed:<16} {service['name']!r}")
        if not services:
            print("No configured services.")
    return int(any(not s["paused"] and not s["last"]["up"] for s in services))


if __name__ == "__main__":
    import sys

    if sys.argv[1:2] == ["probe"]:
        del sys.argv[1]
        sys.exit(probe_report())
    serve(Network, "riz-network", configure)
