import contextlib
import io
import json
import sys
import unittest
from unittest.mock import patch

import providers as p


class Providers(unittest.TestCase):
    def check(self, provider, data, devices=False, inspect=True, version=None):
        calls = []

        def call(exe, *args):
            calls.append(args)
            if args[0] == "version":
                return json.dumps(version or {"majorMinorPatch": "1.106.5", "version": "v0.29.8"})
            if args[-1] == "--help":
                return " ".join([provider, *args[:-1]]) + " --json --output json"
            return json.dumps(data)

        with patch("providers.shutil.which", return_value="/bin/stub"), patch("providers.invoke", call):
            result = p.report(provider, inspect, devices)
        self.assertNotIn("omitted", json.dumps(result))
        return result, calls

    def test_standalone_and_missing_program(self):
        with patch("providers.shutil.which", return_value=None), patch("providers.invoke") as invoke:
            self.assertTrue(p.report("standalone")["available"])
            self.assertFalse(p.report("tailscale")["available"])
            invoke.assert_not_called()
        self.assertRaises(ValueError, p.report, "other")

    def test_no_live_reads_without_request_or_compatible_version(self):
        for provider in ["headscale", "tailscale"]:
            result, calls = self.check(provider, {}, inspect=False)
            self.assertTrue(result["available"])
            self.assertTrue(all(a[-1] == "--help" for a in calls[1:]))
            self.assertEqual("funnel_status" in result["cli_support"], provider == "tailscale")
            result, calls = self.check(provider, {}, version={"version": "0.31.0", "majorMinorPatch": "2.0.0"})
            self.assertFalse(result["available"])
            self.assertEqual(len(calls), 1)

    def test_tailscale_status(self):
        data = {"BackendState": "Running", "CurrentTailnet": {"MagicDNSEnabled": True},
                "Self": {"Expired": False}, "AuthURL": "omitted", "Peer": {}}
        for i, key in enumerate(["CurAddr", "PeerRelay", "Relay", "Relay"]):
            data["Peer"][str(i)] = {"Online": True, "Active": i < 3, key: "omitted",
                                    "HostName": "desktop", "TailscaleIPs": ["100.64.0.1"],
                                    "PrimaryRoutes": ["192.168.5.0/24"], "ExitNodeOption": True}
        result, calls = self.check("tailscale", data, devices=True)
        self.assertEqual(calls[-1], ("status", "--json"))
        self.assertTrue(result["observed"]["magic_dns"])
        self.assertEqual([row["path_hint"] for row in result["observed"]["devices"]],
                         ["direct", "peer-relay", "DERP", "unknown"])
        self.assertNotIn("desktop", str(self.check("tailscale", data)[0]))
        result, _ = self.check("tailscale", {"BackendState": "NeedsLogin", "AuthURL": "omitted"})
        self.assertFalse(result["observed"]["running"])

    def test_headscale_whitelist(self):
        nodes = [{"id": 1, "given_name": "phone", "online": True, "ip_addresses": ["100.64.0.4"],
                  "pre_auth_key": "omitted", "approved_routes": ["10.0.0.0/24"]}]
        result, calls = self.check("headscale", nodes, devices=True)
        self.assertEqual(calls[-1], ("nodes", "list", "--output", "json"))
        row = result["observed"]["devices"][0]
        self.assertEqual(row["approved_routes"], ["10.0.0.0/24"])
        self.assertNotIn("path_hint", row)
        result, _ = self.check("headscale", nodes)
        self.assertEqual(result["observed"], {"visible": 1, "online": 1})

    def test_unrecognized_output_and_denied_calls(self):
        for provider, data in [("headscale", {}), ("headscale", [{}]),
                               ("tailscale", {"BackendState":"Running"}), ("tailscale", {"BackendState":"unknown"})]:
            result, _ = self.check(provider, data)
            self.assertEqual(result["inspection"], "blocked")
            self.assertNotIn("observed", result)
        for invalid in ["address", ["fe80::1%eth0"], ["invalid"]]:
            self.assertRaises(ValueError, p.addresses, invalid)
        with patch("providers.shutil.which", return_value="/bin/stub"), patch(
            "providers.invoke", side_effect=['{"version":"0.29.8"}'] + [p.Unavailable("no access")] * 4
        ):
            self.assertFalse(p.report("headscale")["available"])

    def test_subprocess_limits_and_cli(self):
        self.assertEqual(p.payload(sys.executable, "-c", "print('[]')"), [])
        for command in ("print('not JSON')", "print('x'*2100000)", "raise SystemExit(1)"):
            self.assertRaises(p.Unavailable, p.payload, sys.executable, "-c", command)
        self.assertRaises(p.Unavailable, p.invoke, "/no/such/program")
        with patch.object(sys, "argv", ["providers.py"]), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(p.main(), 0)
            self.assertEqual(json.loads(out.getvalue())["provider"], "standalone")

    def test_unsupported_command_does_not_read_inventory(self):
        with patch("providers.shutil.which", return_value=None):
            self.assertEqual(p.report("tailscale", True)["inspection"], "blocked")
        for provider, version, help_text in [
            ("headscale", '{"version":"v0.29.8"}', "headscale nodes list-routes [flags]\n--output json"),
            ("tailscale", '{"majorMinorPatch":"1.106.5"}', "tailscale status [--json-line]"),
        ]:
            with patch("providers.shutil.which", return_value="/bin/stub"), patch(
                "providers.invoke", side_effect=[version] + [help_text] * 4
            ) as invoke:
                report = p.report(provider, True)
                self.assertFalse(report["available"])
                self.assertEqual(report["inspection"], "blocked")
                self.assertTrue(all(c.args[-1] == "--help" for c in invoke.call_args_list[1:]))

    @unittest.skipUnless(sys.platform.startswith("linux"), "POSIX history storage")
    def test_history_is_minimized_bounded_and_private(self):
        from pathlib import Path
        import tempfile
        import provider_history
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            with patch.object(provider_history, "LIMIT", 3):
                for i in range(5):
                    p.history(directory, dict(at=str(i), provider="headscale", available=True,
                                              inspection="blocked", observed={"name": "hidden-device"},
                                              reason="hidden-reason"))
                rows = p.history(directory)
                self.assertEqual([r["at"] for r in rows], ["4", "3", "2"])
                path = directory / "provider-checks.sqlite3"
                self.assertNotIn(b"hidden", path.read_bytes())
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                alias = directory / "alias"
                alias.hardlink_to(path)
                self.assertRaises(ValueError, p.history, directory)
                alias.unlink()
                directory.chmod(0o755)
                self.assertRaises(ValueError, p.history, directory)

    @unittest.skipUnless(sys.platform.startswith("linux"), "POSIX history storage")
    def test_history_cli_does_not_probe(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as out:
            argv = ["providers.py", "--audit-dir", folder]
            with patch.object(sys, "argv", argv + ["headscale", "--inspect"]), patch(
                "providers.shutil.which", return_value=None
            ):
                self.assertEqual(p.main(), 1)
            with patch.object(sys, "argv", argv + ["--history"]), patch("providers.report") as probe:
                self.assertEqual(p.main(), 0)
                probe.assert_not_called()
                self.assertEqual(json.loads(out.getvalue().splitlines()[-1])[0]["inspection"], "blocked")
