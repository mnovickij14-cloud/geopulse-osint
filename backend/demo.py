"""Synthetic fixtures. Never presented as actual news or linked to real articles."""
from datetime import datetime, timedelta, timezone

from .database import Database, text_hash, utcnow
from .geocoder import to_mgrs

FIXTURES = [
    ("Харків", "Харківська область", 49.9935, 36.2304, "air_alert", "high", "Навчальне повідомлення про повітряну тривогу в місті. Це вигаданий приклад для перевірки інтерфейсу."),
    ("Київ", "Київ", 50.4501, 30.5234, "infrastructure", "medium", "Навчальний сценарій: ремонт ділянки електромережі. Терміни відновлення не зазначені."),
    ("Одеса", "Одеська область", 46.4825, 30.7233, "explosion", "high", "Навчальний сценарій: джерело повідомляє про звук вибуху. Причину та наслідки не встановлено."),
    ("Дніпро", "Дніпропетровська область", 48.4647, 35.0462, "air_alert", "high", "Навчальне повідомлення про загрозу з повітря. Не є реальним оповіщенням."),
    ("Запоріжжя", "Запорізька область", 47.8388, 35.1396, "infrastructure", "medium", "Навчальний сценарій: тимчасове обмеження водопостачання через ремонт."),
    ("Миколаїв", "Миколаївська область", 46.9750, 31.9946, "info", "low", "Навчальний сценарій: завершено відновлювальні роботи на міській мережі."),
    ("Львів", "Львівська область", 49.8397, 24.0297, "info", "low", "Навчальний сценарій: відкрито інформаційний пункт для жителів міста."),
    ("Чернігів", "Чернігівська область", 51.4982, 31.2893, "movement", "medium", "Синтетичний запис категорії «Рух». Реальні підрозділи, маршрути та переміщення не описуються."),
    ("Суми", "Сумська область", 50.9077, 34.7981, "explosion", "high", "Навчальний сценарій: повідомлення про вибух потребує перевірки першоджерела."),
    ("Полтава", "Полтавська область", 49.5883, 34.5514, "infrastructure", "low", "Навчальний сценарій: відновлено рух міського транспорту після технічних робіт."),
    ("Херсон", "Херсонська область", 46.6354, 32.6169, "infrastructure", "medium", "Навчальний сценарій: аварійна бригада відновлює водопостачання."),
    (None, None, None, None, "info", "low", "Навчальний запис без геолокації. Він залишається у стрічці, але не створює довільну точку на карті."),
]


def seed(db: Database, refresh: bool = False) -> int:
    added = 0
    for i, (city, region, lat, lon, kind, severity, text) in enumerate(FIXTURES):
        published = (datetime.now(timezone.utc) - timedelta(minutes=17*i+3)).isoformat(timespec="seconds")
        added += db.save({"source_name": "DEMO / синтетичні дані", "raw_text": text,
                          "summary": text, "event_type": kind, "severity": severity,
                          "location_name": city, "region_name": region, "lat": lat, "lon": lon,
                          "mgrs_coords": to_mgrs(lat, lon) if lat is not None else None,
                          "source_url": None, "is_demo": 1,
                          "geocode_status": "area_centroid" if city else "unresolved",
                          "published_at": published})
        if refresh:
            with db.connect() as conn:
                conn.execute("UPDATE events SET published_at=?, created_at=? WHERE raw_hash=? AND is_demo=1",
                             (published, utcnow(), text_hash(text)))
    return added


def ensure_fresh(db: Database):
    """Keep fictional portfolio fixtures visible without any external service."""
    with db.connect() as conn:
        latest = conn.execute("SELECT MAX(published_at) FROM events WHERE is_demo=1").fetchone()[0]
    if not latest or datetime.now(timezone.utc) - datetime.fromisoformat(latest) >= timedelta(hours=1):
        seed(db, refresh=True)


def brief(events: list[dict]) -> str:
    from collections import Counter
    counts = Counter(e["event_type"] for e in events)
    regions = {e["region_name"] for e in events if e["region_name"]}
    return (f"ДЕМОНСТРАЦІЙНЕ ЗВЕДЕННЯ · без виклику Claude\n\n"
            f"У вибірці {len(events)} синтетичних повідомлень із {len(regions)} регіонів. "
            f"Розподіл за категоріями: {', '.join(f'{k}: {v}' for k, v in counts.items())}.\n\n"
            f"Висока редакційна важливість: {sum(e['severity'] == 'high' for e in events)}. "
            f"Без геолокації: {sum(e['lat'] is None for e in events)}. "
            "Частина міток — центри населених пунктів; якість і походження координат перевіряйте в картках.\n\n"
            "Ці записи вигадані й демонструють роботу системи. Для реального аналізу оберіть LIVE та налаштуйте API-ключ.")
