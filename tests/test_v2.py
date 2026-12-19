"""Civil monitoring v2: coordinate integrity, atomic confirmation and bounded evidence."""
import asyncio
import base64
import json
import time
from unittest.mock import AsyncMock, Mock

import pytest
from geographiclib.geodesic import Geodesic

from backend import ai_analyzer, main, ingestion
from backend.database import Database
from backend.models import DocumentAnalysis, MapAnswer
from backend.spatial import CoordinateError, parse_coordinates
from tests.test_app import client


@pytest.fixture(autouse=True)
def operation_gate(monkeypatch):
    monkeypatch.setattr(main,'operation_lock',asyncio.Lock())
    monkeypatch.setattr(main,'operation_times',{})


@pytest.mark.parametrize('text,lat,lon',[
    ('50.4501, 30.5234',50.4501,30.5234),
    ('lat: 50.4501 lon: 30.5234',50.4501,30.5234),
    ('широта=50.4501; довгота=30.5234',50.4501,30.5234),
    ('50°27′00.36″N 30°31′24.24″E',50.4501,30.5234),
    ('50°27.006\'N 30°31.404\'E',50.4501,30.5234),
    ('33°51\'31.2"S 151°12\'50.4"E',-33.8586666667,151.214),
])
def test_supported_coordinates(text,lat,lon):
    result=parse_coordinates(text)
    assert result['lat']==pytest.approx(lat,abs=1e-7)
    assert result['lon']==pytest.approx(lon,abs=1e-7)
    assert result['coordinate_resolution_m']>0


@pytest.mark.parametrize('text',[
    '90.1, 30.0','50.0, 181.0','50°60\'N 30°30\'E',
    '50°30\'N 51°30\'N','-50°30\'S 30°30\'E','MGRS 36UUA123',
    '50.4501, 30.5234 та 49.8397, 24.0297','lat: nan lon: 30',
])
def test_ambiguous_and_invalid_coordinates_fail_closed(text):
    with pytest.raises(CoordinateError):parse_coordinates(text)


def test_mgrs_returns_grid_centre_and_preserves_resolution():
    a=parse_coordinates('36U UA 24 91')
    assert a['coordinate_resolution_m']==1000
    assert a['geo_accuracy']=='medium'
    import mgrs
    zone,hemisphere,east,north=mgrs.MGRS().MGRSToUTM(a['mgrs_coords'])
    b=parse_coordinates('36UUA2418291607')
    assert b['coordinate_resolution_m']==1
    assert b['mgrs_coords']=='36UUA2418291607'
    assert 500<Geodesic.WGS84.Inverse(a['lat'],a['lon'],50.4501,30.5234)['s12']<1500
    assert parse_coordinates('Комунальний звіт без місця.') is None


def test_preview_confirm_idempotence_and_mode_isolation(client,monkeypatch):
    resolve=Mock(side_effect=AssertionError('Explicit coordinates must bypass Nominatim'))
    monkeypatch.setattr(main.geocoder,'resolve',resolve)
    ai=AsyncMock(side_effect=AssertionError('DEMO must never call Claude'))
    monkeypatch.setattr(ai_analyzer,'analyze_document',ai)
    payload={'text':'Ремонт електромережі. 50.4501, 30.5234','mode':'demo'}
    before=len(client.get('/api/events').json()['events'])
    preview=client.post('/api/ingest',json=payload)
    assert preview.status_code==200,preview.text
    data=preview.json();assert data['saved'] is False
    assert data['event']['category']=='infrastructure'
    assert len(client.get('/api/events').json()['events'])==before
    confirm={'action':'confirm','mode':'demo','preview_token':data['preview_token']}
    saved=client.post('/api/ingest',json=confirm)
    assert saved.status_code==200,saved.text
    assert saved.json()['added'] is True
    assert client.post('/api/ingest',json=confirm).json()['added'] is False
    assert len(client.get('/api/events').json()['events'])==before+1
    assert client.get('/api/events?mode=live').json()['events']==[]
    assert saved.json()['event']['source_confidence']=='approximate'
    ai.assert_not_called();resolve.assert_not_called()


