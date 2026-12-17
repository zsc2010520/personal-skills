"""Desktop preflight. Does not access credentials, user records or the network."""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path


def check():
    report = {
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "curl": bool(shutil.which("curl.exe" if os.name == "nt" else "curl")),
    }
    errors = []
    if sys.version_info < (3, 9):
        errors.append("Python 3.9+ required")
    try:
        import sqlite3

        report["sqlite"] = sqlite3.sqlite_version
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            db = sqlite3.connect(Path(folder) / "preflight.db")
            try:
                db.execute("CREATE TABLE probe(n INTEGER)")
            finally:
                db.close()
        report["workspace_writable"] = True
    except Exception as exc:
        errors.append("SQLite/workspace: " + str(exc))
    try:
        import tkinter as tk

        report["tk"] = tk.TkVersion
        root = tk.Tk()
        root.withdraw()
        root.destroy()
        report["desktop"] = True
    except Exception as exc:
        errors.append("Tk desktop: " + str(exc))
    report["errors"] = errors
    return report


if __name__ == "__main__":
    report = check()
    print(json.dumps(report))
    sys.exit(int(bool(report["errors"])))
