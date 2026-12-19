"""GeoPulse 3: offline determinism, safe GIS interchange and bounded spatial evidence."""
import asyncio
import json
from datetime import datetime,timedelta,timezone
from unittest.mock import AsyncMock

import pytest
from geographiclib.geodesic import Geodesic

from backend import main,elevation,geometry,gis_io,correlations
from backend.models import GeoPoint,ElevationRequest
from tests.test_app import client

OUTER=[[30,50],[31,50],[31,51],[30,51],[30,50]]
HOLE=[[30.4,50.4],[30.6,50.4],[30.6,50.6],[30.4,50.6],[30.4,50.4]]


@pytest.fixture(autouse=True)
def reset_elevation(monkeypatch):
    monkeypatch.setattr(elevation,'lookup_lock',asyncio.Lock())
    monkeypatch.setattr(elevation,'last_lookup',float('-inf'))
    monkeypatch.setattr(elevation,'failed_until',float('-inf'))


def test_elevation_samples_follow_geodesic_and_include_endpoints():
    a,b=GeoPoint(lat=50,lon=30),GeoPoint(lat=50.1,lon=30.2)
    samples=elevation.sample_line(a,b,28)
    assert len(samples)==28
    assert samples[0]['lat']==pytest.approx(a.lat)
    assert samples[-1]['lon']==pytest.approx(b.lon)
    assert samples[-1]['lat']==pytest.approx(b.lat)
    lengths=[Geodesic.WGS84.Inverse(x['lat'],x['lon'],y['lat'],y['lon'])['s12'] for x,y in zip(samples,samples[1:])]
    assert max(lengths)-min(lengths)<1e-6
    values=elevation.synthetic_profile(samples)
    assert values==elevation.synthetic_profile(samples)


def test_visibility_uses_obstruction_and_curvature():
    samples=[{'distance_m':i*100,'lat':0,'lon':i*.001} for i in range(28)]
    flat=elevation.visibility(samples,[100]*28,10,10)
    assert flat['visible_at_samples'] is True
    assert flat['first_obstruction_m'] is None
    terrain=[100]*28;terrain[12]=200
    blocked=elevation.visibility(samples,terrain,10,10)
    assert blocked['visible_at_samples'] is False
    assert blocked['first_obstruction_m']==1200
    assert blocked['min_sampled_clearance_m']<0
    zero=elevation.visibility(samples,[100]*28,0,0)
    assert zero['visible_at_samples'] is False


def test_demo_profile_never_uses_network(client,monkeypatch):
    fetch=AsyncMock(side_effect=AssertionError('Offline DEMO must not call Open-Meteo'))
    monkeypatch.setattr(elevation,'fetch_heights',fetch)
    body={'mode':'demo','start':{'lat':50,'lon':30},'end':{'lat':50.1,'lon':30.2}}
    response=client.post('/api/elevation',json=body)
    assert response.status_code==200,response.text
    data=response.json()
    assert data['synthetic'] is True and data['source']=='synthetic_demo'
    assert data['usable_for_real_assessment'] is False
    assert len(data['samples'])==28 and 'НЕ РЕАЛЬНІ' in data['attribution']
    fetch.assert_not_called()


def test_live_profile_cached_and_fallback_explicit(client,monkeypatch):
    fetch=AsyncMock(return_value=[100]*28)
    monkeypatch.setattr(elevation,'fetch_heights',fetch)
    body={'mode':'live','start':{'lat':50,'lon':30},'end':{'lat':50.01,'lon':30.02},'height_a_m':50,'height_b_m':50}
    first=client.post('/api/elevation',json=body).json()
    assert first['source']=='open_meteo' and first['synthetic'] is False
    body['height_a_m']=150
    second=client.post('/api/elevation',json=body).json()
    assert second['cached'] is True and fetch.await_count==1
    assert second['samples'][0]['line_height_m']==250
    monkeypatch.setattr(elevation,'last_lookup',float('-inf'))
    monkeypatch.setattr(elevation,'fetch_heights',AsyncMock(side_effect=ValueError('Unavailable')))
    body['end']['lon']=30.03
    fallback=client.post('/api/elevation',json=body).json()
    assert fallback['source']=='synthetic_fallback' and fallback['fallback_reason']
    assert fallback['usable_for_real_assessment'] is False


@pytest.mark.parametrize('body',[
    {'start':{'lat':50,'lon':30},'end':{'lat':50,'lon':30}},
    {'start':{'lat':50,'lon':30},'end':{'lat':45,'lon':35}},
    {'start':{'lat':50,'lon':30},'end':{'lat':50.01,'lon':30},'samples':1000},
    {'start':{'lat':50,'lon':30},'end':{'lat':50.01,'lon':30},'height_a_m':-1},
])
def test_invalid_profiles_are_rejected(client,body):
    assert client.post('/api/elevation',json=body).status_code==422