def test_confirm_requires_valid_unexpired_server_draft(client):
    assert client.post('/api/ingest',json={'action':'confirm','preview_token':'x'*43}).status_code==404
    p=client.post('/api/ingest',json={'text':'Звіт 50.45, 30.52'}).json()
    with main.db.connect() as conn:conn.execute('UPDATE ingest_previews SET expires_at=?',(time.time()-1,))
    assert client.post('/api/ingest',json={'action':'confirm','preview_token':p['preview_token']}).status_code==404
    assert client.post('/api/ingest',json={'action':'confirm','preview_token':p['preview_token'],'text':'tampered'}).status_code==422
    assert client.post('/api/ingest',json={'action':'confirm','preview_token':p['preview_token'],'event':{'lat':1}}).status_code==422


def test_input_limits_origin_source_attestation_and_invalid_coordinates(client):
    for body in ({},{'text':' '},{'text':'50.0, 190.0'}, {'text':'Test','source_confidence':'high'},
                 {'text':'x'*12001},{'image_base64':'!!!!','media_type':'image/png'},
                 {'image_base64':base64.b64encode(b'not a png image').decode(),'media_type':'image/png'}):
        assert client.post('/api/ingest',json=body).status_code==422
    assert client.post('/api/ingest',json={'text':'A source report'},headers={'origin':'https://evil.example'}).status_code==403
    assert client.post('/api/ingest',content='x'*5_700_001,headers={'content-type':'application/json'}).status_code==413


# Tiny public-domain fixture, sent only to mocked Claude, never to an external API.
PNG='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC'


def test_demo_image_is_explicitly_not_ocr_and_not_persisted(client,monkeypatch):
    monkeypatch.setattr(ai_analyzer,'analyze_document',AsyncMock(side_effect=AssertionError('No API')))
    data=client.post('/api/ingest',json={'image_base64':PNG,'media_type':'image/png'}).json()
    assert data['event'].get('lat') is None
    assert any('не OCR' in w for w in data['warnings'])
    with main.db.connect() as conn: stored=conn.execute('SELECT payload FROM ingest_previews').fetchone()[0]
    assert PNG not in stored and 'sha256:' in stored


def test_live_vision_coordinates_and_confirm(client,monkeypatch):
    monkeypatch.setattr(main.config,'API_KEY','fixture-not-sent')
    extract=AsyncMock(return_value=DocumentAnalysis(summary='Джерело повідомляє про ремонт.',category='infrastructure',severity='medium',location_name=None,region_name=None,coordinate_text='50.4501, 30.5234',uncertainty='OCR потребує перевірки.'))
    monkeypatch.setattr(ai_analyzer,'analyze_document',extract)
    monkeypatch.setattr(main.geocoder,'resolve',Mock(side_effect=AssertionError('No geocoding')))
    result=client.post('/api/ingest',json={'mode':'live','image_base64':PNG,'media_type':'image/png'})
    assert result.status_code==200,result.text
    data=result.json();assert data['event']['geo_accuracy']=='medium'
    assert client.get('/api/events?mode=live').json()['events']==[]
    saved=client.post('/api/ingest',json={'mode':'live','action':'confirm','preview_token':data['preview_token']})
    assert saved.status_code==200
    assert saved.json()['event']['is_demo']==0
    assert extract.await_count==1
    assert client.post('/api/ingest',json={'mode':'live','text':'Another report'}).status_code==429


