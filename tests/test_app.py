"""Integration and parser tests. Install requirements-dev.txt; no external services used."""
import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from backend import ai_analyzer, main, scraper
from backend.database import Database
from backend.geocoder import Geocoder
from backend.models import Analysis


@pytest.fixture
def client(monkeypatch, tmp_path):
    database = Database(tmp_path / "test.sqlite3")
    monkeypatch.setattr(main, "db", database)
    monkeypatch.setattr(main, "geocoder", Geocoder(database))
    monkeypatch.setattr(main, "scan_lock", asyncio.Lock())
    monkeypatch.setattr(main, "brief_lock", asyncio.Lock())
    monkeypatch.setattr(main, "last_scan", float("-inf"))
    monkeypatch.setattr(main, "last_brief", float("-inf"))
    monkeypatch.setattr(main.config, "APP_TOKEN", "")
    monkeypatch.setattr(main.config, "API_KEY", "")
    monkeypatch.setattr(main.config, "PUBLIC_DEMO", False)
    with TestClient(main.app) as session:
        yield session


def test_demo_scan_dedup_and_live_isolation(client):
    assert len(client.get("/api/events").json()["events"]) == 12
    first = client.post("/api/scan", json={"mode": "demo"})
    assert first.status_code == 200
    assert first.json()["added"] == 0  # Startup already populated the demo.
    assert client.post("/api/scan", json={"mode": "demo"}).json()["added"] == 0
    assert client.get("/api/events?mode=live").json()["events"] == []
    assert len(client.get("/api/events?mode=demo").json()["events"]) == 12


def test_live_without_key_does_not_create_fake_events(client):
    assert client.post("/api/scan", json={"mode": "live"}).status_code == 503
    assert client.get("/api/events?mode=live").json()["events"] == []


def test_api_validation_and_access_control(client, monkeypatch):
    assert client.get("/api/events?event_type=invalid").status_code == 422
    assert client.get("/api/coordinates?lat=nan&lon=30").status_code == 422
    assert client.get("/api/coordinates?lat=90&lon=30").status_code == 422
    assert client.post("/api/scan", json={"mode": "demo"}, headers={"Origin": "https://evil.example"}).status_code == 403
    monkeypatch.setattr(main.config, "APP_TOKEN", "local-test-token")
    assert client.post("/api/scan", json={"mode": "demo"}).status_code == 200
    assert client.post("/api/scan", json={"mode": "live"}).status_code == 401
    assert client.post("/api/scan", json={"mode": "live"}, headers={"Authorization": "Bearer local-test-token"}).status_code == 503


def test_coordinates_and_demo_brief(client):
    result = client.get("/api/coordinates?lat=50.4501&lon=30.5234")
    assert result.status_code == 200
    assert result.json()["mgrs"].startswith("36U")
    client.post("/api/scan", json={"mode": "demo"})
    brief = client.post("/api/brief", json={"mode": "demo", "hours": 6})
    assert brief.status_code == 200
    assert brief.json()["model"] is None
    assert "ДЕМОНСТРАЦІЙНЕ" in brief.json()["brief"]


@pytest.mark.parametrize("public", [False, True])
def test_partial_source_failure_and_unresolved_location(client, monkeypatch, public):
    monkeypatch.setattr(main.config, "API_KEY", "test-key-never-sent")
    monkeypatch.setattr(main.config, "PUBLIC_DEMO", public)
    monkeypatch.setattr(main.config, "APP_TOKEN", "fixture-owner-token" if public else "")
    headers = {"Authorization": "Bearer fixture-owner-token"} if public else {}
    post = {"source_name": "Fixture", "raw_text": "Test infrastructure message", "source_url": "https://example.org/1", "published_at": None}
    monkeypatch.setattr(scraper, "collect", AsyncMock(return_value=([post], [{"name": "Fixture", "status": "ok", "count": 1}, {"name": "Down", "status": "error", "count": 0}])))
    monkeypatch.setattr(ai_analyzer, "analyze", AsyncMock(return_value=Analysis(is_relevant=True, summary="Тестове повідомлення.", event_type="infrastructure", severity="medium", location_name=None, region_name=None)))
    result = client.post("/api/scan", json={"mode": "live"}, headers=headers)
    assert result.status_code == 200
    assert result.json()["added"] == 1
    assert result.json()["unlocated"] == 1
    assert client.get("/api/events?mode=live").json()["events"][0]["lat"] is None
    assert client.post("/api/scan", json={"mode": "live"}, headers=headers).status_code == 429


def test_rss_html_and_telegram_parsing():
    rss = '<rss><channel><item><title>Тест</title><description>&lt;b&gt;Опис&lt;/b&gt;</description><link>https://example.org/1</link><pubDate>Sat, 19 Dec 2026 07:00:00 GMT</pubDate></item></channel></rss>'
    post = scraper.parse_rss(rss, "Fixture")[0]
    assert post["raw_text"] == "Тест. Опис"
    assert post["published_at"].endswith("+00:00")
    telegram = '<div class="tgme_widget_message"><div class="tgme_widget_message_text">Тест <b>поста</b></div><a class="tgme_widget_message_date" href="https://t.me/example/42"><time datetime="2026-12-19T07:00:00+00:00"></time></a></div>'
    assert scraper.parse_telegram(telegram, "Fixture")[0]["raw_text"] == "Тест поста"
    assert scraper.safe_url("javascript:alert(1)") is None
    with pytest.raises(ValueError):
        scraper.parse_rss('<!DOCTYPE rss [<!ENTITY x "bad">]><rss/>', "Fixture")


