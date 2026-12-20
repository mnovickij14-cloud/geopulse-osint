"""Free civilian feed. No AI, user-submitted URLs or external geocoding."""
import asyncio
import math
import time
import re
from datetime import datetime, timedelta, timezone

import httpx

from . import scraper
from .database import utcnow
from .geocoder import to_mgrs

CITIES = [
    ("Київ", 50.45, 30.52), ("Львів", 49.84, 24.03), ("Одеса", 46.48, 30.73),
    ("Харків", 49.99, 36.23), ("Дніпро", 48.46, 35.05), ("Вінниця", 49.23, 28.47),
    ("Житомир", 50.25, 28.66), ("Рівне", 50.62, 26.25), ("Луцьк", 50.75, 25.33),
    ("Тернопіль", 49.55, 25.59), ("Івано-Франківськ", 48.92, 24.71),
    ("Ужгород", 48.62, 22.29), ("Чернівці", 48.29, 25.94), ("Хмельницький", 49.42, 26.99),
    ("Черкаси", 49.44, 32.06), ("Кропивницький", 48.51, 32.26), ("Полтава", 49.59, 34.55),
    ("Чернігів", 51.50, 31.29), ("Суми", 50.91, 34.80), ("Миколаїв", 46.97, 31.99),
    ("Запоріжжя", 47.84, 35.14), ("Херсон", 46.64, 32.62),
]
REGIONS = dict(zip((c[0] for c in CITIES), [
    "м. Київ", "Львівська", "Одеська", "Харківська", "Дніпропетровська",
    "Вінницька", "Житомирська", "Рівненська", "Волинська", "Тернопільська",
    "Івано-Франківська", "Закарпатська", "Чернівецька", "Хмельницька", "Черкаська",
    "Кіровоградська", "Полтавська", "Чернігівська", "Сумська", "Миколаївська",
    "Запорізька", "Херсонська"
], strict=True))
WEATHER = {"name": "Open-Meteo", "url": "https://open-meteo.com/"}
MET = {"name":"MET Norway", "url":"https://www.met.no/en"}
RSS = [dict(s, limit=60) for s in scraper.SOURCES if s["kind"] == "rss"]
RSS.extend([
    {"name":"Укрінформ · регіони", "url":"https://www.ukrinform.ua/rss/rubric-regions", "kind":"rss", "limit":60},
    {"name":"Укрінформ · економіка", "url":"https://www.ukrinform.ua/rss/rubric-economy", "kind":"rss", "limit":60},
    {"name":"Укрінформ · суспільство", "url":"https://www.ukrinform.ua/rss/rubric-society", "kind":"rss", "limit":60},
    {"name":"Українська правда", "url":"https://www.pravda.com.ua/rss/", "kind":"rss", "limit":60},
])
TOPICS = {
    "emergency": ("дтп", "пожеж", "рятуваль", "підтопл", "постраждал", "загину", "поранен", "евакуац", "аварі", "дснс"),
    "infrastructure": ("водопостач", "опален", "світл", "електр", "водогін", "водоканал", "відключен", "знеструм", "енерг", "блекаут", "теплопостач", "ремонт", "пошкоджен", "відбудов"),
    "transport": ("поїзд", "потяг", "залізниц", "автобус", "трамва", "тролейбус", "проїзд", "маршрутк", "перекрили рух", "обмеження руху", "транспорт"),
    "environment": ("погод", "ожелед", "сніг", "дощ", "павод", "повін", "мороз", "еколог", "синоптик", "замороз", "туман"),
    "monitoring": ("лікарн", "медичн", "школ", "громад", "допомог", "переселен", "житл", "укритт", "реабіліт", "волонтер", "освіт", "благодій"),
}
LOCATIVES = ("Києві Львові Одесі Харкові Дніпрі Вінниці Житомирі Рівному Луцьку Тернополі "
             "Івано-Франківську Ужгороді Чернівцях Хмельницькому Черкасах Кропивницькому "
             "Полтаві Чернігові Сумах Миколаєві Запоріжжі Херсоні").split()
