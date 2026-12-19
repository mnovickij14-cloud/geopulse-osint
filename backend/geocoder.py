"""Cached, serialized geocoding. Coordinates describe an area, not an incident."""
import math
import os
import threading

import mgrs
from geopy.extra.rate_limiter import RateLimiter
from geopy.geocoders import Nominatim

from .database import Database


def to_mgrs(lat: float, lon: float, precision=2) -> str:
    return mgrs.MGRS().toMGRS(lat, lon, MGRSPrecision=precision)


class Geocoder:
    def __init__(self, db: Database):
        self.db = db
        self.lock = threading.Lock()
        locator = Nominatim(user_agent=os.getenv("GEOCODER_USER_AGENT", "geopulse_osint/0.1"),
                            domain=os.getenv("NOMINATIM_DOMAIN", "nominatim.openstreetmap.org"), timeout=10)
        self.lookup = RateLimiter(locator.geocode, min_delay_seconds=1.1, max_retries=0, swallow_exceptions=False)

    def resolve(self, name: str | None) -> dict | None:
        if not name:
            return None
        query = " ".join(name.casefold().split())
        with self.lock:
            hit, result = self.db.cached_geocode(query)
            if hit:
                return result
            places = self.lookup(name, country_codes="ua", exactly_one=False, limit=5,
                                 addressdetails=True, language="uk") or []
            allowed = {"city", "town", "village", "hamlet", "municipality", "county", "state", "district", "administrative", "borough"}
            places = [p for p in places if p.raw.get("addresstype", p.raw.get("type")) in allowed
                      and 43 <= p.latitude <= 53 and 22 <= p.longitude <= 41]
            result = None
            if places:
                first = places[0]
                # Refuse distinct same-name settlements instead of choosing the first result.
                ambiguous = any(math.hypot(p.latitude - first.latitude, (p.longitude - first.longitude) * .65) > .12 for p in places[1:])
                if not ambiguous:
                    result = {"lat": first.latitude, "lon": first.longitude,
                              "mgrs_coords": to_mgrs(first.latitude, first.longitude),
                              "region_name": first.raw.get("address", {}).get("state"),
                              "geocode_status": "area_centroid"}
            self.db.cache_geocode(query, result)
            return result
