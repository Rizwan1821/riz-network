import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import apps


def free_port():
    with socket.socket() as conn:
        conn.bind(("127.0.0.1", 0))
        return conn.getsockname()[1]


class Handler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


@unittest.skipUnless(os.name == "posix", "Linux supervisor")
class Apps(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "manifest"
        self.image = "sha256:" + "a" * 64
        self.write()
        self.app = apps.Supervisor(self.root, free_port())
        self.addCleanup(self.app.stop)

    def write(self, **updates):
        data = dict(image=self.image, port=8080, environment={"APP_TEST": "redacted-value"})
        data.update(updates)
        self.path.write_text(json.dumps(data))
        self.path.chmod(0o600)

    def cmd(self, action):
        return self.app.command(action, self.path)

    def test_preview_no_engine_or_secret_and_strict_inputs(self):
        with patch("apps.engine") as engine:
            self.assertNotIn("redacted-value", str(self.cmd("preview")))
            self.assertNotIn("redacted-value", repr(apps.Release.read(self.path)))
            engine.assert_not_called()
        for updates in [dict(image="latest"), dict(port=80), dict(port=True), dict(args="--privileged"),
                        dict(environment={"APP_X": "a\nB=2"}), dict(environment={"PATH": "x"})]:
            self.write(**updates)
            self.assertRaises(apps.Failure, self.cmd, "preview")
        self.write()
        self.path.chmod(0o644)
        self.assertRaises(apps.Failure, self.cmd, "preview")
        self.path.unlink()
        self.assertRaises(apps.Failure, self.cmd, "preview")
        self.assertRaises(apps.Failure, self.cmd, "rollback")
        self.assertRaises(apps.Failure, apps.Supervisor, self.root, 80)

    def test_runtime_log_is_bounded_and_allowlisted(self):
        self.app.proxy.collect(io.BytesIO(b"private\n" + b"200 0.015\n" * 250), "fixture")
        rows = self.cmd("logs")
        self.assertEqual(len(rows), 200)
        self.assertEqual(rows[-1]["seconds"], 0.015)
        self.assertNotIn("private", str(rows))

    def test_engine_contract(self):
        with patch("apps.engine", side_effect=["null", "net", "cid", "", "172.18.0.2", "", ""]) as run:
            item = apps.Instance(apps.Release.read(self.path))
            item.create()
            item.remove()
            args = run.call_args_list[2].args
            for flag in ("--read-only", "--cap-drop=ALL", "--memory=256m", "--pids-limit=96",
                         "--security-opt=no-new-privileges:true", "--log-driver=none", "65532:65532"):
                self.assertIn(flag, args)
            self.assertIn("--internal", run.call_args_list[1].args)
            self.assertNotIn("redacted-value", str(args))
            self.assertEqual(run.call_args_list[2].kwargs["data"], b"APP_TEST=redacted-value\n")
            self.assertEqual(run.call_args_list[-2].args, ("rm", "-f", "cid"))
        with patch("apps.engine", return_value='{"data":{}}'):
            self.assertRaises(apps.Failure, item.create)
        for addr in ("127.0.0.1", "169.254.0.1", "8.8.8.8"):
            self.assertRaises(apps.Failure, apps.endpoint, addr, 8080)

    def test_conflict_and_partial_creation_cleanup(self):
        with socket.socket() as listener, patch("apps.engine") as engine:
            listener.bind(("127.0.0.1", self.app.port))
            listener.listen()
            self.assertRaises(OSError, self.cmd, "start")
            engine.assert_not_called()
        with patch("apps.engine", side_effect=["null", "net", apps.Failure(), apps.Failure(), "", ""]):
            self.assertRaises(apps.Failure, self.cmd, "deploy")
            self.assertTrue(self.cmd("status")["cleanup"])
            self.assertRaises(apps.Failure, self.cmd, "deploy")
            self.assertFalse(self.cmd("remove")["cleanup"])

    def test_ambiguous_cleanup_preserves_active_and_previous(self):
        item = apps.Instance(apps.Release.read(self.path), uncertain="container")
        current, previous = [apps.Instance(item.release) for _ in range(2)]
        self.app.active, self.app.previous = current, previous
        self.app.pending.append(item)
        cid = "a" * 64
        row = cid + " " + item.name
        for invalid in [cid + " wrong-name", row + "\n" + row, "short " + item.name]:
            with patch("apps.engine", return_value=invalid) as run:
                self.assertEqual(self.cmd("cleanup")["cleanup"], [item.name])
                self.assertEqual(run.call_count, 1)
                self.assertIn("label=riz.instance=" + item.name, run.call_args.args)
        with patch("apps.engine", side_effect=[row, ""]) as run:
            result = self.cmd("cleanup")
            self.assertEqual(run.call_args.args, ("rm", "-f", cid))
            self.assertEqual(result["cleanup"], [])
            self.assertEqual((result["active"], result["previous"]), (current.name, previous.name))

    def test_lost_removal_response_checks_full_identifier(self):
        item = apps.Instance(apps.Release.read(self.path), network="a" * 64)
        with patch("apps.engine", side_effect=[apps.Failure(), "b" * 64 + " " + item.name, ""]) as run:
            self.app.discard(item)
            self.assertEqual(self.cmd("cleanup")["cleanup"], [item.name])
            self.assertEqual(self.cmd("cleanup")["cleanup"], [])
            self.assertEqual(run.call_count, 3)

    def test_failed_activation_restores_previous(self):
        current = apps.Instance(apps.Release.read(self.path))
        candidate = apps.Instance(current.release)
        self.app.active = current
        with patch("apps.wait_ready"), patch.object(self.app.proxy, "validate"), patch.object(
            self.app.proxy, "start", side_effect=[apps.Failure(), None]
        ) as start:
            self.assertRaises(apps.Failure, self.app.switch, candidate)
            self.assertEqual(start.call_args.args, (current,))
            self.assertIs(self.app.active, current)
            self.assertEqual(self.cmd("logs")[-1]["event"], "restored")

    @unittest.skipUnless(shutil.which("nginx"), "local Nginx required")
    def test_real_private_proxy(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        def local(item):
            item.address = server.server_address
        with patch.object(apps.Instance, "create", local):
            first = self.cmd("start")
            self.assertTrue(first["healthy"])
            self.assertRaises(apps.Failure, self.cmd, "start")
            second = self.cmd("restart")
            self.assertEqual(second["previous"], first["active"])
            self.assertEqual(self.cmd("rollback")["active"], first["active"])
            origin = f"http://127.0.0.1:{self.app.port}"
            for headers, expected in [
                ({}, 204), ({"Host": "foreign.invalid"}, 403),
                ({"Origin": origin, "Sec-Fetch-Site": "same-origin"}, 204),
                ({"Sec-Fetch-Site": "none"}, 204),
                ({"Origin": "null"}, 403), ({"Origin": "https://foreign.invalid"}, 403),
                ({"Origin": origin + "0"}, 403), ({"Sec-Fetch-Site": "cross-site"}, 403),
                ({"Sec-Fetch-Site": "same-site"}, 403),
            ]:
                conn = HTTPConnection("127.0.0.1", self.app.port, timeout=3)
                conn.request("HEAD", "/health?private=value", headers=headers)
                response = conn.getresponse()
                self.assertEqual(response.status, expected, headers)
                self.assertEqual(response.getheader("Cross-Origin-Resource-Policy"), "same-origin")
                self.assertIn("frame-ancestors 'none'", response.getheader("Content-Security-Policy"))
                conn.close()
            self.cmd("stop")
            self.assertTrue(any(r.get("status") == 204 for r in self.cmd("logs")))
            self.assertNotIn("private", str(self.cmd("logs")))
            self.assertFalse(apps.ready(("127.0.0.1", self.app.port), self.app.port))

    @unittest.skipUnless(os.environ.get("RIZ_DOCKER_CI") == "yes", "disposable Linux Docker host needed")
    def test_container_lifecycle(self):
        names = []
        def check_response(kind):
            client = HTTPConnection("127.0.0.1", self.app.port, timeout=3)
            client.request("GET", "/health")
            reply = client.getresponse()
            self.assertEqual(reply.status, 200)
            self.assertIn(kind.encode(), reply.read())
            client.close()
        for kind in ["flask", "fastapi", "node"]:
            image = os.environ["NODE_ID" if kind == "node" else "PYTHON_ID"]
            self.write(image=image, environment={"APP_KIND": kind})
            report = self.cmd("deploy")
            self.assertTrue(report["healthy"])
            names.append(report["active"])
            check_response(kind)
            cid = self.app.active.container
            record = json.loads(apps.engine("inspect", cid))[0]
            host = record["HostConfig"]
            self.assertTrue(host["ReadonlyRootfs"] and not host["Privileged"])
            self.assertFalse(host["Binds"] or host["PortBindings"] or host["Devices"])
            self.assertEqual(record["Config"]["User"], "65532:65532")
            self.assertEqual(host["PidsLimit"], 96)
            self.assertEqual(host["Memory"], 256 * 1024**2)
            self.assertEqual(host["NanoCpus"], 500000000)
            self.assertIn("ALL", host["CapDrop"])
            self.assertEqual(host["LogConfig"]["Type"], "none")
            net = json.loads(apps.engine("network", "inspect", self.app.active.network))[0]
            self.assertTrue(net["Internal"])
            self.assertEqual(list(net["Containers"]), [cid])
        subprocess.run(["node", "tests/fixtures/browser.mjs", str(self.app.port)],
                       check=True, timeout=30)
        # Drop the response only after the real Docker daemon created the resource.
        real_engine = apps.engine
        for operation in (("network", "create"), ("create",)):
            created = []
            def lose_reply(*args, **kwargs):
                result = real_engine(*args, **kwargs)
                if args[:len(operation)] == operation:
                    created.append(args[args.index("--label") + 1].split("=", 1)[1])
                    raise apps.Failure("Simulated transport interruption")
                return result
            with patch("apps.engine", side_effect=lose_reply):
                self.assertRaises(apps.Failure, self.cmd, "deploy")
            self.assertEqual(len(created), 1)
            names.extend(created)
            self.assertEqual(self.cmd("status")["cleanup"], [])
            check_response("node")
        self.write(image=os.environ["NODE_ID"], environment={"APP_KIND": "unhealthy"})
        self.assertRaises(apps.Failure, self.cmd, "deploy")
        check_response("node")
        self.cmd("rollback")
        check_response("fastapi")
        self.cmd("restart")
        check_response("fastapi")
        self.assertFalse(self.cmd("remove")["cleanup"])
        for name in names:
            self.assertEqual(apps.engine("ps", "-aq", "--filter", "label=riz.instance=" + name), "")
            self.assertEqual(apps.engine("network", "ls", "-q", "--filter", "label=riz.instance=" + name), "")