def test_live_place_fallback_and_ai_failure_do_not_save(client,monkeypatch):
    monkeypatch.setattr(main.config,'API_KEY','fixture-not-sent')
    monkeypatch.setattr(ai_analyzer,'analyze_document',AsyncMock(return_value=DocumentAnalysis(summary='Повідомлення про воду.',category='infrastructure',severity='low',location_name='Київ',region_name=None,coordinate_text=None,uncertainty='Не підтверджено.')))
    resolve=Mock(return_value={'lat':50.45,'lon':30.52,'mgrs_coords':'36UUA2491','geocode_status':'area_centroid'})
    monkeypatch.setattr(main.geocoder,'resolve',resolve)
    p=client.post('/api/ingest',json={'mode':'live','text':'Перерва водопостачання, Київ.'})
    assert p.json()['event']['geo_accuracy']=='approximate';resolve.assert_called_once()
    main.operation_times.clear()
    monkeypatch.setattr(ai_analyzer,'analyze_document',AsyncMock(side_effect=ai_analyzer.AIError('Unavailable')))
    assert client.post('/api/ingest',json={'mode':'live','text':'Another report'}).status_code==502
    assert client.get('/api/events?mode=live').json()['count']==0


def test_new_live_routes_fail_closed_in_public_demo(client,monkeypatch):
    monkeypatch.setattr(main.config,'PUBLIC_DEMO',True)
    monkeypatch.setattr(main.config,'API_KEY','fixture-not-sent')
    for endpoint,body in [('/api/ingest',{'text':'Report'}),('/api/ask',{'question':'Які тенденції?'})]:
        assert client.post(endpoint,json={**body,'mode':'live'}).status_code==403
        monkeypatch.setattr(main.config,'APP_TOKEN','fixture-access')
        assert client.post(endpoint,json={**body,'mode':'live'}).status_code==401
        monkeypatch.setattr(main.config,'APP_TOKEN','')


def test_ask_demo_evidence_highlighting_ids_are_from_same_mode(client,monkeypatch):
    ai=AsyncMock(side_effect=AssertionError('DEMO Q&A is local'))
    monkeypatch.setattr(ai_analyzer,'answer_question',ai)
    main.db.save({'source_name':'Private live fixture','raw_text':'Unique live text','summary':'LIVE ONLY','event_type':'info','severity':'low'})
    response=client.post('/api/ask',json={'question':'Що відомо про Київ?','hours':24})
    assert response.status_code==200,response.text
    data=response.json();assert data['model'] is None and data['references']
    demo_ids={r['id'] for r in client.get('/api/events').json()['events']}
    assert set(data['event_ids'])<=demo_ids
    assert 'LIVE ONLY' not in json.dumps(data,ensure_ascii=False)
    assert data['statistics']['count']==12
    assert 'Київ' in data['references'][0]['location_name']
    ai.assert_not_called()


def test_ask_live_empty_validation_and_reject_unknown_references(client,monkeypatch):
    monkeypatch.setattr(main.config,'API_KEY','fixture-not-sent')
    ai=AsyncMock(side_effect=AssertionError('No paid call for empty context'))
    monkeypatch.setattr(ai_analyzer,'answer_question',ai)
    assert client.post('/api/ask',json={'mode':'live','question':'Які тенденції?'}).json()['references']==[]
    ai.assert_not_called()
    for body in [{'question':'   '},{'question':'x'*1001},{'question':'Тенденції','hours':48}]:
        assert client.post('/api/ask',json=body).status_code==422
    main.operation_times.clear()
    main.db.save({'source_name':'Fixture','raw_text':'Infrastructure fixture','summary':'Ремонт мережі','event_type':'infrastructure','severity':'low'})
    monkeypatch.setattr(ai_analyzer,'answer_question',AsyncMock(return_value=MapAnswer(answer='Зведення',findings=[{'text':'Вигаданий запис','event_ids':[999999]}],uncertainty='Не підтверджено')))
    assert client.post('/api/ask',json={'mode':'live','question':'Які тенденції?'}).status_code==502


