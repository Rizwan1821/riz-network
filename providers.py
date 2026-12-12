"""Local capability discovery and explicit read-only provider inspection."""
import argparse
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
from provider_history import history
import subprocess
import sys
import threading


class Unavailable(Exception):
    """Messages contain no provider output."""


def invoke(executable, *args):
    # A child may return credentials, configuration or identity data. Never log raw output.
    limit = 2 * 1024 * 1024
    try:
        with subprocess.Popen([executable, *args], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT if "--help" in args
                              else subprocess.DEVNULL) as proc:
            timer = threading.Timer(5, proc.kill)
            timer.start()
            try:
                raw = proc.stdout.read(limit + 1)
                if len(raw) > limit:
                    proc.kill()
                    raise Unavailable("Provider response exceeds 2 MiB.")
                if proc.wait():
                    raise Unavailable("CLI failed or timed out. Check service, configuration and access.")
                return raw.decode()
            finally:
                timer.cancel()
    except (OSError, UnicodeError):
        raise Unavailable("Cannot read local provider CLI.") from None


def payload(exe, *args):
    try:
        return json.loads(invoke(exe, *args))
    except (ValueError, RecursionError):
        raise Unavailable("Unsupported provider response.") from None


def flag(obj, key):
    return obj.get(key) if type(obj.get(key)) is bool else None


def addresses(items, network=False):
    if items is None:
        return []
    if not isinstance(items, list) or len(items) > 256:
        raise ValueError
    parser = ipaddress.ip_network if network else ipaddress.ip_address
    if any(not isinstance(v, str) or "%" in v for v in items):
        raise ValueError
    return [str(parser(v)) for v in items]


def label(value):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,254}", value) else None


def tailscale_peer(peer):
    path = "unknown"
    if flag(peer, "Active") and flag(peer, "Online"):
        if peer.get("CurAddr"):
            path = "direct"
        elif peer.get("PeerRelay"):
            path = "peer-relay"
        elif peer.get("Relay"):
            path = "DERP"
    return dict(name=label(peer.get("HostName")), addresses=addresses(peer.get("TailscaleIPs")),
                online=flag(peer, "Online"), path_hint=path,
                exit_selected=flag(peer, "ExitNode"), exit_available=flag(peer, "ExitNodeOption"),
                primary_routes=addresses(peer.get("PrimaryRoutes"), True))


def tailscale_status(exe, devices):
    info = payload(exe, "status", "--json")
    state = info["BackendState"]
    if state not in ("NoState", "InUseOtherUser", "NeedsLogin", "NeedsMachineAuth",
                     "Stopped", "Starting", "Running"):
        raise ValueError
    result = dict(backend=state, running=state == "Running")
    if not result["running"]:
        return result
    tail = info.get("CurrentTailnet") or {}
    peers = info.get("Peer")
    if not isinstance(peers, dict) or not isinstance(info.get("Self"), dict):
        raise ValueError
    entries = [tailscale_peer(peer) for peer in peers.values()]
    result.update(visible=len(entries), online=sum(p["online"] is True for p in entries),
                  magic_dns=flag(tail, "MagicDNSEnabled"), key_expired=flag(info["Self"], "Expired"))
    if devices:
        result.update(local_addresses=addresses(info.get("TailscaleIPs")),
                      dns_suffix=label(tail.get("MagicDNSSuffix")), devices=entries)
    return result


def headscale_status(exe, devices):
    nodes = payload(exe, "nodes", "list", "--output", "json")
    if not isinstance(nodes, list):
        raise ValueError
    entries = []
    for node in nodes:
        if not isinstance(node, dict) or "id" not in node:
            raise ValueError
        entries.append(dict(name=label(node.get("given_name") or node.get("givenName") or node.get("name")),
                            online=flag(node, "online"),
                            addresses=addresses(node.get("ip_addresses", node.get("ipAddresses"))),
                            approved_routes=addresses(node.get("approved_routes", node.get("approvedRoutes")), True),
                            subnet_routes=addresses(node.get("subnet_routes", node.get("subnetRoutes")), True)))
    result = dict(visible=len(entries), online=sum(p["online"] is True for p in entries))
    if devices:
        result["devices"] = entries
    return result


