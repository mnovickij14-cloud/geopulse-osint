"""Complete snapshots of non-overlapping WGS84 zones, independent of event storage."""
from datetime import date
from functools import lru_cache

from .geometry import polygon_metrics

STATUSES = ("occupied", "contested", "liberated")


def parse_zones(data):
    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list) or not features or data.get("type") != "FeatureCollection" or "crs" in data:
        raise ValueError("Очікується непорожня FeatureCollection WGS84 без поля crs.")
    groups = {}
    vertices = 0
    for feature in features:
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise ValueError("Потрібен об’єкт Feature.")
        props, geom = feature.get("properties"), feature.get("geometry")
        if not isinstance(props, dict) or not isinstance(geom, dict):
            raise ValueError("Потрібні properties та geometry.")
        day, status, name = (props.get(k, "") for k in ("date", "status", "name"))
        if status not in STATUSES or not isinstance(name, str):
            raise ValueError("Перевірте status та name зони.")
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError("Дата зрізу має формат YYYY-MM-DD.") from None
        coords = geom.get("coordinates")
        if geom.get("type") not in ("Polygon", "MultiPolygon") or not isinstance(coords, list) or not coords:
            raise ValueError("Потрібен Polygon або MultiPolygon.")
        polygons = [coords] if geom["type"] == "Polygon" else coords
        snapshot = groups.setdefault(day, dict(date=day, areas=dict.fromkeys(STATUSES, 0.0), features=[]))
        for rings in polygons:
            if not isinstance(rings, list):
                raise ValueError("Некоректні кільця.")
            vertices += sum(len(r) for r in rings if isinstance(r, list))
            if vertices > 5000:
                raise ValueError("Максимум 5000 вершин на файл.")
            metrics = polygon_metrics(rings)
            snapshot["areas"][status] += metrics["area_km2"]
            snapshot["features"].append(dict(type="Feature", geometry=metrics["geometry"],
                properties=dict(status=status, name=name.strip()[:120], date=day, area=metrics["area_km2"])))
    result = []
    for day in sorted(groups):
        current = groups[day]
        current["delta"] = {s: current["areas"][s] - result[-1]["areas"][s] if result else None for s in STATUSES}
        result.append(current)
    return result


@lru_cache(maxsize=1)
def demo_zones():
    features = []
    for day, a, b in [("2025-01-01", -25, -24), ("2025-02-01", -25.5, -24.2), ("2025-03-01", -26, -24.9)]:
        for status, x, y in zip(STATUSES, [-27, a, b], [a, b, -22]):
            ring = [[x, 34], [y, 34], [y, 36], [x, 36], [x, 34]]
            features.append(dict(type="Feature", properties=dict(date=day, status=status, name="Умовна ділянка"),
                                 geometry=dict(type="Polygon", coordinates=[ring])))
    return parse_zones(dict(type="FeatureCollection", features=features))