def test_measure_true_azimuth_and_geodesic_buffer(client):
    result=client.post('/api/measure',json={'points':[{'lat':0,'lon':0},{'lat':0,'lon':1},{'lat':1,'lon':1}]}).json()
    assert result['distance_m']==pytest.approx(221893.879,abs=.01)
    assert result['segments'][0]['initial_azimuth_deg']==pytest.approx(90)
    assert result['segments'][1]['initial_azimuth_deg']==pytest.approx(0)
    coincident=client.post('/api/measure',json={'points':[{'lat':50,'lon':30}]*2}).json()
    assert coincident['segments'][0]['initial_azimuth_deg'] is None
    result=client.post('/api/buffer',json={'center':{'lat':50.45,'lon':30.52},'radii_km':[5,15,5]})
    assert result.status_code==200
    assert len(result.json()['features'])==2
    for feature in result.json()['features']:
        ring=feature['geometry']['coordinates'][0]
        assert ring[0]==ring[-1]
        for lon,lat in ring[::20]:
            assert Geodesic.WGS84.Inverse(50.45,30.52,lat,lon)['s12']==pytest.approx(feature['properties']['radius_km']*1000,abs=.001)
    for radius in [0,-1,1001]:
        assert client.post('/api/buffer',json={'center':{'lat':50,'lon':30},'radii_km':[radius]}).status_code==422


def test_additive_migration_preserves_legacy_data(tmp_path):
    import sqlite3
    path=tmp_path/'legacy.sqlite3'
    old=sqlite3.connect(path)
    old.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, raw_hash TEXT, source_name TEXT, raw_text TEXT, summary TEXT, event_type TEXT, severity TEXT, location_name TEXT, region_name TEXT, lat REAL, lon REAL, mgrs_coords TEXT, source_url TEXT, published_at TEXT, created_at TEXT, is_demo INTEGER, geocode_status TEXT, UNIQUE(raw_hash,is_demo))")
    old.execute("INSERT INTO events (id,raw_hash,source_name,raw_text,summary,event_type,severity,created_at,is_demo,geocode_status) VALUES (42,'abc','Legacy','text','summary','movement','low','2026-12-19T00:00:00+00:00',0,'unresolved')")
    old.commit();old.close()
    db=Database(path);db.initialize();db.initialize()
    with db.connect() as conn:row=dict(conn.execute('SELECT * FROM events WHERE id=42').fetchone())
    assert row['summary']=='summary' and row['category']=='transport'
    assert row['source_confidence']=='approximate'


def test_ask_live_success_and_cooldown(client,monkeypatch):
    monkeypatch.setattr(main.config,'API_KEY','fixture-not-sent')
    main.db.save({'source_name':'Fixture','raw_text':'Repair fixture','summary':'Ремонт мережі','event_type':'infrastructure','severity':'low','location_name':'Київ'})
    row=main.db.events(mode='live')[0]
    ai=AsyncMock(return_value=MapAnswer(answer='У Києві повідомляється про ремонт.',findings=[{'text':'Є одне повідомлення про мережу.','event_ids':[row['id']]}],uncertainty='Одне джерело не є підтвердженням.'))
    monkeypatch.setattr(ai_analyzer,'answer_question',ai)
    body={'mode':'live','question':'Що відомо про мережу?'}
    result=client.post('/api/ask',json=body)
    assert result.status_code==200,result.text
    assert result.json()['event_ids']==[row['id']]
    assert result.json()['references'][0]['location_name']=='Київ'
    assert all(not r['is_demo'] for r in ai.call_args.args[1])
    assert client.post('/api/ask',json=body).status_code==429
    assert ai.await_count==1


def test_vision_transport_sends_image_before_text_and_validates_schema(monkeypatch):
    from types import SimpleNamespace
    from backend.models import IngestRequest
    valid=DocumentAnalysis(summary='Джерело повідомляє про воду.',category='infrastructure',severity='low',location_name=None,region_name=None,coordinate_text=None,uncertainty='Не підтверджено.')
    create=AsyncMock(return_value=SimpleNamespace(stop_reason='end_turn',content=[SimpleNamespace(type='text',text=valid.model_dump_json())]))
    class FakeClient:
        messages=SimpleNamespace(create=create)
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
    monkeypatch.setattr(ai_analyzer,'client',FakeClient)
    result=asyncio.run(ai_analyzer.analyze_document(IngestRequest(mode='live',text='Report',image_base64=PNG,media_type='image/png')))
    assert result.category=='infrastructure'
    content=create.call_args.kwargs['messages'][0]['content']
    assert content[0]['type']=='image' and content[0]['source']['data']==PNG
    assert content[1]['type']=='text'
    create.return_value.stop_reason='max_tokens'
    with pytest.raises(ai_analyzer.AIError):asyncio.run(ai_analyzer.analyze_document(IngestRequest(text='Test')))


