"""Bounded terrain lookup with explicit synthetic fallback and sampled geometric LoS."""
import asyncio
import hashlib
import json
import math
import time

import httpx
from geographiclib.geodesic import Geodesic

URL='https://api.open-meteo.com/v1/elevation'
ATTRIBUTION='Open-Meteo / Copernicus DEM 2021 GLO-90 (90 m)'
LIMITATIONS='Геометрична оцінка лише у вибраних зразках. DEM має роздільність ≈90 м; між зразками перешкоди можуть бути пропущені. Будівлі, дерева, рефракція та зона Френеля не враховані. Це не гарантія радіозв’язку.'
lookup_lock=asyncio.Lock()
last_lookup=float('-inf')
failed_until=float('-inf')


def sample_line(start,end,count):
    inverse=Geodesic.WGS84.Inverse(start.lat,start.lon,end.lat,end.lon)
    total=inverse['s12']
    if total<1 or total>200_000:
        raise ValueError('Профіль підтримує відрізки від 1 м до 200 км.')
    line=Geodesic.WGS84.Line(start.lat,start.lon,inverse['azi1'])
    return [{'distance_m':total*i/(count-1),'lat':p['lat2'],'lon':p['lon2']}
            for i in range(count) for p in [line.Position(total*i/(count-1))]]


def synthetic_profile(samples):
    # A deterministic training surface. Never described as measured MSL elevation.
    phase=math.radians(samples[0]['lat']*3+samples[0]['lon']*2)
    return [round(80+25*math.sin(phase+i*.16)+65*math.exp(-((i/(len(samples)-1)-.5)/.16)**2),2) for i in range(len(samples))]


def visibility(samples, heights, height_a, height_b):
    total=samples[-1]['distance_m']
    start,end=heights[0]+height_a,heights[-1]+height_b
    result=[]
    for sample,ground in zip(samples,heights):
        distance=sample['distance_m'];fraction=distance/total
        curvature=distance*(total-distance)/(2*6371008.8)
        line=start+(end-start)*fraction
        result.append({**sample,'elevation_m':ground,'earth_bulge_m':curvature,
                       'line_height_m':line,'clearance_m':line-ground-curvature})
    interiors=result[1:-1]
    blocked=next((s for s in interiors if s['clearance_m']<=0),None)
    return {'samples':result,'distance_m':total,'sample_spacing_m':total/(len(samples)-1),
            'visible_at_samples':blocked is None,'first_obstruction_m':blocked['distance_m'] if blocked else None,
            'min_sampled_clearance_m':min(s['clearance_m'] for s in interiors),
            'curvature_model':'spherical Earth radius 6371008.8 m; no atmospheric refraction'}


async def fetch_heights(samples):
    params={'latitude':','.join(f"{p['lat']:.6f}" for p in samples),
            'longitude':','.join(f"{p['lon']:.6f}" for p in samples)}
    async with httpx.AsyncClient(timeout=3.0,follow_redirects=False) as client:
        async with client.stream('GET',URL,params=params) as response:
            response.raise_for_status()
            data=bytearray()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data)>64000:raise ValueError('Завелика відповідь API висот.')
    values=json.loads(data).get('elevation')
    if not isinstance(values,list) or len(values)!=len(samples):raise ValueError('Неповний профіль висот.')
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not -12000<=v<=10000 for v in values):
        raise ValueError('Некоректні значення висот API.')
    return values


async def profile(body,db):
    global last_lookup,failed_until
    samples=sample_line(body.start,body.end,body.samples)
    source='synthetic_demo';reason=None;cached=False
    values=None
    if body.mode=='live':
        key='elevation:v3:'+hashlib.sha256(json.dumps([[round(p['lat'],6),round(p['lon'],6)] for p in samples]).encode()).hexdigest()
        hit,payload=await asyncio.to_thread(db.cached_geocode,key)
        if hit and payload:
            values=payload['elevation'];source='open_meteo';cached=True
        elif time.monotonic()<failed_until or lookup_lock.locked() or time.monotonic()-last_lookup<5:
            reason='API висот тимчасово недоступне або обмежене частотою запитів.'
        else:
            async with lookup_lock:
                last_lookup=time.monotonic()
                try:
                    values=await asyncio.wait_for(fetch_heights(samples),timeout=3.5)
                    await asyncio.to_thread(db.cache_geocode,key,{'elevation':values})
                    source='open_meteo'
                except (httpx.HTTPError,ValueError,TypeError,KeyError,asyncio.TimeoutError):
                    failed_until=time.monotonic()+60
                    reason='Не вдалося отримати реальні висоти за 3.5 с. Показано синтетичну навчальну поверхню.'
    if values is None:
        values=synthetic_profile(samples)
        if body.mode=='live':source='synthetic_fallback'
    return {**visibility(samples,values,body.height_a_m,body.height_b_m),'mode':body.mode,
            'source':source,'cached':cached,'synthetic':source!='open_meteo',
            'usable_for_real_assessment':False,'fallback_reason':reason,
            'attribution':ATTRIBUTION if source=='open_meteo' else 'SYNTHETIC TRAINING SURFACE — НЕ РЕАЛЬНІ ВИСОТИ',
            'limitations':LIMITATIONS,'height_a_m':body.height_a_m,'height_b_m':body.height_b_m}
