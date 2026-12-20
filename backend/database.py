"""Short-lived connections, UTC timestamps and parameterized SQLite queries."""
import hashlib
import json
import secrets
import time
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

        self.migrate_v2()

    def migrate_v2(self):
        """Additive and idempotent: preserve IDs, legacy types and existing records."""
        columns = {
            "category": "TEXT NOT NULL DEFAULT 'monitoring'",
            "source_confidence": "TEXT NOT NULL DEFAULT 'approximate'",
            "source_note": "TEXT NOT NULL DEFAULT 'Незалежна перевірка відсутня.'",
            "geo_accuracy": "TEXT NOT NULL DEFAULT 'approximate'",
            "coordinate_resolution_m": "REAL", "coordinate_format": "TEXT",
        }
        with self.connect() as conn:
            existing = {r['name'] for r in conn.execute('PRAGMA table_info(events)')}
            for name, declaration in columns.items():
                if name not in existing:
                    conn.execute(f'ALTER TABLE events ADD COLUMN {name} {declaration}')
            conn.execute("UPDATE events SET category=CASE event_type WHEN 'movement' THEN 'transport' WHEN 'infrastructure' THEN 'infrastructure' WHEN 'air_alert' THEN 'emergency' WHEN 'explosion' THEN 'emergency' ELSE 'monitoring' END WHERE category='monitoring' AND event_type!='info'")
            conn.execute("""CREATE TABLE IF NOT EXISTS ingest_previews (
                token_hash TEXT PRIMARY KEY, mode TEXT NOT NULL, payload TEXT NOT NULL,
                expires_at REAL NOT NULL, event_id INTEGER REFERENCES events(id))""")

    def preview(self, mode, event):
        token = secrets.token_urlsafe(32)
        with self.connect() as conn:
            conn.execute('DELETE FROM ingest_previews WHERE expires_at < ?', (time.time(),))
            if conn.execute('SELECT COUNT(*) FROM ingest_previews').fetchone()[0] >= 200:
                raise ValueError('Забагато попередніх переглядів. Спробуйте через 15 хвилин.')
            conn.execute('INSERT INTO ingest_previews VALUES (?,?,?,?,NULL)',
                         (hashlib.sha256(token.encode()).hexdigest(), mode, json.dumps(event, ensure_ascii=False), time.time()+900))
        return token

    def confirm_preview(self, token, mode):
        with self.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            draft = conn.execute('SELECT * FROM ingest_previews WHERE token_hash=? AND mode=?', (hashlib.sha256(token.encode()).hexdigest(),mode)).fetchone()
            if not draft or draft['expires_at'] < time.time():
                raise ValueError('Preview відсутній або минуло 15 хвилин. Повторіть аналіз.')
            if draft['event_id']:
                row = conn.execute('SELECT * FROM events WHERE id=?', (draft['event_id'],)).fetchone()
                return dict(row), False
            event = json.loads(draft['payload'])
            event.setdefault('created_at', utcnow())
            names = list(event)
            cursor = conn.execute(f"INSERT OR IGNORE INTO events (raw_hash,{','.join(names)}) VALUES ({','.join('?' for _ in range(len(names)+1))})", [text_hash(event['raw_text'])]+list(event.values()))
            row = conn.execute('SELECT * FROM events WHERE raw_hash=? AND is_demo=?', (text_hash(event['raw_text']),int(mode=='demo'))).fetchone()
            conn.execute('UPDATE ingest_previews SET event_id=?,payload=? WHERE token_hash=?', (row['id'],'{}',hashlib.sha256(token.encode()).hexdigest()))
            return dict(row), cursor.rowcount==1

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
                  "published_at", "created_at", "is_demo", "geocode_status", "category",
                  "source_confidence", "source_note", "geo_accuracy", "coordinate_resolution_m", "coordinate_format"]
        values = dict(event)
        values.setdefault("created_at", utcnow())
        values.setdefault("is_demo", 0)
        values.setdefault("geocode_status", "unresolved")
        values.setdefault("category", {"movement":"transport","infrastructure":"infrastructure","air_alert":"emergency","explosion":"emergency"}.get(values.get("event_type"), "monitoring"))
        values.setdefault("source_confidence", "approximate")
        values.setdefault("source_note", "Незалежна перевірка відсутня.")
        values.setdefault("geo_accuracy", "approximate")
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

    archive_status = "sqlite"

    def store_public(self, rows):
        """Keep one current weather marker per city and a rolling archive for history."""
        from . import archive
        with self.connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS public_history (key TEXT PRIMARY KEY, stamp TEXT, body TEXT)")
            conn.executemany("INSERT OR IGNORE INTO public_history VALUES (?,?,?)",
                             [(text_hash(r["raw_text"]), r["published_at"], json.dumps(r)) for r in rows])
            conn.execute("DELETE FROM public_history WHERE stamp < ?", ((datetime.now(timezone.utc)-timedelta(days=30)).isoformat(),))
        self.archive_status = archive.sync(self)
        with self.connect() as conn:
            recent = conn.execute("SELECT body FROM public_history WHERE stamp>=? ORDER BY stamp DESC",
                                  ((datetime.now(timezone.utc)-timedelta(hours=48)).isoformat(),)).fetchall()
        cities = set()
        for entry in recent:
            event = json.loads(entry["body"])
            if event["source_name"] in ("Open-Meteo", "MET Norway"):
                city = event["location_name"]
                if city in cities:
                    continue
                cities.add(city)
                with self.connect() as conn:
                    conn.execute("DELETE FROM events WHERE is_demo=0 AND source_name IN ('Open-Meteo','MET Norway') AND location_name=? AND (published_at<? OR (published_at=? AND source_name<>?))",
                                 (city,event["published_at"],event["published_at"],event["source_name"]))
            self.save(event)
