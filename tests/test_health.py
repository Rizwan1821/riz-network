import io
import json
import socket
import ssl
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from health import Check, definition, http_status, measure
from localapp import database
from run import Network, probe_report


class Handler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.server.requests.append(self.path)
        self.send_response(self.server.code)
        self.send_header("Location", "/must-not-follow")
        self.send_header("Set-Cookie", "unrecorded=private-test")
        self.end_headers()

    def log_message(self, *args):
        pass


class Health(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.inventory = self.root / "inventory.json"
        self.args = SimpleNamespace(source=None, key_file=None, inventory=self.inventory, demo=False)

    def serve(self, context=None):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        if context:
            server.socket = context.wrap_socket(server.socket, server_side=True)
        server.requests, server.code = [], 204
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.item = dict(name="service", port=server.server_port, check="http", path="/ready")
        return server

    def app(self, **options):
        self.inventory.write_text(json.dumps([dict(self.item, **options)]))
        return Network(self.root, self.args)

    def sample(self, app):
        app.action("operator", "probe", {})
        return app.action("operator", "state", {})["services"][0]

    def test_http_redirect_failure_pause_and_recovery(self):
        server = self.serve()
        app = self.app(alert_after=2)
        self.assertEqual(self.sample(app)["last"]["result"], "HTTP 204")
        server.code = 302
        first = self.sample(app)
        self.assertFalse(first["last"]["up"])
        self.assertFalse(first["alerts"])
        server.code = 503
        down = self.sample(app)
        self.assertEqual(down["alerts"], ["2 consecutive failed checks"])
        self.assertEqual(down["last"]["result"], "HTTP 503")
        self.assertNotIn("private-test", json.dumps(down))
        for paused in (True, False):
            app.action("operator", "toggle", {"name": "service"})
            if paused:
                state = self.sample(app)
                self.assertFalse(state["alerts"])
                self.assertEqual(state["count"], 3)
        server.code = 200
        self.assertEqual(self.sample(app)["alerts"], [])
        self.assertEqual(server.requests, ["/ready"] * 4)
        self.assertEqual(self.sample(self.app(path="/another"))["count"], 1)
        self.assertEqual(self.sample(app)["count"], 5)

    def test_https_trust_expiry_and_failure(self):
        now = datetime.now(timezone.utc)
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .serial_number(x509.random_serial_number()).public_key(key.public_key())
                .not_valid_before(now - timedelta(hours=1)).not_valid_after(now + timedelta(days=4))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False)
                .sign(key, hashes.SHA256()))
        pem = self.root / "fixture.pem"
        pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_context.load_cert_chain(pem)
        server = self.serve(server_context)
        app = self.app(check="https", warn_days=5)
        self.assertEqual(self.sample(app)["last"]["result"], "untrusted or invalid certificate")
        self.assertFalse(server.requests)
        trusted = ssl.create_default_context(cadata=cert.public_bytes(serialization.Encoding.PEM).decode())
        with patch("health.ssl.create_default_context", return_value=trusted):
            state = self.sample(app)
            self.assertEqual(state["last"]["up"], 1)
            self.assertEqual(state["last"]["expires"], int(cert.not_valid_after_utc.timestamp()))
            self.assertEqual(state["alerts"], ["TLS certificate renewal due"])
            self.assertFalse(self.sample(self.app(check="https", warn_days=1))["alerts"])

    def test_handshake_has_a_separate_deadline_and_validates_localhost(self):
        with patch("health.socket.create_connection") as connect, patch("health.ssl.create_default_context") as factory:
            connection = connect.return_value.__enter__.return_value
            def verify(sock, server_hostname):
                self.assertIs(sock, connection)
                self.assertEqual(server_hostname, "localhost")
                sock.settimeout.assert_called_once_with(3.0)
                raise ssl.SSLCertVerificationError()
            factory.return_value.wrap_socket.side_effect = verify
            self.assertEqual(measure(8443, Check("https")), (False, "untrusted or invalid certificate", None))
            connect.assert_called_once_with(("127.0.0.1", 8443), timeout=0.35)

    def test_invalid_configuration_before_network_access(self):
        base = dict(name="test", port=9000, check="http")
        bad = [dict(path=p) for p in ["https://example.test", "//host", "/../a", "/x?key", "/a%2fb",
                                      "/x\r\nNew: header", "/x#y", None]]
        bad += [dict(host="example.test"), dict(port=True), dict(port=1.2), dict(port=0),
                dict(check="ftp"), dict(check="tcp", path="/"), dict(alert_after=False),
                dict(alert_after=101), dict(warn_days=1), dict(check="https", warn_days=-1)]
        with patch("socket.create_connection") as connect:
            for change in bad:
                with self.subTest(change=change), self.assertRaises(ValueError):
                    definition(dict(base, **change))
            for data in [[base, base], [base] * 25, [None], "x" * 65537]:
                self.inventory.write_text(json.dumps(data))
                self.assertRaises(ValueError, Network, self.root, self.args)
            connect.assert_not_called()
        self.assertEqual(definition(dict(base, port="9000"))[1], 9000)

    def test_bounded_response_and_errors(self):
        stream = Mock()
        for chunks in [[b"HTTP/1.1 204 OK\r\n", b""], [b"x" * 1024] * 8,
                       [b"wrong 204\r\n\r\n"]]:
            stream.recv.side_effect = chunks
            self.assertIsNone(http_status(stream, "localhost", "/", time.monotonic() + 1))
        self.assertRaises(TimeoutError, http_status, stream, "localhost", "/", time.monotonic() - 1)
        for exc, result in [(TimeoutError(), "timeout"), (ssl.SSLError(), "TLS error"),
                            (ConnectionRefusedError(), "connection error")]:
            with patch("socket.create_connection", side_effect=exc):
                self.assertEqual(measure(1, Check("http")), (False, result, None))
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            self.assertFalse(measure(unused.getsockname()[1], Check())[0])

    def test_upgrade_retention_and_atomic_rollback(self):
        self.serve()
        with database(self.root / "operations.sqlite") as db:
            db.execute("CREATE TABLE probe(id INTEGER PRIMARY KEY,service TEXT,at TEXT,up INTEGER,ms REAL)")
            db.execute("INSERT INTO probe VALUES(1,'service','old',1,3)")
        self.inventory.write_text(json.dumps([{"name":"service","port":self.item["port"]}]))
        tcp = Network(self.root, self.args)
        self.assertEqual(self.sample(tcp)["samples"][1]["at"], "old")
        app = self.app()
        with patch("run.measure", return_value=(True, "HTTP 200", None)):
            with database(app.db) as db:
                for _ in range(110):
                    app.record_probes(db)
                self.assertEqual(db.execute("SELECT count(*) FROM probe_detail").fetchone()[0], 101)
                self.assertEqual(app.service_history(db)[0]["count"], 100)
        self.assertEqual(self.sample(tcp)["count"], 3)
        app.services["second"] = self.item["port"]
        with patch("run.measure", side_effect=[(True, "HTTP 204", None), RuntimeError()]):
            self.assertRaises(RuntimeError, app.action, "operator", "probe", {})
        with database(app.db) as db:
            self.assertEqual(app.service_history(db)[0]["last"]["result"], "HTTP 200")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_terminal_reporting_and_storage(self):
        server = self.serve()
        server.code = 503
        self.app()
        cmd = ["probe", "--inventory", str(self.inventory), "--data", str(self.root)]
        for flags in [[], ["--json"]]:
            with patch.object(sys, "argv", cmd + flags), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(probe_report(), 1)
                self.assertIn("HTTP 503", output.getvalue())
                self.assertIn("failed check", output.getvalue())
