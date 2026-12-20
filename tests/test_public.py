import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from backend import config, main, public_live as live
from tests.test_app import client


def weather(now):
    return [dict(latitude=lat, longitude=lon,
                 current=dict(time=now.strftime("%Y-%m-%dT%H:%M"), temperature_2m=8,
                              wind_speed_10m=51, weather_code=2)) for _,lat,lon in live.CITIES]


def test_weather():
    now = datetime.now(timezone.utc)
    payload = weather(now)
    rows = live.weather_rows(payload, now)
    assert len(rows) == 22 and rows[0]["severity"] == "medium"
    assert not live.weather_rows(payload, now+timedelta(hours=3))
    with pytest.raises(ValueError):
        live.weather_rows(payload[::-1], now)


def test_independent_free_feed(client, monkeypatch):
    monkeypatch.setattr(config, "ARCHIVE_URL", "")
    monkeypatch.setattr(config, "PUBLIC_DEMO", True)
    monkeypatch.setattr(main, "public_feed", live.Feed())
    now = datetime.now(timezone.utc)
    request = AsyncMock(return_value=live.weather_rows(weather(now), now))
    monkeypatch.setattr(live, "weather", request)
    monkeypatch.setattr(live, "headlines", AsyncMock(side_effect=ValueError()))
    assert client.get("/api/status").json()["public_live"]
    assert client.post("/api/public/refresh", headers={"Origin":"https://other.org"}).status_code == 403
    result = client.post("/api/public/refresh").json()
    assert [s["status"] for s in result["sources"]] == ["ok"] + ["error"] * len(live.RSS)
    assert client.post("/api/public/refresh").json() == result
    request.assert_awaited_once()
    assert len(main.db.events()) == 22
    assert len(main.db.events("demo")) == 12


def test_latest_per_city_and_history(client,monkeypatch):
    monkeypatch.setattr(config,"ARCHIVE_URL","")
    now = datetime.now(timezone.utc)
    old = now-timedelta(hours=1)
    rows = live.weather_rows(weather(old),old)[:1] + live.weather_rows(weather(now),now)[:1]
    main.db.store_public(rows)
    main.db.store_public(rows)
    assert len(main.db.events()) == 1
    assert main.db.events()[0]["published_at"] == rows[-1]["published_at"]
    with main.db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM public_history").fetchone()[0] == 2


def test_register():
    data = json.loads((config.ROOT/"frontend/register.json").read_text())
    assert data["dates"] == sorted(data["dates"]) and data["edition"] == data["dates"][-1]
    assert len(data["features"]) == len({f["properties"]["code"] for f in data["features"]}) == 603
    assert all(len(f["properties"]["counts"]) == len(data["dates"]) and f["properties"]["area"]>0 for f in data["features"])
    assert sum(f["properties"]["counts"][-1] for f in data["features"]) == 4010


def test_offline_archive(client,monkeypatch):
    import psycopg
    monkeypatch.setattr(config,"ARCHIVE_URL","postgresql://example.invalid")
    def fail(*args,**kwargs):
        raise psycopg.OperationalError("offline")
    monkeypatch.setattr(psycopg,"connect",fail)
    now = datetime.now(timezone.utc)
    main.db.store_public(live.weather_rows(weather(now),now)[:1])
    assert main.db.archive_status == "offline"
    assert len(main.db.events()) == 1


def test_weather_fallback(client,monkeypatch):
    monkeypatch.setattr(config, "ARCHIVE_URL", "")
    monkeypatch.setattr(main, "public_feed", live.Feed())
    monkeypatch.setattr(live, "weather", AsyncMock(side_effect=TimeoutError()))
    monkeypatch.setattr(live, "headlines", AsyncMock(return_value=[]))
    async def city(client, now, place):
        if place != live.CITIES[0]:
            raise ValueError
        row = live.weather_rows(weather(now), now)[0]
        return dict(row, source_name="MET Norway")
    monkeypatch.setattr(live, "met_city", city)
    monkeypatch.setattr(live.asyncio, "sleep", AsyncMock())
    data = client.post("/api/public/refresh").json()
    assert data["sources"][0]["reason"] == "TimeoutError"
    assert data["sources"][-1]["count"] == 1
    assert main.db.events()[0]["source_name"] == "MET Norway"


def test_headline_geography():
    assert live.headline_location("Ремонт трамваїв у Києві")["location_name"] == "Київ"
    assert live.headline_location("У Львові та в Одесі зміни руху") == {}
    assert live.headline_location("У Київській області") == {}


def test_headline_filters(monkeypatch):
    import asyncio
    now = datetime.now(timezone.utc)
    post = dict(title="Графіки відключень у Києві", raw_text="текст",
                source_url="https://example.org/news", published_at=now.isoformat())
    monkeypatch.setattr(live.scraper,"fetch_source", AsyncMock(return_value=([post],{"status":"ok"})))
    row, = asyncio.run(live.headlines(None,live.RSS[0],now))
    assert row["summary"] == post["title"]
    assert row["category"] == "infrastructure"
    assert row["geocode_status"] == "area_centroid"
