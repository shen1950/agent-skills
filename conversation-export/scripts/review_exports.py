"""Maintain a local, report-only inventory of default conversation exports."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
from contextlib import closing

CONFIG = Path(__file__).resolve().parents[1] / "review.local.json"
DAYS = 30


def project():
    if CONFIG.is_file():
        return Path(json.loads(CONFIG.read_text(encoding="utf-8-sig"))["project"])
    return None


def plain(path):
    """Check each component before descending. No UNC, symlinks or junctions."""
    if not path.is_absolute() or ".." in path.parts or path.drive.startswith("\\\\"):
        return False
    for p in [*reversed(path.parents), path]:
        info = os.lstat(p)
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            return False
    return True


def metadata(folder):
    if folder.parent.name != "conversation-export" or folder.parent.parent.name != "output":
        return None
    manifest = folder / "manifest.json"
    if not plain(manifest) or not manifest.is_file():
        return None
    raw = manifest.read_bytes()
    m = json.loads(raw)
    if not isinstance(m, dict) or m.get("tool") != "conversation-export":
        return None
    if not isinstance(m.get("options"), dict) or m["options"].get("out"):
        return None
    if not isinstance(m.get("files"), list) or not any(
        isinstance(f, dict) and f.get("path") == "conversation.md" for f in m["files"]
    ):
        return None
    date = datetime.fromisoformat(m["exported_at"]).astimezone()
    return m, date, hashlib.sha256(raw).hexdigest()


def register(folder):
    base = project()
    if base is None:
        return False
    folder = Path(os.path.abspath(folder))
    data = metadata(folder)
    if not data:
        return False
    with closing(sqlite3.connect(base / "state" / "exports.sqlite", timeout=5)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS exports(folder TEXT PRIMARY KEY, digest TEXT)")
        db.execute("INSERT OR IGNORE INTO exports VALUES (?, ?)", (str(folder), data[2]))
        db.commit()
    return True


def verified_size(folder, m):
    # Check actual names against the manifest. Never open a path supplied by the manifest.
    expected = {x["path"]: x for x in m["files"]}
    total = (folder / "manifest.json").stat().st_size
    pending = [folder]
    while pending:
        parent = pending.pop()
        for p in parent.iterdir():
            if not plain(p) or p.name == ".keep":
                return None
            if p.is_dir():
                pending.append(p)
                continue
            if p == folder / "manifest.json":
                continue
            spec = expected.pop(p.relative_to(folder).as_posix(), None)
            if not spec or not p.is_file() or p.stat().st_size != spec["bytes"]:
                return None
            h = hashlib.sha256()
            with p.open("rb") as stream:
                for buf in iter(lambda: stream.read(1 << 20), b""):
                    h.update(buf)
            if h.hexdigest() != spec["sha256"]:
                return None
            total += spec["bytes"]
    return None if expected else total


def report(now=None):
    now = now or datetime.now().astimezone()
    base = project()
    db_path = base / "state" / "exports.sqlite"
    records = []
    if db_path.is_file():
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
            records = db.execute("SELECT folder,digest FROM exports ORDER BY folder").fetchall()
    old = []
    recent = skipped = 0
    for name, digest in records:
        folder = Path(name)
        try:
            data = metadata(folder)
            if not data or digest != data[2] or (folder / ".keep").exists():
                skipped += 1
                continue
            m, date, _ = data
            if now - date <= timedelta(days=DAYS):
                recent += 1
                continue
            size = verified_size(folder, m)
            if size is None:
                skipped += 1
                continue
            old.append((date, name, size))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            skipped += 1
    lines = [
        "# 超过 30 天的对话导出副本",
        "",
        f"检查时间 {now:%Y-%m-%d %H:%M:%S %z}。本任务只列出副本，所有文件均保留。",
        "",
        f"超过 30 天且校验通过的文件夹有 {len(old)} 个，共 {sum(x[2] for x in old)/1048576:.2f} MiB。",
        f"另有 {recent} 个未超过 30 天，{skipped} 个已标记保留、已变动或无法核验。",
        "",
    ]
    if not old:
        lines.append("本次没有需要列出的副本。")
    for date, name, size in sorted(old):
        lines.append(f"- {date:%Y-%m-%d %H:%M}，{size/1048576:.2f} MiB，{name}")
    target = base / "output" / "过期导出清单.md"
    temp = target.with_suffix(".tmp")
    with temp.open("x", encoding="utf8") as f:
        f.write("\n".join(lines) + "\n")
    temp.replace(target)
    return len(old)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="仅列出导出超过 30 天的未变动副本")
    parser.add_argument("--include-existing", type=Path, help="登记指定工作区已有的默认导出")
    args = parser.parse_args()
    if args.include_existing:
        root = args.include_existing.absolute() / "output" / "conversation-export"
        if plain(root):
            for child in root.iterdir():
                if plain(child) and child.is_dir() and (child / "manifest.json").is_file():
                    register(child)
    report()