CITY_FOR = dict(zip(LOCATIVES, CITIES, strict=True))


def headline_location(title):
    places = {CITY_FOR[word] for word in re.findall(r"\b[УуВв] ([А-ЯІЇЄҐа-яіїєґ-]+)\b", title)
              if word in CITY_FOR}
    if len(places) != 1:
        return {}
    city, lat, lon = places.pop()
    return dict(location_name=city, region_name=REGIONS[city], lat=lat, lon=lon,
                geocode_status="area_centroid", mgrs_coords=to_mgrs(lat, lon))


def weather_rows(payload, now):
    if not isinstance(payload, list) or len(payload) != len(CITIES):
        raise ValueError("Incomplete weather response")
    rows = []
    for (city, lat, lon), record in zip(CITIES, payload):
        if abs(record["latitude"]-lat) > .4 or abs(record["longitude"]-lon) > .4:
            raise ValueError("Weather grid mismatch")
        current = record["current"]
        stamp = datetime.fromisoformat(current["time"]).replace(tzinfo=timezone.utc)
        temp, wind, code = (current[k] for k in ("temperature_2m", "wind_speed_10m", "weather_code"))
        if not now-timedelta(hours=2) <= stamp <= now+timedelta(minutes=5):
            continue
        if not all(isinstance(n, (int, float)) and math.isfinite(n) for n in (temp, wind, code)):
            continue
        alert = code in (95, 96, 99, 66, 67, 56, 57) or wind >= 50 or temp <= -20 or temp >= 35
        label = "Гроза" if code >= 95 else "Ожеледь" if code in (66,67,56,57) else "Погода"
        summary = f"{label} · {temp:g} °C · вітер {wind:g} км/год. Модель Open-Meteo."
        if alert:
            summary += " Увага до погодних умов. Це не офіційне попередження."
        rows.append(dict(source_name=WEATHER["name"], source_url=WEATHER["url"],
                         raw_text=f"Open-Meteo {city} {stamp.isoformat()}", summary=summary,
                         published_at=stamp.isoformat(), event_type="info", category="environment",
                         severity="medium" if alert else "low", location_name=city, region_name=REGIONS[city], lat=lat, lon=lon,
                         mgrs_coords=to_mgrs(lat, lon), geocode_status="area_centroid",
                         source_note="Модель для центру міста, не вимірювання на місці."))
    return rows


async def weather(client, now):
    params = {"latitude": ",".join(str(p[1]) for p in CITIES),
              "longitude": ",".join(str(p[2]) for p in CITIES),
              "current": "temperature_2m,weather_code,wind_speed_10m"}
    response = await client.get("https://api.open-meteo.com/v1/forecast", params=params)
    response.raise_for_status()
    return weather_rows(response.json(), now)


async def met_city(client, now, place):
    city, lat, lon = place
    response = await client.get("https://api.met.no/weatherapi/locationforecast/2.0/compact",
                                params={"lat": lat, "lon": lon})
    response.raise_for_status()
    hour = now.replace(minute=0, second=0, microsecond=0)
    for entry in response.json()["properties"]["timeseries"]:
        if datetime.fromisoformat(entry["time"].replace("Z", "+00:00")) != hour:
            continue
        values = entry["data"]["instant"]["details"]
        temp, wind = values["air_temperature"], values["wind_speed"] * 3.6
        if not math.isfinite(temp) or not math.isfinite(wind):
            raise ValueError("Missing values")
        return dict(source_name=MET["name"], source_url=MET["url"],
                    raw_text=f"MET Norway {city} {hour.isoformat()}",
                    summary=f"Прогноз на годину · {temp:g} °C · вітер {wind:.1f} км/год. MET Norway.",
                    published_at=hour.isoformat(), event_type="info", category="environment",
                    severity="medium" if wind >= 50 or temp <= -20 or temp >= 35 else "low",
                    location_name=city, region_name=REGIONS[city], lat=lat, lon=lon,
                    mgrs_coords=to_mgrs(lat, lon), geocode_status="area_centroid",
                    source_note="Резервний прогноз MET Norway для міста, CC BY 4.0.")
    raise ValueError("No forecast for current hour")


