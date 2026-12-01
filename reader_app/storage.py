from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from .audio import inspect_mp3
from .config import MODEL, VOICE, ReaderError
from .text import clean_text


def audio_key(text: str, voice: str) -> str:
    payload = {"version": 1, "model": MODEL, "text": text, "reference_id": voice, "format": "mp3"}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class AudioItem:
    key: str
    path: Path
    duration_ms: int
    size: int


class Library:
    def __init__(self, home: Path, limit_mb=512):
        self.directory = home / "data" / "audio-cache"
        self.directory.mkdir(parents=True, exist_ok=True)
        if not self.directory.resolve().is_relative_to(home.resolve()):
            raise ReaderError("缓存目录不能链接到项目目录外。")
        (home / "data" / "desktop").mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(home / "data" / "desktop" / "library.sqlite3")
        self.db.executescript("""
          PRAGMA journal_mode=WAL;
          CREATE TABLE IF NOT EXISTS audio(key TEXT PRIMARY KEY,size INTEGER,duration INTEGER,checksum TEXT,accessed REAL);
          CREATE TABLE IF NOT EXISTS progress(document TEXT PRIMARY KEY,segment INTEGER,position INTEGER,completed INTEGER,updated REAL);
        """)
        self.limit_mb = limit_mb
        self.protected: set[str] = set()

    def get(self, key: str) -> AudioItem | None:
        row = self.db.execute("SELECT size,duration,checksum FROM audio WHERE key=?", (key,)).fetchone()
        if not row: return None
        file = self.directory / (key + ".mp3")
        try:
            data = file.read_bytes()
            if len(data) != row[0] or hashlib.sha256(data).hexdigest() != row[2]: raise ValueError()
        except (OSError, ValueError):
            self.db.execute("DELETE FROM audio WHERE key=?", (key,)); self.db.commit()
            try: file.unlink(missing_ok=True)
            except OSError: pass
            return None
        self.db.execute("UPDATE audio SET accessed=? WHERE key=?", (time.time(), key)); self.db.commit()
        return AudioItem(key, file, row[1], row[0])

    def put(self, key: str, data: bytes) -> AudioItem:
        if len(key) != 64 or any(c not in "0123456789abcdef" for c in key): raise ReaderError("缓存键无效。")
        info = inspect_mp3(data)
        file = self.directory / (key + ".mp3")
        temporary = file.with_suffix(".part")
        temporary.write_bytes(data); temporary.replace(file)
        self.db.execute("INSERT OR REPLACE INTO audio VALUES(?,?,?,?,?)", (key, len(data), info["duration_ms"], hashlib.sha256(data).hexdigest(), time.time()))
        self.db.commit()
        return AudioItem(key, file, info["duration_ms"], len(data))

    def stats(self) -> dict:
        count, size = self.db.execute("SELECT COUNT(*),COALESCE(SUM(size),0) FROM audio").fetchone()
        return {"count": count, "bytes": size, "limit_mb": self.limit_mb, "directory": str(self.directory)}

    def cached_duration(self, key: str) -> int | None:
        row = self.db.execute("SELECT size,duration FROM audio WHERE key=?",(key,)).fetchone()
        if not row: return None
        try:
            return row[1] if (self.directory/(key+".mp3")).stat().st_size == row[0] else None
        except OSError: return None

    def prune(self, clear=False) -> int:
        total = self.stats()["bytes"]; removed = 0
        for key, size in self.db.execute("SELECT key,size FROM audio ORDER BY accessed").fetchall():
            if not clear and total <= self.limit_mb * 1024 * 1024: break
            if key in self.protected: continue
            try: (self.directory / (key + ".mp3")).unlink(missing_ok=True)
            except OSError: continue
            self.db.execute("DELETE FROM audio WHERE key=?", (key,)); total -= size; removed += 1
        self.db.commit()
        if clear:
            # Remove interrupted writes/orphaned audio too, restricted to our
            # exact hash-based filenames inside the already-validated cache.
            indexed={row[0] for row in self.db.execute("SELECT key FROM audio")}
            for file in self.directory.iterdir():
                if file.suffix not in {".mp3",".part"} or len(file.stem)!=64 or any(c not in "0123456789abcdef" for c in file.stem): continue
                if file.stem in self.protected: continue
                if file.suffix==".mp3" and file.stem in indexed: continue
                try: file.unlink(); removed+=1
                except OSError: pass
        return removed

    def save_progress(self, document: str, segment: int, position: int, completed=False):
        self.db.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?)", (document, segment, position, int(completed), time.time())); self.db.commit()

    def load_progress(self, document: str):
        return self.db.execute("SELECT segment,position,completed FROM progress WHERE document=?", (document,)).fetchone()

    def seed(self, home: Path):
        try:
            report = json.loads((home / "reports" / "stage1-result.json").read_text(encoding="utf-8"))
            if report.get("request", {}).get("model_header") != MODEL or report["request"].get("reference_id") != VOICE: return
            data = (home / "test-luoli-mengmei.mp3").read_bytes()
            if hashlib.sha256(data).hexdigest() != report["audio"]["sha256"]: return
            text = clean_text((home / "test-text.txt").read_text(encoding="utf-8-sig"))
            key = audio_key(text, VOICE)
            if not self.get(key): self.put(key, data)
        except (OSError, ValueError, KeyError, ReaderError): pass

    def close(self):
        self.db.close()
