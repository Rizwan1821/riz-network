"""Check one operator-supplied hostname against its expected address set."""
import argparse
import ipaddress
import json
import queue
import re
import socket
import threading
import time


def hostname(value):
    name = value.removesuffix(".")
    if not 1 <= len(name) <= 253 or any(
        not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
        for label in name.split(".")
    ):
        raise argparse.ArgumentTypeError("Supply one ASCII hostname, without a scheme or port.")
    if not re.search("[A-Za-z]", name.split(".")[-1]):
        raise argparse.ArgumentTypeError("Supply a hostname, not a numeric address.")
    return value.lower()


def address(value):
    if "%" in value:
        raise argparse.ArgumentTypeError("Scoped addresses are unsupported.")
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        raise argparse.ArgumentTypeError("Supply an IPv4 or IPv6 address.") from None


def resolve(name, expected, timeout=3):
    """One CLI lookup. No HTTP, TCP connection, follow-up lookup or persistent worker."""
    results = queue.Queue(maxsize=1)
    start = time.monotonic()

    def lookup():
        try:
            entries = socket.getaddrinfo(name, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
            found = {str(ipaddress.ip_address(item[4][0])) for item in entries}
            results.put((found, "match" if found == expected else "mismatch"))
        except (OSError, ValueError):
            results.put((set(), "unresolved"))

    # getaddrinfo has no portable timeout argument. Only this one-shot process owns the thread.
    threading.Thread(target=lookup, daemon=True).start()
    try:
        actual, status = results.get(timeout=timeout)
    except queue.Empty:
        actual, status = set(), "timeout"
    report = dict(name=name, status=status, expected=sorted(expected),
                  observed=sorted(actual), ms=round(1000 * (time.monotonic() - start), 2))
    if status == "mismatch":
        report.update(missing=sorted(expected - actual), unexpected=sorted(actual - expected))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", type=hostname)
    parser.add_argument("--expect", action="append", type=address, required=True,
                        help="Repeat for each expected IPv4 and IPv6 address")
    args = parser.parse_args(argv)
    if len(args.expect) > 32:
        parser.error("Supply at most 32 addresses.")
    result = resolve(args.name, set(args.expect))
    print(json.dumps(result, sort_keys=True))
    return int(result["status"] != "match")


if __name__ == "__main__":
    raise SystemExit(main())