async def backup(client, now):
    # Bound concurrency and space batches to avoid bursts on the shared provider.
    rows = []
    for i in range(0, len(CITIES), 5):
        batch = asyncio.gather(*(met_city(client, now, p) for p in CITIES[i:i+5]), return_exceptions=True)
        try:
            results = await asyncio.wait_for(batch, timeout=4)
        except asyncio.TimeoutError:
            continue
        rows.extend(r for r in results if isinstance(r, dict))
        if i+5 < len(CITIES):
            await asyncio.sleep(.55)
    if not rows:
        raise ValueError("Forecast unavailable")
    return rows


async def headlines(client, source, now):
    posts, status = await scraper.fetch_source(client, source)
    if status["status"] == "error":
        raise ValueError("RSS unavailable")
    rows = []
    for p in posts:
        if not p["published_at"] or datetime.fromisoformat(p["published_at"]) < now-timedelta(hours=48):
            continue
        title = (p.get("title") or p["raw_text"].split(". ", 1)[0])[:240]
        category = next((k for k, roots in TOPICS.items() if any(r in title.lower() for r in roots)), None)
        if not category and source["url"].endswith("rubric-regions"):
            category = "monitoring"
        if not category or not title:
            continue
        place = headline_location(title)
        rows.append(dict(p, raw_text="RSS "+p["source_url"], summary=title, category=category,
                         severity="low", event_type="infrastructure" if category=="infrastructure" else "info",
                         source_note="Центр міста за згадкою в заголовку RSS." if place else "Місце не визначено.", **place))
    return rows


class Feed:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.next_check = 0
        self.status = []
        self.checked = None
        self.forecast = []

    async def refresh(self, db):
        async with self.lock:
            if time.monotonic() >= self.next_check:
                now = datetime.now(timezone.utc)
                headers = {"User-Agent":"GeoPulse/4.0 https://github.com/mnovickij14-cloud/geopulse-osint"}
                async with httpx.AsyncClient(timeout=9, headers=headers) as client:
                    tasks = [weather(client, now), *(headlines(client, s, now) for s in RSS)]
                    results = await asyncio.gather(*(asyncio.wait_for(t, 10) for t in tasks), return_exceptions=True)
                    providers = [WEATHER, *RSS]
                    if not results[0] or isinstance(results[0], Exception):
                        providers.append(MET)
                        try:
                            hour = now.replace(minute=0, second=0, microsecond=0).isoformat()
                            if not self.forecast or self.forecast[0]["published_at"] != hour:
                                self.forecast = await asyncio.wait_for(backup(client, now), 24)
                            results.append(self.forecast)
                        except Exception as exc:
                            results.append(exc)
                sources = []
                for source, rows in zip(providers, results):
                    failed = isinstance(rows, Exception)
                    reason = ("HTTP " + str(rows.response.status_code) if isinstance(rows, httpx.HTTPStatusError)
                              else type(rows).__name__ if failed else None)
                    if failed:
                        rows = []
                    sources.append(dict(source, reason=reason, status="error" if failed else "ok" if rows else "empty",
                                        count=len(rows), latest=max((r["published_at"] for r in rows), default=None)))
                events = [r for group in results if isinstance(group, list) for r in group]
                await asyncio.to_thread(db.store_public, events)
                self.checked, self.status = utcnow(), sources
                self.next_check = time.monotonic() + (600 if events else 60)
            return dict(checked=self.checked, sources=self.status, archive=db.archive_status)