def standalone():
    return dict(provider="standalone", available=True, external_provider_required=False,
                local_monitoring=True, static_host=hasattr(Path, "is_junction"),
                linux_host=sys.platform == "linux", docker_cli=bool(shutil.which("docker")),
                nginx_cli=bool(shutil.which("nginx")), docker_socket=os.path.exists("/var/run/docker.sock"),
                engine_access="untested", provider_changes=False)


def report(provider, inspect=False, devices=False):
    if provider == "standalone":
        return standalone()
    if provider not in ("tailscale", "headscale"):
        raise ValueError("Unknown provider.")
    result = dict(provider=provider, available=False, inspection="blocked" if inspect else "not requested",
                  provider_changes=False, public_exposure_changes=False)
    exe = shutil.which(provider)
    if not exe:
        return dict(result, reason="CLI not installed on PATH.")
    try:
        ts = provider == "tailscale"
        version = (payload(exe, "version", "--json")["majorMinorPatch"] if ts
                   else payload(exe, "version", "--output", "json")["version"])
        match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version)
        if not match:
            raise ValueError
        major, minor, patch = map(int, match.groups())
        result["version"] = f"{major}.{minor}.{patch}"
        if (ts and (major != 1 or minor < 52 or minor > 106 or minor % 2)
                or not ts and (major, minor) != (0, 29)):
            raise Unavailable("Unverified version family. Inspect the matching CLI schema first.")
        commands = ({"status": ("status",), "serve_status": ("serve", "status"),
                     "funnel_status": ("funnel", "status")} if ts else
                    {"nodes": ("nodes", "list"), "routes": ("nodes", "list-routes"),
                     "config_check": ("configtest",), "policy_read": ("policy", "get")})
        supported = result["cli_support"] = {}
        for feature, args in commands.items():
            try:
                help_text = invoke(exe, *args, "--help")
                expected = " ".join((provider, *args))
                # A parent command may list another subcommand with a shared prefix.
                usage = re.search(r"(?m)^[ \t]*" + re.escape(expected) + r"(?=[ \t]|$)", help_text)
                options = (r"(?<![\w-])--json(?![\w-])" if ts else
                           r"(?m)(?<![\w-])--output(?![\w-]).*?(?<![\w-])json(?![\w-])")
                supported[feature] = bool(usage and re.search(options, help_text))
            except Unavailable:
                supported[feature] = False
        if not supported["status" if ts else "nodes"]:
            raise Unavailable("Required machine-readable status command unavailable.")
        result["available"] = True
        if inspect:
            result["observed"] = (tailscale_status if ts else headscale_status)(exe, devices)
            result["inspection"] = "read"
    except Unavailable as exc:
        result["reason"] = str(exc)
    except (KeyError, TypeError, ValueError, AttributeError):
        result["reason"] = "Unrecognized provider data. No access inferred."
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", nargs="?", default="standalone",
                        choices=["standalone", "tailscale", "headscale"])
    parser.add_argument("--inspect", action="store_true", help="Read authorized provider status")
    parser.add_argument("--devices", action="store_true", help="Include local device and route details")
    parser.add_argument("--audit-dir", type=Path, help="Optional private POSIX history directory")
    parser.add_argument("--history", action="store_true", help="List recorded checks without contacting a provider")
    args = parser.parse_args()
    if args.history:
        if not args.audit_dir or args.inspect or args.devices or args.provider != "standalone":
            parser.error("Use --history with --audit-dir alone")
        try:
            print(json.dumps(history(args.audit_dir), sort_keys=True))
            return 0
        except (OSError, sqlite3.Error, ValueError):
            parser.exit(2, "Cannot read private provider history.\n")
    if args.provider == "standalone" and args.inspect:
        parser.error("--inspect requires tailscale or headscale")
    if args.devices and not args.inspect:
        parser.error("--devices requires --inspect")
    result = report(args.provider, args.inspect, args.devices)
    result["at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if args.audit_dir:
        try:
            history(args.audit_dir, result)
        except (OSError, sqlite3.Error, ValueError):
            parser.exit(2, "Check finished but private audit storage failed.\n")
    print(json.dumps(result, sort_keys=True))
    return int(not result["available"] or result["inspection"] == "blocked") if args.provider != "standalone" else 0


if __name__ == "__main__":
    raise SystemExit(main())