def test_schema_rejects_hallucinated_types():
    with pytest.raises(ValueError):
        Analysis.model_validate({"is_relevant": "false", "summary": "Test", "event_type": "missile_target", "severity": "urgent", "location_name": None, "region_name": None})


def test_ambiguous_geocoding_does_not_choose_first(tmp_path):
    from types import SimpleNamespace
    database = Database(tmp_path / "geo.sqlite3")
    database.initialize()
    geo = Geocoder(database)
    geo.lookup = lambda *a, **kw: [SimpleNamespace(latitude=50., longitude=30., raw={"addresstype": "village"}), SimpleNamespace(latitude=49., longitude=32., raw={"addresstype": "village"})]
    assert geo.resolve("Однакова назва") is None
    assert database.cached_geocode("однакова назва") == (True, None)


def test_structured_ai_validation(monkeypatch):
    from types import SimpleNamespace
    valid = '{"is_relevant":true,"summary":"Тестове зведення.","event_type":"info","severity":"low","location_name":null,"region_name":null}'
    class FakeClient:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        messages = SimpleNamespace(create=AsyncMock(return_value=SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=valid)])))
    monkeypatch.setattr(ai_analyzer, "client", FakeClient)
    result = asyncio.run(ai_analyzer.analyze("Test source"))
    assert result.is_relevant
    assert result.location_name is None


def test_public_demo_never_calls_paid_services(client, monkeypatch):
    monkeypatch.setattr(main.config, "PUBLIC_DEMO", True)
    monkeypatch.setattr(main.config, "API_KEY", "fixture-key-never-sent")
    analyze = AsyncMock(side_effect=AssertionError("No paid extraction allowed"))
    generate = AsyncMock(side_effect=AssertionError("No paid brief allowed"))
    collect = AsyncMock(side_effect=AssertionError("No external fetch in demo"))
    monkeypatch.setattr(ai_analyzer, "analyze", analyze)
    monkeypatch.setattr(ai_analyzer, "generate_brief", generate)
    monkeypatch.setattr(scraper, "collect", collect)
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/status").json()["live_enabled"] is False
    assert len(client.get("/api/events").json()["events"]) == 12
    assert client.post("/api/scan", json={}).status_code == 200
    assert client.post("/api/brief", json={}).status_code == 200
    for endpoint in ("/api/scan", "/api/brief"):
        assert client.post(endpoint, json={"mode": "live"}).status_code == 403
    analyze.assert_not_called()
    generate.assert_not_called()
    collect.assert_not_called()


def test_public_live_requires_token_but_demo_is_open(client, monkeypatch):
    monkeypatch.setattr(main.config, "PUBLIC_DEMO", True)
    monkeypatch.setattr(main.config, "APP_TOKEN", "fixture-owner-token")
    assert client.post("/api/scan", json={"mode": "demo"}).status_code == 200
    assert client.post("/api/brief", json={"mode": "demo"}).status_code == 200
    for endpoint in ("/api/scan", "/api/brief"):
        assert client.post(endpoint, json={"mode": "live"}).status_code == 401
        assert client.post(endpoint, json={"mode": "live"}, headers={"Authorization": "Bearer wrong-token"}).status_code == 401
        assert client.post(endpoint, json={"mode": "live"}, headers={"Authorization": "Bearer fixture-owner-token"}).status_code == 503


def test_stale_demo_refresh_does_not_modify_live(client):
    main.db.save({"source_name": "Fixture", "raw_text": "Keep live timestamp", "summary": "Live fixture", "event_type": "info", "severity": "low", "published_at": "2000-01-01T00:00:00+00:00"})
    with main.db.connect() as conn:
        conn.execute("UPDATE events SET published_at='2000-01-01T00:00:00+00:00' WHERE is_demo=1")
    assert len(client.get("/api/events").json()["events"]) == 12
    with main.db.connect() as conn:
        row = conn.execute("SELECT published_at FROM events WHERE is_demo=0").fetchone()
    assert row[0] == "2000-01-01T00:00:00+00:00"


def test_startup_and_restarts_do_not_duplicate_demo(client):
    with TestClient(main.app) as restarted:
        assert len(restarted.get("/api/events").json()["events"]) == 12
    with main.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM events WHERE is_demo=1").fetchone()[0] == 12


def test_https_origin_behind_render_proxy(client):
    assert client.post("/api/scan", json={"mode": "demo"}, headers={"Origin": "https://testserver"}).status_code == 200
    assert client.post("/api/scan", json={"mode": "demo"}, headers={"Origin": "null"}).status_code == 403
