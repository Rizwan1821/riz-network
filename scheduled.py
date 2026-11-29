"""Run one backup and verify the full snapshot. Suitable for a user scheduler."""

import argparse
import os
from pathlib import Path

from backup import recover, snapshot


def main():
    parser = argparse.ArgumentParser()
    for flag in ("source", "repo", "key-file"):
        parser.add_argument("--" + flag, type=Path, required=True)
    a = parser.parse_args()
    os.umask(0o077)
    password = a.key_file.read_text().rstrip("\r\n")
    if a.key_file.resolve().is_relative_to(a.source.resolve()):
        parser.error("Keep the recovery secret outside the source.")
    result = snapshot(a.source, a.repo, password)
    recover(a.repo / result["name"], password)
    print(f"Verified {result['name']} ({result['files']} files)")


if __name__ == "__main__":
    main()
