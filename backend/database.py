"""Short-lived connections, UTC timestamps and parameterized SQLite queries."""
import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def text_hash(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text).strip().casefold()
    return hashlib.sha256(normalized.encode()).hexdigest()


class Database:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self):
        with sqlite3.connect(self.path, timeout=10) as conn:
            conn.row_factory = sqlite3.Row
            yield conn

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, raw_hash TEXT NOT NULL,
                    source_name TEXT NOT NULL, raw_text TEXT NOT NULL,
                    summary TEXT NOT NULL, event_type TEXT NOT NULL
                      CHECK(event_type IN ('air_alert','movement','explosion','infrastructure','info')),
                    severity TEXT NOT NULL CHECK(severity IN ('high','medium','low')),
                    location_name TEXT, region_name TEXT,
                    lat REAL, lon REAL, mgrs_coords TEXT,
                    source_url TEXT, published_at TEXT,
                    created_at TEXT NOT NULL, is_demo INTEGER NOT NULL DEFAULT 0,
                    geocode_status TEXT NOT NULL DEFAULT 'unresolved',
                    UNIQUE(raw_hash, is_demo)
                );
                CREATE INDEX IF NOT EXISTS events_time ON events(is_demo, published_at, created_at);
                CREATE TABLE IF NOT EXISTS processed (
                    raw_hash TEXT PRIMARY KEY, processed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS geocache (
                    query TEXT PRIMARY KEY, result TEXT, cached_at TEXT NOT NULL
                );
            """)

    def seen(self, raw_text: str) -> bool:
        digest = text_hash(raw_text)
        with self.connect() as conn:
            return bool(conn.execute("SELECT 1 FROM processed WHERE raw_hash=?", (digest,)).fetchone()
                        or conn.execute("SELECT 1 FROM events WHERE raw_hash=? AND is_demo=0", (digest,)).fetchone())

    def mark_processed(self, raw_text: str):
        with self.connect() as conn:
            conn.execute("INSERT OR IGNORE INTO processed VALUES (?,?)", (text_hash(raw_text), utcnow()))

    def save(self, event: dict) -> bool:
        fields = ["source_name", "raw_text", "summary", "event_type", "severity",
                  "location_name", "region_name", "lat", "lon", "mgrs_coords", "source_url",
                  "published_at", "created_at", "is_demo", "geocode_status"]
        values = dict(event)
        values.setdefault("created_at", utcnow())
        values.setdefault("is_demo", 0)
        values.setdefault("geocode_status", "unresolved")
        with self.connect() as conn:
            cursor = conn.execute(
                f"INSERT OR IGNORE INTO events (raw_hash,{','.join(fields)}) VALUES ({','.join('?' for _ in range(len(fields)+1))})",
                [text_hash(values["raw_text"])] + [values.get(f) for f in fields],
            )
            return cursor.rowcount == 1

    def events(self, mode="live", event_type=None, severity=None, hours=24, search="", limit=500):
        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
        clauses, params = ["is_demo=?", "COALESCE(published_at,created_at)>=?"], [int(mode == "demo"), since]
        if event_type:
            clauses.append("event_type=?")
            params.append(event_type)
        if severity:
            clauses.append("severity=?")
            params.append(severity)
        if search:
            clauses.append("(instr(lower(summary),lower(?))>0 OR instr(lower(COALESCE(location_name,'')),lower(?))>0)")
            params.extend([search, search])
        with self.connect() as conn:
            return [dict(r) for r in conn.execute(
                f"SELECT * FROM events WHERE {' AND '.join(clauses)} ORDER BY COALESCE(published_at,created_at) DESC,id DESC LIMIT ?",
                params + [limit],
            )]

    def cached_geocode(self, query: str):
        with self.connect() as conn:
            row = conn.execute("SELECT result,cached_at FROM geocache WHERE query=?", (query,)).fetchone()
        if not row:
            return False, None
        # Negative results expire after a day; positive ones after 30 days.
        age = datetime.now(timezone.utc) - datetime.fromisoformat(row["cached_at"])
        if age > timedelta(days=30 if row["result"] else 1):
            return False, None
        return True, json.loads(row["result"]) if row["result"] else None

    def cache_geocode(self, query: str, result: dict | None):
        with self.connect() as conn:
            conn.execute("INSERT OR REPLACE INTO geocache VALUES (?,?,?)",
                         (query, json.dumps(result) if result else None, utcnow()))