def test_duplicate_previews_and_cross_mode_token_do_not_duplicate(client,monkeypatch):
    payload={'text':'Погода: дощ. 50.4501, 30.5234'}
    a=client.post('/api/ingest',json=payload).json()
    b=client.post('/api/ingest',json=payload).json()
    first=client.post('/api/ingest',json={'action':'confirm','preview_token':a['preview_token']}).json()
    second=client.post('/api/ingest',json={'action':'confirm','preview_token':b['preview_token']}).json()
    assert first['added'] is True and second['added'] is False
    assert first['event']['id']==second['event']['id']
    monkeypatch.setattr(main.config,'API_KEY','fixture-not-sent')
    wrong=client.post('/api/ingest',json={'mode':'live','action':'confirm','preview_token':a['preview_token']})
    assert wrong.status_code==404


def test_mgrs_text_equivalent_formats_and_invalid_grid():
    result=parse_coordinates('WGS84: 50.4501, 30.5234; 50°27′00.36″N 30°31′24.24″E')
    assert result['coordinate_format']=='DMS'
    with pytest.raises(CoordinateError):parse_coordinates('99UUA12341234')


def test_ingest_conflicting_ocr_is_not_confirmable(client,monkeypatch):
    monkeypatch.setattr(main.config,'API_KEY','fixture-not-sent')
    monkeypatch.setattr(ai_analyzer,'analyze_document',AsyncMock(return_value=DocumentAnalysis(summary='Ремонт.',category='infrastructure',severity='low',location_name=None,region_name=None,coordinate_text='49.8397, 24.0297',uncertainty='OCR')))
    response=client.post('/api/ingest',json={'mode':'live','text':'50.4501, 30.5234','image_base64':PNG,'media_type':'image/png'})
    assert response.status_code==422
    with main.db.connect() as conn:assert conn.execute('SELECT COUNT(*) FROM ingest_previews').fetchone()[0]==0


def test_decimal_coordinates_with_sentence_punctuation():
    result=parse_coordinates('Навчальний звіт, Київ. WGS84: 50.4501, 30.5234. Це приклад.')
    assert result['lat']==50.4501 and result['lon']==30.5234


def test_coarse_mgrs_and_explicit_wgs84_in_same_cell_are_compatible(client,monkeypatch):
    monkeypatch.setattr(main.config,'API_KEY','fixture-not-sent')
    monkeypatch.setattr(ai_analyzer,'analyze_document',AsyncMock(return_value=DocumentAnalysis(summary='Ремонт.',category='infrastructure',severity='low',location_name=None,region_name=None,coordinate_text='36UUA2491',uncertainty='OCR клітинки')))
    response=client.post('/api/ingest',json={'mode':'live','text':'50.4501, 30.5234','image_base64':PNG,'media_type':'image/png'})
    assert response.status_code==200,response.text
    assert response.json()['event']['lat']==50.4501


def test_scan_preserves_new_civil_category(client,monkeypatch):
    from backend import scraper
    from backend.models import Analysis
    monkeypatch.setattr(main.config,'API_KEY','fixture-not-sent')
    monkeypatch.setattr(scraper,'collect',AsyncMock(return_value=([{'source_name':'Fixture','raw_text':'Екологічне попередження про забруднення.','source_url':None,'published_at':None}],[])))
    monkeypatch.setattr(ai_analyzer,'analyze',AsyncMock(return_value=Analysis(is_relevant=True,summary='Повідомлення про забруднення.',event_type='info',category='environment',severity='medium',location_name=None,region_name=None)))
    result=client.post('/api/scan',json={'mode':'live'})
    assert result.json()['added']==1
    row=client.get('/api/events?mode=live').json()['events'][0]
    assert row['category']=='environment' and row['event_type']=='info'
