"""Regional GeoJSON polygon validation and WGS84 ellipsoidal measurements."""
import math

from geographiclib.geodesic import Geodesic

EPS = 1e-10


def position(value):
    if not isinstance(value, (list, tuple)) or not 2 <= len(value) <= 3:
        raise ValueError('Координата має формат [довгота, широта, необов’язкова висота].')
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in value):
        raise ValueError('Координати мають бути скінченними числами.')
    if not -180 <= value[0] <= 180 or not -90 <= value[1] <= 90:
        raise ValueError('Потрібні координати WGS84: довгота ±180°, широта ±90°.')
    return list(value)


def unwrap(ring):
    base = ring[0][0]
    return [[base + (p[0] - base + 180) % 360 - 180, p[1]] for p in ring]


def cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def on_segment(p, a, b):
    return abs(cross(a,b,p)) <= EPS and min(a[0],b[0])-EPS <= p[0] <= max(a[0],b[0])+EPS and min(a[1],b[1])-EPS <= p[1] <= max(a[1],b[1])+EPS


def intersects(a, b, c, d):
    ca, cb, cc, cd = cross(a,b,c),cross(a,b,d),cross(c,d,a),cross(c,d,b)
    if ((ca>EPS and cb < -EPS) or (ca < -EPS and cb>EPS)) and ((cc>EPS and cd < -EPS) or (cc < -EPS and cd>EPS)):
        return True
    return any(on_segment(p,x,y) for p,x,y in ((a,c,d),(b,c,d),(c,a,b),(d,a,b)))


def ring_contains(ring, point, boundary=True):
    ring = unwrap(ring)
    p = [ring[0][0] + (point[0]-ring[0][0]+180)%360-180, point[1]]
    inside = False
    for a,b in zip(ring,ring[1:]):
        if on_segment(p,a,b):
            return boundary
        if (a[1]>p[1]) != (b[1]>p[1]) and p[0] < (b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0]:
            inside = not inside
    return inside


def contains(rings, point):
    # Outer boundary belongs to the selection; hole boundaries are excluded.
    return ring_contains(rings[0],point) and not any(ring_contains(r,point) for r in rings[1:])


def validate_polygon(rings):
    if not isinstance(rings,list) or not 1 <= len(rings) <= 8:
        raise ValueError('Полігон має містити зовнішнє кільце та до 7 отворів.')
    if any(not isinstance(r,list) for r in rings) or sum(map(len,rings)) > 500:
        raise ValueError('Максимум 500 вершин на полігон.')
    result=[]
    for source in rings:
        ring=[position(p) for p in source]
        if len(ring)<4 or ring[0][:2]!=ring[-1][:2]:
            raise ValueError('Кільце полігону має бути замкнене і містити щонайменше 3 різні вершини.')
        if len({tuple(p[:2]) for p in ring[:-1]}) != len(ring)-1:
            raise ValueError('Повторені вершини полігону не підтримуються.')
        flat=unwrap(ring)
        if max(p[0] for p in flat)-min(p[0] for p in flat)>180 or any(abs(p[1])>=85 for p in flat):
            raise ValueError('Підтримуються регіональні полігони без охоплення полюса та шириною до 180°.')
        n=len(flat)-1
        for i in range(n):
            for j in range(i+1,n):
                if j==i+1 or (i==0 and j==n-1):continue
                if intersects(flat[i],flat[i+1],flat[j],flat[j+1]):
                    raise ValueError('Полігон має самоперетин або дотик неcусідніх ребер.')
        if abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(flat,flat[1:])))<EPS:
            raise ValueError('Полігон має нульову площу.')
        result.append(ring)
    outer=unwrap(result[0])
    base=outer[0][0]
    aligned=[[[base+(p[0]-base+180)%360-180,p[1]] for p in r] for r in result]
    for i,hole in enumerate(aligned[1:],1):
        if not all(ring_contains(result[0],p,False) for p in result[i][:-1]):
            raise ValueError('Отвір має лежати всередині зовнішнього кільця.')
        for previous in aligned[:i]:
            if any(intersects(a,b,c,d) for a,b in zip(previous,previous[1:]) for c,d in zip(hole,hole[1:])):
                raise ValueError('Кільця полігону перетинаються.')
        for j in range(1,i):
            if ring_contains(result[j],result[i][0]) or ring_contains(result[i],result[j][0]):
                raise ValueError('Вкладені отвори не підтримуються.')
    return result


def polygon_metrics(rings):
    rings=validate_polygon(rings)
    areas=[];perimeter=0
    for ring in rings:
        polygon=Geodesic.WGS84.Polygon()
        for lon,lat,*_ in ring[:-1]:polygon.AddPoint(lat,lon)
        _,length,area=polygon.Compute(False,True)
        areas.append(abs(area));perimeter+=length
    area=areas[0]-sum(areas[1:])
    if area<=0:raise ValueError('Некоректна площа полігону.')
    return {'area_m2':area,'area_km2':area/1e6,'area_hectares':area/10000,
            'perimeter_m':perimeter,'geometry':{'type':'Polygon','coordinates':rings},
            'reference':'WGS84 geodesic area/perimeter; GeoJSON lon/lat edges for containment; hole boundaries excluded'}