@pytest.mark.parametrize('p,expected',[([30.2,50.2],True),([32,50.5],False),([30,50.5],True),([30.5,50.5],False),([30.4,50.5],False)])
def test_polygon_holes_and_boundary(p,expected):
    assert geometry.contains(geometry.validate_polygon([OUTER,HOLE]),p) is expected


def test_polygon_area_perimeter_and_dateline():
    small=[[[0,0],[.01,0],[.01,.01],[0,.01],[0,0]]]
    result=geometry.polygon_metrics(small)
    assert result['area_m2']==pytest.approx(1230907.20499,abs=.05)
    assert result['area_hectares']==pytest.approx(result['area_m2']/10000)
    assert 4400<result['perimeter_m']<4500
    dateline=[[[179,10],[-179,10],[-179,12],[179,12],[179,10]]]
    assert geometry.contains(dateline,[180,11])
    assert not geometry.contains(dateline,[0,11])
    assert geometry.polygon_metrics(dateline)['area_km2']>0


@pytest.mark.parametrize('rings',[
    [[[30,50],[31,51],[30,51],[31,50],[30,50]]],
    [[[30,50],[31,50],[32,50],[30,50]]],
    [[[30,50],[31,50],[31,51]]],
    [OUTER,[[32,50],[33,50],[33,51],[32,51],[32,50]]],
])
def test_invalid_polygon_topology(rings):
    with pytest.raises(ValueError):geometry.polygon_metrics(rings)


def test_polygon_endpoint_filters_same_mode_and_keeps_database(client):
    before=client.get('/api/events').json()['count']
    result=client.post('/api/polygon',json={'mode':'demo','coordinates':[OUTER]})
    assert result.status_code==200,result.text
    ids=result.json()['event_ids']
    rows=client.get('/api/events').json()['events']
    assert [r['location_name'] for r in rows if r['id'] in ids]==['Київ']
    assert client.post('/api/polygon',json={'mode':'live','coordinates':[OUTER]}).json()['event_ids']==[]
    assert client.get('/api/events').json()['count']==before


def collection():
    return {'type':'FeatureCollection','features':[
        {'type':'Feature','geometry':{'type':'Point','coordinates':[30.5,50.5,123]},'properties':{'name':'Київ & <перевірка>','summary':'<script>alert(1)</script>'}},
        {'type':'Feature','geometry':{'type':'LineString','coordinates':[[30,50],[31,51]]},'properties':{'name':'Вимір A–B'}},
        {'type':'Feature','geometry':{'type':'Polygon','coordinates':[OUTER,HOLE]},'properties':{'name':'Зона з отвором'}}]}


def test_kml_round_trip_geometries_unicode_and_escaping():
    data=collection();text=gis_io.export_kml(data)
    assert '&lt;script&gt;' in text and 'xmlns="http://www.opengis.net/kml/2.2"' in text
    result=gis_io.import_file('kml',text)
    assert [f['geometry'] for f in result['features']]==[f['geometry'] for f in data['features']]
    assert result['features'][0]['properties']['name']=='Київ & <перевірка>'


@pytest.mark.parametrize('content',[
    '<!DOCTYPE kml [<!ENTITY x SYSTEM "file:///etc/passwd">]><kml/>',
    '<kml xmlns="http://www.opengis.net/kml/2.2"><NetworkLink><Link><href>http://evil.example</href></Link></NetworkLink></kml>',
    '<kml xmlns="http://www.opengis.net/kml/2.2"><Placemark><Point><coordinates>NaN,50</coordinates></Point></Placemark></kml>',
    '<kml><Placemark/></kml>',
])
def test_kml_rejects_unsafe_and_invalid_input(content):
    with pytest.raises(ValueError):gis_io.import_file('kml',content)


def test_geojson_multi_and_limits():
    result=gis_io.normalize({'type':'MultiPoint','coordinates':[[30,50],[31,51]]})
    assert len(result['features'])==2
    with pytest.raises(ValueError):gis_io.normalize({'type':'Point','coordinates':[True,50]})
    with pytest.raises(ValueError):gis_io.normalize({'type':'Point','coordinates':[30,100]})
    with pytest.raises(ValueError):gis_io.normalize({'type':'FeatureCollection','features':collection()['features'],'crs':{'type':'EPSG:3857'}})
    with pytest.raises(ValueError):gis_io.import_file('geojson',' '*1_000_001)
    with pytest.raises(ValueError):gis_io.normalize({'type':'FeatureCollection','features':[collection()['features'][0]]*501})


