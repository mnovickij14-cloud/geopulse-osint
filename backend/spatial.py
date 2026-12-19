"""Strict coordinate parsing and ellipsoidal WGS84 GIS operations (no network)."""
import math
import re

import mgrs
from geographiclib.geodesic import Geodesic

from .geocoder import to_mgrs


class CoordinateError(ValueError):
    pass


def point(lat, lon, resolution_m=None, kind='WGS84'):
    if not all(math.isfinite(v) for v in (lat, lon)) or not (-80 <= lat <= 84 and -180 <= lon <= 180):
        raise CoordinateError('Координати поза межами WGS84/MGRS: широта −80…84, довгота −180…180.')
    return {'lat': lat, 'lon': lon, 'mgrs_coords': to_mgrs(lat, lon, precision=5),
            'coordinate_format': kind, 'coordinate_resolution_m': resolution_m,
            'geocode_status': 'explicit_coordinates', 'geo_accuracy': 'high' if resolution_m is not None and resolution_m <= 30 else 'medium'}


# Unlabelled pairs use the explicit documented lat,lon order. Decimal comma is not accepted.
DECIMAL = re.compile(r'(?<![\w.])([+-]?\d{1,3}\.\d{1,9})\s*[,;]\s*([+-]?\d{1,3}\.\d{1,9})(?!\w|\.\d)')
LABELLED = re.compile(r'(?:lat(?:itude)?|широта)\s*[:=]\s*([+-]?\d{1,3}(?:\.\d{1,9})?)\s*[,;\s]+(?:lon(?:gitude)?|lng|довгота)\s*[:=]\s*([+-]?\d{1,3}(?:\.\d{1,9})?)', re.I)
ANGULAR = re.compile(r'''(?<![\w.])([+-]?\d{1,3}(?:\.\d+)?)\s*[°º]\s*(?:(\d{1,2}(?:\.\d+)?)\s*['′’]\s*(?:(\d{1,2}(?:\.\d+)?)\s*["″”])?)?\s*([NSEW])\b''', re.I)
MGRS = re.compile(r'(?<!\w)(\d{1,2}\s*[C-HJ-NP-X]\s*[A-HJ-NP-Z]\s*[A-HJ-NP-V](?:\s*\d){0,10})(?!\w)', re.I)


def parse_coordinates(text: str):
    candidates = []
    spans = []
    for match in MGRS.finditer(text):
        value = re.sub(r'\s+', '', match.group()).upper()
        prefix = re.match(r'\d{1,2}[A-Z]{3}', value).group()
        digits = value[len(prefix):]
        if len(digits) % 2:
            raise CoordinateError('MGRS має містити однакову кількість цифр сходу та півночі.')
        try:
            lat, lon = mgrs.MGRS().toLatLon(value)
            # MGRS identifies a square, not an exact point. Use its centre in UTM.
            zone, hemisphere, east, north = mgrs.MGRS().MGRSToUTM(value)
            size = 10 ** (5 - len(digits)//2)
            centered = mgrs.MGRS().UTMToMGRS(zone, hemisphere, east + size/2, north + size/2, MGRSPrecision=5)
            lat, lon = mgrs.MGRS().toLatLon(centered)
            result = point(lat, lon, size, 'MGRS')
            result.update(mgrs_coords=value, geo_accuracy='high' if size <= 10 else 'medium' if size <= 1000 else 'approximate')
            candidates.append(result); spans.append(match.span())
        except (ValueError, TypeError, mgrs.core.MGRSError) as exc:
            raise CoordinateError('Некоректний або неоднозначний запис MGRS.') from exc
    angular = list(ANGULAR.finditer(text))
    if angular:
        if len(angular) % 2:
            raise CoordinateError('Потрібні широта і довгота з позначеннями N/S/E/W.')
        for i in range(0, len(angular), 2):
            axes = {}; resolutions = []
            for match in angular[i:i+2]:
                deg, minute, second, hemisphere = match.groups(); hemisphere = hemisphere.upper()
                if float(deg) < 0 or (minute and float(minute) >= 60) or (second and float(second) >= 60):
                    raise CoordinateError('Некоректні градуси, хвилини або секунди.')
                axis = 'lat' if hemisphere in 'NS' else 'lon'
                if axis in axes:
                    raise CoordinateError('Дубльована вісь координат.')
                axes[axis] = (float(deg) + float(minute or 0)/60 + float(second or 0)/3600) * (-1 if hemisphere in 'SW' else 1)
                component = second or minute or deg
                decimal = len(component.split('.')[1]) if '.' in component else 0
                resolutions.append(111320 / (3600 if second else 60 if minute else 1) * 10**-decimal)
                spans.append(match.span())
            candidates.append(point(axes['lat'], axes['lon'], max(resolutions), 'DMS' if angular[i].group(3) else 'DMM/DD'))
    for pattern in (LABELLED, DECIMAL):
        for match in pattern.finditer(text):
            if any(match.start() < b and match.end() > a for a,b in spans):
                continue
            a,b = match.groups()
            digits = min(len(v.split('.')[1]) if '.' in v else 0 for v in (a,b))
            candidates.append(point(float(a), float(b), 111320*10**-digits))
            spans.append(match.span())
    if not candidates:
        if re.search(r'\b(?:lat(?:itude)?|lon(?:gitude)?)\s*[:=]|[°º]|\bMGRS\b|\bWGS\s*-?\s*84\b', text, re.I):
            raise CoordinateError('Координатний запис не розпізнано. Використайте lat, lon; N/E DMS або повний MGRS.')
        return None
    first = candidates[0]
    for other in candidates[1:]:
        distance = Geodesic.WGS84.Inverse(first['lat'], first['lon'], other['lat'], other['lon'])['s12']
        tolerance = max(first['coordinate_resolution_m'] or 0, other['coordinate_resolution_m'] or 0, 2) * 1.5
        if distance > tolerance:
            raise CoordinateError('Знайдено кілька різних точок. Додайте окремий звіт для кожної.')
    return min(candidates, key=lambda p:p['coordinate_resolution_m'] or float('inf'))


def measure(points):
    segments = []
    for start, end in zip(points, points[1:]):
        inverse = Geodesic.WGS84.Inverse(start.lat, start.lon, end.lat, end.lon)
        distance = inverse['s12']
        segments.append({'distance_m': distance, 'initial_azimuth_deg': inverse['azi1'] % 360 if distance > .001 else None})
    total = sum(s['distance_m'] for s in segments)
    return {'distance_m': total, 'distance_km': total/1000, 'segments': segments,
            'reference': 'WGS84 ellipsoid; initial true azimuth, not a projected grid angle'}


def buffers(center, radii):
    if any(not math.isfinite(r) or not 0 < r <= 1000 for r in radii):
        raise ValueError('Радіус має бути більшим за 0 і не перевищувати 1000 км.')
    features = []
    for radius in sorted(set(radii)):
        ring = []
        for bearing in range(0, 361, 3):
            p = Geodesic.WGS84.Direct(center.lat, center.lon, bearing, radius*1000)
            # Unwrap longitude relative to centre to avoid a polygon spanning the globe.
            lon = center.lon + ((p['lon2'] - center.lon + 180) % 360 - 180)
            ring.append([lon, p['lat2']])
        ring[-1] = ring[0]
        features.append({'type':'Feature', 'properties':{'radius_km':radius}, 'geometry':{'type':'Polygon','coordinates':[ring]}})
    return {'type':'FeatureCollection','features':features}
