import httpx
import pytest

from backend import main
from backend.geometry import polygon_metrics
from backend.zones import parse_zones
from tests.test_app import client


def rect(x, y, width):
    return [[x,y], [x+width,y], [x+width,y+width], [x,y+width], [x,y]]


def feature(day="2025-01-01", status="occupied", rings=None):
    return dict(type="Feature", properties=dict(date=day, status=status),
                geometry=dict(type="Polygon", coordinates=rings or [rect(1,1,1)]))


def collection(*features):
    return dict(type="FeatureCollection", features=list(features))


def test_sorted_deltas_and_disappearing_status():
    a, b = parse_zones(collection(feature("2025-02-01", "liberated"), feature()))
    assert a["date"] < b["date"]
    assert all(v is None for v in a["delta"].values())
    area = a["areas"]["occupied"]
    assert 12000 < area < 12500
    assert b["delta"] == dict(occupied=-area, contested=0, liberated=area)


def test_multipolygon_hole_and_group_sum():
    f = feature()
    outer, hole, other = rect(0,0,2), rect(.2,.2,.1), rect(4,4,1)
    f["geometry"] = dict(type="MultiPolygon", coordinates=[[outer, hole], [other]])
    result, = parse_zones(collection(f, feature(rings=[rect(7,4,1)])))
    assert len(result["features"]) == 3
    area = lambda ring: polygon_metrics([ring])["area_km2"]
    assert result["areas"]["occupied"] == pytest.approx(area(outer)-area(hole)+2*area(other))


@pytest.mark.parametrize("data", [{}, collection(), collection(feature("2025-02-29")),
    collection(feature(status="other")), collection(feature(rings=[rect(0,0,1)[:-1]])),
    collection(dict(feature(), geometry=dict(type="Point", coordinates=[10,10])))])
def test_invalid_upload(client, data):
    assert client.post("/api/gis/zones", json=data).status_code == 422


def test_public_demo_isolated(client, monkeypatch):
    monkeypatch.setattr(main.config, "PUBLIC_DEMO", True)
    assert client.get("/api/zones/source").status_code == 403
    days = client.get("/api/zones/demo").json()
    assert len(days) == 3 and days[1]["delta"]["occupied"] < 0 < days[1]["delta"]["liberated"]
    assert client.post("/api/gis/zones", json=collection(feature())).status_code == 200
    assert len(client.get("/api/events").json()["events"]) == 12


def test_source(client, monkeypatch):
    monkeypatch.setattr(main.config, "API_KEY", "test")
    monkeypatch.setattr(main.config, "APP_TOKEN", "test")
    monkeypatch.setattr(main.config, "ZONES_GEOJSON_URL", "https://example.org/zones")
    def handler(request):
        assert "authorization" not in request.headers
        return httpx.Response(200, json=collection(feature()))
    factory = httpx.AsyncClient
    monkeypatch.setattr(main.httpx, "AsyncClient", lambda **kw: factory(transport=httpx.MockTransport(handler), **kw))
    assert client.get("/api/zones/source").status_code == 401
    result = client.get("/api/zones/source", headers={"Authorization":"Bearer test"})
    assert result.json() == parse_zones(collection(feature()))
