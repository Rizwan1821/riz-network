"""Small private event history, deliberately independent of provider output."""
import os
from pathlib import Path
import sqlite3
import stat

LIMIT = 200


def history(directory, result=None):
    """Record one CLI outcome or list previous checks, newest first."""
    if os.name != "posix":
        raise ValueError("A POSIX private directory is required.")
    folder = Path(directory)
    info = folder.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o077):
        raise ValueError("Use an owner-only directory.")
    path = folder / "provider-checks.sqlite3"
    if result is not None:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            pass
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o077 or info.st_nlink != 1):
        raise ValueError("Unsafe audit file.")
    db = sqlite3.connect(path, timeout=3)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        if result is not None:
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE IF NOT EXISTS checks(
                    id INTEGER PRIMARY KEY, at TEXT NOT NULL, provider TEXT NOT NULL,
                    available INTEGER NOT NULL, inspection TEXT NOT NULL)""")
                db.execute("INSERT INTO checks(at, provider, available, inspection) VALUES (?, ?, ?, ?)",
                           (result["at"], result["provider"], int(result["available"]),
                            result.get("inspection", "not requested")))
                db.execute("DELETE FROM checks WHERE id <= (SELECT max(id) FROM checks) - ?", (LIMIT,))
        else:
            rows = db.execute("SELECT at, provider, available, inspection FROM checks ORDER BY id DESC LIMIT ?",
                              (LIMIT,))
            return [dict(row) for row in rows]
    finally:
        db.close()
