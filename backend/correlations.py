"""Spatial proximity is a report-count statistic, not evidence of causal linkage."""
import math
from datetime import datetime,timedelta,timezone

from geographiclib.geodesic import Geodesic


def distance_within(a,b,radius_m):
    # Mean-sphere distance differs by <1% from WGS84 over this supported range.
    # Resolve the boundary band on the ellipsoid; obvious inside/outside pairs are cheap.
    lat1,lat2=map(math.radians,(a['lat'],b['lat']))
    dlat=lat2-lat1;dlon=math.radians(b['lon']-a['lon'])
    h=math.sin(dlat/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    spherical=2*6371008.8*math.asin(math.sqrt(min(1,max(0,h))))
    if spherical<radius_m*.99:return True
    if spherical>radius_m*1.01:return False
    return Geodesic.WGS84.Inverse(a['lat'],a['lon'],b['lat'],b['lon'])['s12']<=radius_m+1e-6


def correlate(rows,now=None):
    now=now or datetime.now(timezone.utc)
    since=now-timedelta(hours=48)
    located=[]
    for row in rows:
        try:
            stamp=datetime.fromisoformat(row['published_at'] or row['created_at'])
            if stamp.tzinfo is None:continue
            if not since<=stamp<=now:continue
            if not all(isinstance(row[k],(int,float)) and math.isfinite(row[k]) for k in ('lat','lon')):continue
            if not -90<=row['lat']<=90 or not -180<=row['lon']<=180:continue
        except (ValueError,KeyError,TypeError):continue
        located.append(row)
    groups={str(row['id']):{'count':0,'event_ids':[]} for row in located}
    buckets={}
    for i,row in enumerate(located):
        buckets.setdefault((math.floor(row['lat']),math.floor((row['lon']+180)%360-180)),[]).append(i)
    for i,a in enumerate(located):
        span=180 if abs(a['lat'])>=89.8 else 15000/(110000*max(math.cos(math.radians(a['lat'])),.001))
        for lat_cell in range(math.floor(a['lat']-.14),math.floor(a['lat']+.14)+1):
            lon_cells={int((cell+180)%360-180) for cell in range(math.floor(a['lon']-span),math.floor(a['lon']+span)+1)}
            for lon_cell in lon_cells:
                for j in buckets.get((lat_cell,lon_cell),[]):
                    if j<=i:continue
                    b=located[j]
                    if distance_within(a,b,15000):
                        for x,y in ((a,b),(b,a)):
                            group=groups[str(x['id'])];group['count']+=1
                            if len(group['event_ids'])<50:group['event_ids'].append(y['id'])
    return {'correlations':groups,'radius_km':15,'hours':48,'located_count':len(located),
            'neighbor_limit':50,'notice':'Близькість повідомлень не доводить їхній зв’язок або незалежність.'}
