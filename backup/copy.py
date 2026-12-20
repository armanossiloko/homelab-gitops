#!/usr/bin/env python3
"""Copies one app's data folder into a backup.

Usage: copy.py <source> <destination> <previous copy or ""> [rsync exclude...]

Run by `homelab backup` inside `podman unshare`, where files that belong to a
container's users can be read and keep their owner.

SQLite databases are copied with SQLite's own backup function, which is safe
while the app is writing, and then checked. They go first, so every file a
database mentions is copied after it. rsync copies the rest; files that didn't
change since the previous copy become hard links to it and take no extra space.
"""
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from urllib.parse import quote

src, dst, prev, *excludes = sys.argv[1:]
MAGIC = b"SQLite format 3\0"


def excluded(rel):
    return any(("/" + rel).startswith(e.rstrip("*")) for e in excludes)


def databases():
    for folder, _, files in os.walk(src):
        for name in files:
            path = os.path.join(folder, name)
            rel = os.path.relpath(path, src)
            if excluded(rel) or os.path.islink(path) or not os.path.isfile(path):
                continue
            try:
                with open(path, "rb") as f:
                    if f.read(16) == MAGIC:
                        yield rel
            except FileNotFoundError:
                pass  # deleted since the listing


def open_source(path):
    db = sqlite3.connect(f"file:{quote(path)}?mode=ro", uri=True, timeout=60)
    try:
        db.execute("select count(*) from sqlite_master").fetchone()
        return db
    except sqlite3.OperationalError:
        db.close()
        if os.path.exists(path + "-wal"):
            raise
    # A stopped app's database in WAL mode can't be opened read-only without
    # this; with no -wal file, nothing is using it.
    return sqlite3.connect(f"file:{quote(path)}?immutable=1", uri=True)


def copy_database(rel):
    source, target = os.path.join(src, rel), os.path.join(dst, rel)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    a, b = open_source(source), sqlite3.connect(target)
    a.backup(b)
    result = b.execute("pragma integrity_check").fetchone()[0]
    a.close()
    b.close()
    if result != "ok":
        sys.exit(f"{source}: the copy is damaged: {result}")
    info = os.stat(source)
    shutil.copystat(source, target)
    os.chown(target, info.st_uid, info.st_gid)


os.makedirs(dst)
rules = list(excludes)
for rel in databases():
    copy_database(rel)
    literal = re.sub(r"([\\*?\[])", r"\\\1", rel)
    rules += ["/" + literal + end for end in ("", "-wal", "-shm", "-journal")]

# --modify-window=-1: compare times to the nanosecond, not the second
cmd = ["rsync", "-aHX", "--numeric-ids", "--modify-window=-1", "--filter=-x! user.*"]
cmd += [f"--exclude={r}" for r in rules]
if prev:
    cmd.append(f"--link-dest={prev}")
code = subprocess.run([*cmd, src + "/", dst + "/"]).returncode
# 24: files disappeared while copying, which is normal for a running app
sys.exit(0 if code == 24 else code)
