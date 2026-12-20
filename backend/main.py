import asyncio
import httpx
import json
import hmac
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import ai_analyzer, config, demo, scraper, ingestion, analytics, spatial, geometry, elevation, gis_io, correlations
from .public_live import Feed
from .zones import parse_zones, demo_zones
from .database import Database
from .geocoder import Geocoder, to_mgrs
from .models import BriefRequest, EventType, Mode, ScanRequest, Severity, IngestRequest, AskRequest, MeasureRequest, BufferRequest, ElevationRequest, PolygonRequest, GISImportRequest, GISExportRequest

log = logging.getLogger("geopulse")
public_feed = Feed()
db = Database(config.DB_PATH)
geocoder = Geocoder(db)
scan_lock, brief_lock = asyncio.Lock(), asyncio.Lock()
last_scan = float("-inf")
last_brief = float("-inf")
source_status = [{**s, "status": "not_scanned", "count": 0} for s in scraper.SOURCES]


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.initialize()
    await asyncio.to_thread(demo.seed, db, refresh=True)
    yield


app = FastAPI(title="GeoPulse OSINT", version="4.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=config.ROOT / "frontend"), name="static")


@app.middleware("http")
async def headers(request: Request, call_next):
    if request.url.path in {'/api/ingest', '/api/ask', '/api/measure', '/api/buffer', '/api/elevation', '/api/polygon', '/api/gis/import', '/api/gis/export', '/api/gis/zones'}:
        limit = 5_700_000 if request.url.path == '/api/ingest' else 1_200_000 if request.url.path.startswith('/api/gis/') else 64_000
        size = 0
        chunks = []
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                return JSONResponse({'detail':'Перевищено максимальний розмір запиту.'}, status_code=413)
            chunks.append(chunk)
        request._body = b''.join(chunks)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def authorize(request: Request, authorization: Annotated[str | None, Header()] = None):
    # Block cross-origin browser writes even on localhost. APP_TOKEN protects paid calls remotely.
    origin = request.headers.get("origin")
    if origin:
        try:
            parsed = urlsplit(origin)
            # Render terminates HTTPS before forwarding to Uvicorn over HTTP.
            # Validate the browser's host without relying on untrusted proxy headers.
            valid = parsed.scheme in {"http", "https"} and parsed.netloc.casefold() == request.url.netloc.casefold()
        except ValueError:
            valid = False
        if not valid:
            raise HTTPException(403, "Cross-origin requests are not allowed")
    return authorization


def authorize_live(authorization: str | None):
    # Fail closed on public hosting even if an API key was added by mistake.
    if config.PUBLIC_DEMO and not config.APP_TOKEN:
        raise HTTPException(403, "LIVE у публічному демо вимкнено. Адміністратор має налаштувати APP_TOKEN.")
    if config.APP_TOKEN and not hmac.compare_digest((authorization or "").encode(), f"Bearer {config.APP_TOKEN}".encode()):
        raise HTTPException(401, "Введіть APP_TOKEN у налаштуваннях доступу.")
    if not config.API_KEY:
        raise HTTPException(503, "Додайте ANTHROPIC_API_KEY у змінні середовища. DEMO працює без ключа.")


@app.get("/")
def index():
    return FileResponse(config.ROOT / "frontend" / "index.html")


@app.get("/api/status")
def status():
    return {"app": "GeoPulse OSINT", "version": "4.0.0", "public_live": True, "zone_source": bool(config.ZONES_GEOJSON_URL),
            "civil_sources": public_feed.status, "checked": public_feed.checked, "archive": db.archive_status, "ai_configured": bool(config.API_KEY),
            "public_demo": config.PUBLIC_DEMO,
            "live_enabled": bool(config.API_KEY) and (not config.PUBLIC_DEMO or bool(config.APP_TOKEN)),
            "model": config.MODEL, "token_required": bool(config.APP_TOKEN), "sources": source_status,
            "geocoding": "Area centroids, cached Nominatim; not exact incident locations"}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/events")
def events(mode: Mode = "demo", event_type: EventType | None = None, severity: Severity | None = None,
           hours: Annotated[int, Query(ge=1, le=168)] = 24,
           search: Annotated[str, Query(max_length=120)] = "", limit: Annotated[int, Query(ge=1, le=1000)] = 500):
    if mode == "demo":
        demo.ensure_fresh(db)
    rows = db.events(mode, event_type, severity, hours, search, limit)
    return {"events": rows, "mode": mode, "count": len(rows), "limit": limit,
            "possibly_truncated": len(rows) == limit, "generated_at": datetime.now(timezone.utc).isoformat()}


@app.post("/api/scan")
async def scan(body: ScanRequest, authorization: Annotated[str | None, Depends(authorize)]):
    global last_scan, source_status
    if body.mode == "live":
        authorize_live(authorization)
    if scan_lock.locked():
        raise HTTPException(409, "Сканування вже триває.")
    async with scan_lock:
        if body.mode == "demo":
            added = await asyncio.to_thread(demo.seed, db, refresh=True)
            return {"mode": "demo", "added": added, "duplicates": len(demo.FIXTURES)-added,
                    "analyzed": 0, "unlocated": 1, "sources": [], "errors": []}
        wait = config.COOLDOWN - (time.monotonic() - last_scan)
        if wait > 0:
            raise HTTPException(429, f"Наступне сканування через {int(wait)+1} с.", headers={"Retry-After": str(int(wait)+1)})
        last_scan = time.monotonic()
        posts, source_status = await scraper.collect()
        stats = {"mode": "live", "added": 0, "analyzed": 0, "duplicates": 0, "irrelevant": 0,
                 "unlocated": 0, "stale": 0, "sources": source_status, "errors": []}
        if not posts:
            raise HTTPException(502, "Джерела не повернули повідомлень. Перевірте їхній статус або скористайтеся DEMO.")
        for post in posts:
            if db.seen(post["raw_text"]):
                stats["duplicates"] += 1
                continue
            if post["published_at"] and datetime.fromisoformat(post["published_at"]) < datetime.now(timezone.utc)-timedelta(hours=24):
                stats["stale"] += 1
                continue
            if stats["analyzed"] >= config.MAX_POSTS:
                break
            try:
                analysis = await ai_analyzer.analyze(post["raw_text"])
                stats["analyzed"] += 1
                if not analysis.is_relevant:
                    db.mark_processed(post["raw_text"])
                    stats["irrelevant"] += 1
                    continue
                geo = None
                try:
                    geo = await asyncio.to_thread(geocoder.resolve, analysis.location_name)
                except Exception:
                    log.warning("Geocoder unavailable for source %s", post["source_name"])
                    if "Геокодер недоступний; частину подій збережено без координат." not in stats["errors"]:
                        stats["errors"].append("Геокодер недоступний; частину подій збережено без координат.")
                event = {**post, **analysis.model_dump(exclude={"is_relevant"}, exclude_none=True), "is_demo": 0,
                         "geocode_status": "unresolved"}
                if geo:
                    event.update(geo)
                else:
                    stats["unlocated"] += 1
                stats["added"] += int(db.save(event))
            except ai_analyzer.AIError as exc:
                stats["errors"].append(str(exc))
                break  # No automatic substitution with mock data or repeated paid failures.
        if stats["errors"] and not stats["analyzed"]:
            raise HTTPException(502, stats["errors"][0])
        return stats


@app.post("/api/brief")
async def brief(body: BriefRequest, authorization: Annotated[str | None, Depends(authorize)]):
    global last_brief
    if body.mode == "live":
        authorize_live(authorization)
    if brief_lock.locked():
        raise HTTPException(409, "Зведення вже готується.")
    async with brief_lock:
        if body.mode == "demo":
            await asyncio.to_thread(demo.ensure_fresh, db)
        rows = db.events(mode=body.mode, hours=body.hours, limit=15)
        if not rows:
            raise HTTPException(404, "За обраний період немає подій. Спочатку запустіть сканування.")
        if body.mode == "demo":
            text = demo.brief(rows)
        else:
            if time.monotonic() - last_brief < 30:
                raise HTTPException(429, "Зачекайте 30 секунд між AI-зведеннями.")
            last_brief = time.monotonic()
            try:
                text = await ai_analyzer.generate_brief(rows)
            except ai_analyzer.AIError as exc:
                raise HTTPException(502, str(exc)) from None
        return {"brief": text, "mode": body.mode, "event_count": len(rows), "hours": body.hours,
                "event_ids": [e["id"] for e in rows], "model": config.MODEL if body.mode == "live" else None,
                "generated_at": datetime.now(timezone.utc).isoformat()}


@app.get("/api/coordinates")
def coordinates(lat: Annotated[float, Query(ge=-80, le=84, allow_inf_nan=False)],
                lon: Annotated[float, Query(ge=-180, le=180, allow_inf_nan=False)]):
    return {"lat": lat, "lon": lon, "mgrs": to_mgrs(lat, lon, precision=5)}


@app.post('/api/ingest')
async def ingest(body: IngestRequest, authorization: Annotated[str | None, Depends(authorize)]):
    if body.mode=='live':
        authorize_live(authorization)
    if body.action=='confirm':
        if not body.preview_token or body.text or body.image_base64:
            raise HTTPException(422,'Підтвердження потребує лише mode, action і preview_token.')
        try:
            event,added=await asyncio.to_thread(db.confirm_preview,body.preview_token,body.mode)
        except ValueError as exc:
            raise HTTPException(404,str(exc)) from None
        return {'status':'confirmed','mode':body.mode,'added':added,'event':event}
    if body.preview_token:
        raise HTTPException(422,'Для нового Preview не передавайте старий токен.')
    async with paid_operation(body.mode, 'ingest'):
        try:
            event,warnings=await ingestion.preview(body,geocoder)
            token=await asyncio.to_thread(db.preview,body.mode,event)
        except ai_analyzer.AIError as exc:
            raise HTTPException(502,str(exc)) from None
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from None
    return {'status':'preview','mode':body.mode,'preview_token':token,'expires_in_seconds':900,
            'event':event,'warnings':warnings,'saved':False}


@app.post('/api/ask')
async def ask(body: AskRequest, authorization: Annotated[str | None, Depends(authorize)]):
    if not body.question.strip():
        raise HTTPException(422,'Питання не може бути порожнім.')
    if body.mode=='live':
        authorize_live(authorization)
    else:
        await asyncio.to_thread(demo.ensure_fresh,db)
    async with paid_operation(body.mode,'ask'):
        # One bounded snapshot, no AI-generated SQL and no mode mixing.
        rows=await asyncio.to_thread(db.events,mode=body.mode,hours=body.hours,limit=250)
        selected,matched=analytics.retrieve(rows,body.question)
        stats=analytics.statistics(rows)
        if not selected:
            return {'mode':body.mode,'answer':'За обраний період немає записів.','findings':[],
                    'uncertainty':'Даних недостатньо.','references':[],'event_ids':[],
                    'statistics':stats,'hours':body.hours,'model':None,'retrieved_count':0,'possibly_truncated':False}
        try:
            answer=analytics.local_answer(body.question,selected,stats,matched) if body.mode=='demo' else await ai_analyzer.answer_question(body.question,selected,stats)
            refs=analytics.validate_references(answer,selected)
        except (ai_analyzer.AIError,ValueError) as exc:
            raise HTTPException(502,str(exc)) from None
        return {**answer.model_dump(),'mode':body.mode,'references':refs,'event_ids':[r['id'] for r in refs],
                'statistics':stats,'hours':body.hours,'retrieved_count':len(selected),
                'possibly_truncated':len(rows)==250,'model':config.MODEL if body.mode=='live' else None}


# Shared gate serializes new paid routes and rate-limits before contacting Claude.
operation_lock=asyncio.Lock()
operation_times={}


@asynccontextmanager
async def paid_operation(mode, name):
    if mode=='demo':
        yield
        return
    if operation_lock.locked():
        raise HTTPException(409,'AI-запит уже виконується.')
    async with operation_lock:
        now=time.monotonic()
        if now-operation_times.get(name,float('-inf')) < 15:
            raise HTTPException(429,'Зачекайте 15 секунд між AI-запитами цього типу.')
        operation_times[name]=now
        yield


@app.post('/api/measure')
def measure(body: MeasureRequest, authorization: Annotated[str | None, Depends(authorize)]):
    return spatial.measure(body.points)


@app.post('/api/buffer')
def buffer_zone(body: BufferRequest, authorization: Annotated[str | None, Depends(authorize)]):
    try:
        return spatial.buffers(body.center,body.radii_km)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None


@app.post('/api/elevation')
async def elevation_profile(body: ElevationRequest, authorization: Annotated[str | None, Depends(authorize)]):
    # Real elevation queries are free of Claude calls, but public DEMO cannot
    # be used as an unauthenticated proxy for a third-party service.
    if body.mode == 'live':
        if config.PUBLIC_DEMO and not config.APP_TOKEN:
            raise HTTPException(403, 'Реальні висоти у публічному DEMO вимкнено без APP_TOKEN.')
        if config.APP_TOKEN and not hmac.compare_digest((authorization or '').encode(), f'Bearer {config.APP_TOKEN}'.encode()):
            raise HTTPException(401, 'Потрібен APP_TOKEN для запиту реальних висот.')
    try:
        return await elevation.profile(body,db)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None


@app.post('/api/polygon')
async def polygon_selection(body: PolygonRequest, authorization: Annotated[str | None, Depends(authorize)]):
    try:
        result=await asyncio.to_thread(geometry.polygon_metrics,body.coordinates)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    if body.mode=='demo':await asyncio.to_thread(demo.ensure_fresh,db)
    rows=await asyncio.to_thread(db.events,mode=body.mode,hours=body.hours,limit=1000)
    ids=[row['id'] for row in rows if row['lat'] is not None and row['lon'] is not None and geometry.contains(result['geometry']['coordinates'],[row['lon'],row['lat']])]
    return {**result,'event_ids':ids,'mode':body.mode,'possibly_truncated':len(rows)==1000}


@app.get('/api/correlations')
async def nearby_events(mode: Mode='demo'):
    if mode=='demo':await asyncio.to_thread(demo.ensure_fresh,db)
    rows=await asyncio.to_thread(db.events,mode=mode,hours=48,limit=1000)
    result=await asyncio.to_thread(correlations.correlate,rows)
    return {**result,'mode':mode,'possibly_truncated':len(rows)==1000,
            'generated_at':datetime.now(timezone.utc).isoformat()}


@app.post('/api/gis/import')
async def import_gis(body: GISImportRequest, authorization: Annotated[str | None, Depends(authorize)]):
    try:
        data=await asyncio.to_thread(gis_io.import_file,body.format,body.content)
    except (ValueError,RecursionError) as exc:
        raise HTTPException(422,str(exc) if isinstance(exc,ValueError) else 'Занадто вкладена геометрія.') from None
    return {'feature_collection':data,'feature_count':len(data['features']),'saved':False,
            'notice':'Імпортований шар не верифіковано. Він не додає подій у SQLite та не бере участі в AI/тепловій карті.'}


@app.post('/api/gis/export')
async def export_gis(body: GISExportRequest, authorization: Annotated[str | None, Depends(authorize)]):
    try:
        data=await asyncio.to_thread(gis_io.normalize,body.feature_collection)
        content=await asyncio.to_thread(gis_io.export_kml,data) if body.format=='kml' else json.dumps(data,ensure_ascii=False,allow_nan=False)
    except (ValueError,RecursionError) as exc:
        raise HTTPException(422,str(exc) if isinstance(exc,ValueError) else 'Занадто вкладена геометрія.') from None
    return {'content':content,'format':body.format,
            'media_type':'application/vnd.google-earth.kml+xml' if body.format=='kml' else 'application/geo+json',
            'feature_count':len(data['features'])}


@app.get("/api/zones/demo")
def zone_samples():
    return demo_zones()


@app.post("/api/gis/zones")
def zone_upload(body: dict, authorization: Annotated[str | None, Depends(authorize)]):
    try:
        return parse_zones(body)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/zones/source")
async def zone_source(authorization: Annotated[str | None, Depends(authorize)]):
    authorize_live(authorization)
    url = config.ZONES_GEOJSON_URL
    if not url.startswith("https://"):
        raise HTTPException(503, "Налаштуйте ZONES_GEOJSON_URL з HTTPS.")
    # Only the operator configures the destination. Never forward browser credentials.
    async def download():
        async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()
                content = bytearray()
                async for chunk in response.aiter_bytes(65536):
                    content.extend(chunk)
                    if len(content) > 1_200_000:
                        raise HTTPException(413, "Файл перевищує 1,2 МБ.")
        return content

    try:
        content = await asyncio.wait_for(download(), timeout=12)
        data = json.loads(content)
    except (httpx.HTTPError, httpx.InvalidURL, asyncio.TimeoutError, ValueError, RecursionError):
        raise HTTPException(502, "Не вдалося отримати GeoJSON із джерела.") from None
    return await asyncio.to_thread(zone_upload, data, authorization)




@app.post("/api/public/refresh")
async def public_refresh(authorization: Annotated[str | None, Depends(authorize)]):
    return await public_feed.refresh(db)
