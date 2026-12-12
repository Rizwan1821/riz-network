"""Operator-defined checks for one IPv4 loopback address. No URL or proxy input."""
import re
import socket
import ssl
import time
from dataclasses import dataclass

from localapp import text

LOOPBACK = "127.0.0.1"
HEADER_LIMIT = 8192


@dataclass(frozen=True)
class Check:
    kind: str = "tcp"
    path: str = "/"
    alert_after: int = 1
    warn_days: int = 14

    def history_key(self, name, port):
        # Preserve the original TCP history. NUL is forbidden in operator names.
        if self.kind == "tcp":
            return name
        return f"{name}\0{self.kind}:{port}{self.path}"


def definition(item):
    if not isinstance(item, dict) or set(item) - {
        "name", "port", "check", "path", "alert_after", "warn_days"
    }:
        raise ValueError("Expected a named local service with supported check options.")
    name = text(item.get("name"), "Service name", 64)
    port = item.get("port")
    if isinstance(port, str) and re.fullmatch(r"[0-9]{1,5}", port):
        port = int(port)
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Use an integer port between 1 and 65535.")
    check = Check(item.get("check", "tcp"), item.get("path", "/"),
                  item.get("alert_after", 1), item.get("warn_days", 14))
    if check.kind not in ("tcp", "http", "https"):
        raise ValueError("Choose tcp, http or https.")
    if (not isinstance(check.path, str) or len(check.path) > 192
            or not re.fullmatch(r"/[A-Za-z0-9_./-]*", check.path)
            or any(part in (".", "..") for part in check.path.split("/"))
            or "//" in check.path or (check.kind == "tcp" and "path" in item)):
        raise ValueError("Use a simple local HTTP path without a query or fragment.")
    if type(check.alert_after) is not int or not 1 <= check.alert_after <= 100:
        raise ValueError("Use a failure threshold between 1 and 100.")
    if (type(check.warn_days) is not int or not 0 <= check.warn_days <= 365
            or ("warn_days" in item and check.kind != "https")):
        raise ValueError("Certificate warnings require HTTPS and 0 to 365 days.")
    return name, port, check


def http_status(stream, host, path, deadline):
    def remaining():
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError
        stream.settimeout(left)

    remaining()
    stream.sendall(f"HEAD {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode("ascii"))
    data = bytearray()
    while len(data) < HEADER_LIMIT:
        remaining()
        chunk = stream.recv(min(1024, HEADER_LIMIT - len(data)))
        if not chunk:
            break
        data.extend(chunk)
        if b"\r\n\r\n" in data:
            first = data.split(b"\r\n", 1)[0]
            match = re.fullmatch(rb"HTTP/1\.[01] ([1-5][0-9]{2})(?: [^\r\n]*)?", first)
            return int(match[1]) if match else None
    return None


def measure(port, check):
    expires = None
    try:
        context = ssl.create_default_context() if check.kind == "https" else None
        with socket.create_connection((LOOPBACK, port), timeout=0.35) as connection:
            if check.kind == "tcp":
                return True, "connected", None
            if context:
                # Connection establishment and certificate verification have separate budgets.
                connection.settimeout(3.0)
                with context.wrap_socket(connection, server_hostname="localhost") as stream:
                    expires = int(ssl.cert_time_to_seconds(stream.getpeercert()["notAfter"]))
                    code = http_status(stream, f"localhost:{port}", check.path, time.monotonic() + 1)
            else:
                code = http_status(connection, f"{LOOPBACK}:{port}", check.path, time.monotonic() + 1)
        if code is None:
            return False, "invalid response", expires
        return 200 <= code < 300, f"HTTP {code}", expires
    except ssl.SSLCertVerificationError:
        return False, "untrusted or invalid certificate", None
    except ssl.SSLError:
        return False, "TLS error", None
    except TimeoutError:
        return False, "timeout", expires
    except OSError:
        return False, "connection error", expires
