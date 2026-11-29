"""Bounded encrypted snapshots for a small, trusted directory."""

import base64
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import uuid
from pathlib import Path, PurePosixPath

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"RIZBACK1"
MAX_BYTES = 12_000_000
MAX_FILES = 500


def key(password, salt):
    if len(password) < 12:
        raise ValueError("Use a backup passphrase of at least twelve characters.")
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=268435456, dklen=32
    )


def relative(name):
    if not isinstance(name, str) or "\\" in name or ":" in name or len(name) > 320:
        raise ValueError("Invalid archive path.")
    parts = name.split("/")
    if any(
        p in ("", ".", "..")
        or p.endswith((" ", "."))
        or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", p)
        for p in parts
    ):
        raise ValueError("Unsafe archive path.")
    return PurePosixPath(*parts)


def snapshot(source, repo, password):
    if source.is_symlink() or not source.is_dir():
        raise ValueError("Choose a regular source directory.")
    source = source.resolve()
    repo = repo.resolve()
    if repo.is_relative_to(source) or source.is_relative_to(repo):
        raise ValueError("Separate the backup repository and source.")
    files = {}
    total = 0
    for parent, dirs, names in os.walk(
        source, followlinks=False, onerror=lambda error: _raise(error)
    ):
        if any((Path(parent) / d).is_symlink() for d in dirs):
            raise ValueError("Source contains a directory link.")
        for name in sorted(names):
            p = Path(parent) / name
            if p.is_symlink() or not p.is_file():
                raise ValueError("Source contains a link or special file.")
            rel = str(relative(p.relative_to(source).as_posix()))
            if len(files) >= MAX_FILES or p.stat().st_size + total > MAX_BYTES:
                raise ValueError("Source exceeds the snapshot budget.")
            fd = os.open(
                p,
                os.O_RDONLY
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0),
            )
            with os.fdopen(fd, "rb") as f:
                if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                    raise ValueError("Expected a regular file.")
                raw = f.read(MAX_BYTES - total + 1)
            total += len(raw)
            if total > MAX_BYTES:
                raise ValueError("Source grew past the snapshot limit.")
            files[rel] = {
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": base64.b64encode(raw).decode(),
            }
    salt = os.urandom(16)
    nonce = os.urandom(12)
    encrypted = AESGCM(key(password, salt)).encrypt(
        nonce, json.dumps(files).encode(), MAGIC
    )
    repo.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + ".rzb"
    with tempfile.NamedTemporaryFile(dir=repo, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(MAGIC + salt + nonce + encrypted)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, repo / name)
    finally:
        tmp.unlink(missing_ok=True)
    return {"name": name, "files": len(files), "bytes": total}


def _raise(error):
    raise error


def recover(path, password, destination=None):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 20_000_000:
        raise ValueError("Invalid snapshot file.")
    blob = path.read_bytes()
    if blob[:8] != MAGIC or len(blob) < 52:
        raise ValueError("Unrecognized snapshot.")
    try:
        plain = AESGCM(key(password, blob[8:24])).decrypt(blob[24:36], blob[36:], MAGIC)
        files = json.loads(plain)
    except (InvalidTag, ValueError) as error:
        raise ValueError("Snapshot verification failed.") from error
    if not isinstance(files, dict) or len(files) > MAX_FILES:
        raise ValueError("Invalid manifest.")
    decoded = {}
    total = 0
    for name, entry in files.items():
        relative(name)
        raw = base64.b64decode(entry["bytes"], validate=True)
        total += len(raw)
        if total > MAX_BYTES or hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError("File integrity check failed.")
        decoded[name] = raw
    if destination is not None:
        # Reserve an entirely new directory. Roll back this directory if any write fails.
        destination.mkdir(mode=0o700, parents=False, exist_ok=False)
        try:
            for name, raw in decoded.items():
                target = destination / relative(name)
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with target.open("xb") as out:
                    out.write(raw)
                if (
                    hashlib.sha256(target.read_bytes()).hexdigest()
                    != files[name]["sha256"]
                ):
                    raise ValueError("Restored file verification failed.")
        except BaseException:
            shutil.rmtree(destination)
            raise
    return {"files": len(files), "bytes": total}
