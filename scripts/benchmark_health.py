"""Time complete local inventory checks and writes to a disposable SQLite store."""
import json
import platform
import statistics
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run import Network


class Ready(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


def main():
    with tempfile.TemporaryDirectory() as folder, HTTPServer(("127.0.0.1", 0), Ready) as server:
        inventory = Path(folder) / "checks.json"
        items = [dict(name=f"route-{n}", port=server.server_port, check="http", path=f"/ready/{n}")
                 for n in range(24)]
        inventory.write_text(json.dumps(items))
        app = Network(Path(folder), SimpleNamespace(inventory=inventory, source=None,
                                                   key_file=None, demo=False))
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            samples = []
            for _ in range(20):
                start = time.perf_counter()
                app.action("operator", "probe", {})
                samples.append(1000 * (time.perf_counter() - start))
            states = app.action("operator", "state", {})["services"]
            if len(states) != 24 or any(s["count"] != 20 or s["uptime"] != 100 for s in states):
                raise RuntimeError("Incomplete benchmark")
            print(json.dumps(dict(python=platform.python_version(), platform=platform.system(),
                                  batches=20, routes=24, median_batch_ms=round(statistics.median(samples), 3),
                                  max_batch_ms=round(max(samples), 3), database_bytes=app.db.stat().st_size)))
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