def test_gis_endpoints_round_trip_do_not_modify_events(client):
    before=client.get('/api/events').json()['count']
    exported=client.post('/api/gis/export',json={'format':'kml','feature_collection':collection()})
    assert exported.status_code==200,exported.text
    imported=client.post('/api/gis/import',json={'format':'kml','content':exported.json()['content']})
    assert imported.status_code==200,imported.text
    assert imported.json()['saved'] is False and imported.json()['feature_count']==3
    assert client.get('/api/events').json()['count']==before
    assert client.post('/api/gis/import',json={'format':'geojson','content':'bad'}).status_code==422
    assert client.post('/api/gis/export',json={'format':'geojson','feature_collection':{'type':'FeatureCollection','features':[]}}).status_code==422
    assert client.post('/api/gis/import',json={'format':'kml','content':'<kml/>'},headers={'Origin':'https://evil.example'}).status_code==403


def event(id,lat,lon,stamp):
    return {'id':id,'lat':lat,'lon':lon,'published_at':stamp.isoformat(),'created_at':stamp.isoformat()}


def test_spatial_proximity_15km_boundary_time_and_missing():
    now=datetime.now(timezone.utc)
    edge=Geodesic.WGS84.Direct(50,30,90,15000)
    outside=Geodesic.WGS84.Direct(50,30,90,15010)
    rows=[event(1,50,30,now),event(2,edge['lat2'],edge['lon2'],now),event(3,outside['lat2'],outside['lon2'],now),event(4,50,30,now-timedelta(hours=49)),event(5,None,None,now),event(6,50,30,now+timedelta(hours=1))]
    result=correlations.correlate(rows,now)
    assert result['correlations']['1']['event_ids']==[2]
    assert result['correlations']['1']['count']==1
    assert '4' not in result['correlations'] and '5' not in result['correlations'] and '6' not in result['correlations']


def test_spatial_dateline_and_neighbor_cap():
    now=datetime.now(timezone.utc)
    rows=[event(1,50,179.999,now),event(2,50,-179.999,now)]
    assert correlations.correlate(rows,now)['correlations']['1']['count']==1
    rows=[event(i,50,30,now) for i in range(60)]
    group=correlations.correlate(rows,now)['correlations']['1']
    assert group['count']==59 and len(group['event_ids'])==50 and 1 not in group['event_ids']


def test_correlations_endpoint_mode_isolation(client):
    main.db.save({'source_name':'Fixture','raw_text':'Live neighbor','summary':'Live report','event_type':'info','severity':'low','lat':50.4501,'lon':30.5234})
    live=client.get('/api/correlations?mode=live').json()
    assert live['located_count']==1
    assert all(v['count']==0 for v in live['correlations'].values())
    assert client.get('/api/correlations?mode=demo').json()['located_count']==11


def test_elevation_http_transport_parses_matching_samples(monkeypatch):
    import httpx
    samples=[{'lat':50.,'lon':30.,'distance_m':i} for i in range(28)]
    real=httpx.AsyncClient
    def handler(request):
        assert request.url.host=='api.open-meteo.com'
        assert len(request.url.params['latitude'].split(','))==28
        return httpx.Response(200,json={'elevation':[123.4]*28})
    monkeypatch.setattr(elevation.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    assert asyncio.run(elevation.fetch_heights(samples))==[123.4]*28


def test_public_live_elevation_requires_token_but_never_anthropic(client,monkeypatch):
    monkeypatch.setattr(main.config,'PUBLIC_DEMO',True)
    fetch=AsyncMock(return_value=[100]*28)
    monkeypatch.setattr(elevation,'fetch_heights',fetch)
    body={'mode':'live','start':{'lat':50,'lon':30},'end':{'lat':50.01,'lon':30.02}}
    assert client.post('/api/elevation',json=body).status_code==403
    fetch.assert_not_called()
    monkeypatch.setattr(main.config,'APP_TOKEN','fixture-token')
    assert client.post('/api/elevation',json=body).status_code==401
    result=client.post('/api/elevation',json=body,headers={'Authorization':'Bearer fixture-token'})
    assert result.status_code==200 and result.json()['source']=='open_meteo'


def test_polar_nearby_reports_and_invalid_gis_bodies(client):
    now=datetime.now(timezone.utc)
    result=correlations.correlate([event(1,89.99,0,now),event(2,89.99,179,now)],now)
    assert result['correlations']['1']['count']==1
    assert client.post('/api/gis/import',content='x'*1_200_001,headers={'Content-Type':'application/json'}).status_code==413
    assert client.post('/api/polygon',json={'coordinates':[[[30,50],[31,50],[31,51]]]}).status_code==422
