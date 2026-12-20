import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def integer(name: str, default: int, low: int, high: int) -> int:
    return max(low, min(high, int(os.getenv(name, str(default)))))


DB_PATH = Path(os.getenv("DATABASE_PATH", "data/geopulse.sqlite3"))
if not DB_PATH.is_absolute():
    DB_PATH = ROOT / DB_PATH
MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
APP_TOKEN = os.getenv("APP_TOKEN", "").strip()
PUBLIC_DEMO = os.getenv("PUBLIC_DEMO", os.getenv("RENDER", "false")).lower() in {"true", "1", "yes"}
MAX_POSTS = integer("SCAN_MAX_POSTS", 12, 1, 30)
COOLDOWN = integer("SCAN_COOLDOWN_SECONDS", 60, 10, 3600)
ZONES_GEOJSON_URL = os.getenv("ZONES_GEOJSON_URL", "").strip()

ARCHIVE_URL = os.getenv("GEOPULSE_POSTGRES_URL", "").strip()
