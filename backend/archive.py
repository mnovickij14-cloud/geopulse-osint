"""Optional persistent mirror restricted to public-source data."""
from datetime import datetime, timedelta, timezone
from . import config


def sync(db):
    if not config.ARCHIVE_URL:
        return "sqlite"
    import psycopg
    try:
        with psycopg.connect(config.ARCHIVE_URL, connect_timeout=5, options="-c statement_timeout=7000") as pg:
            pg.execute("CREATE TABLE IF NOT EXISTS geopulse_public (key TEXT PRIMARY KEY, stamp TEXT, body TEXT)")
            with db.connect() as local:
                cutoff = (datetime.now(timezone.utc)-timedelta(days=30)).isoformat()
                local.execute("CREATE TABLE IF NOT EXISTS mirrored (key TEXT PRIMARY KEY)")
                pending = local.execute("SELECT * FROM public_history WHERE key NOT IN (SELECT key FROM mirrored)").fetchall()
                with pg.cursor() as cur:
                    cur.executemany("INSERT INTO geopulse_public VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                                    [tuple(row) for row in pending])
                pg.commit()
                local.executemany("INSERT OR IGNORE INTO mirrored VALUES (?)", [(r[0],) for r in pending])
                local.execute("DELETE FROM mirrored WHERE key NOT IN (SELECT key FROM public_history)")
                if db.archive_status != "postgres":
                    saved = pg.execute("SELECT * FROM geopulse_public WHERE stamp >= %s", (cutoff,)).fetchall()
                    local.executemany("INSERT OR IGNORE INTO public_history VALUES (?,?,?)", saved)
                    local.executemany("INSERT OR IGNORE INTO mirrored VALUES (?)", [(r[0],) for r in saved])
        return "postgres"
    except psycopg.Error:
        return "offline"
