# GeoPulse OSINT 5.0

## 3D Аналітика · 3D viewer

На панелі карти відкрийте **3D Аналітика**, виберіть Львів або наблизьте центр карти кнопкою **До будинків**. Затисніть праву кнопку миші для нахилу та повороту. Для огляду рельєфу виберіть Говерлу. Повернення до 2D зберігає положення карти й фільтри.

**Запис відео** запускає обліт (30 с). Зупиніть запис, щоб завантажити відео без звуку (автозупинка через 60 с). Є експорт PNG. Для порівняння виберіть одночасно два вже суміщені знімки PNG, JPEG або WebP до 15 МБ кожен. Повзунок відкриває частини знімків локально у браузері. Автоматичного розпізнавання пошкоджень немає.

The independent MapLibre GL JS viewer loads on demand and requires WebGL 2, unpkg, OpenFreeMap Liberty and Mapzen Terrarium tiles on AWS. Map providers receive tile requests for the viewed area. Buildings at zoom 14+ use approximate OSM geometry and heights, without facade textures or satellite imagery. Coverage varies. No API key or database migration is needed. PNG and silent WebM/MP4 capture include map credits. Recording depends on browser MediaRecorder support. Local photo comparison does not upload, align or georeference files. The 2D layers remain in Leaflet.


**Public-source news → Claude extraction → approximate geocoding → a dark geospatial dashboard.**

A local-first portfolio MVP built with Python, FastAPI, SQLite, Anthropic Claude, Nominatim and Leaflet. English documentation is followed by Ukrainian instructions.

## 4.0 · Публічний LIVE та архів громад

**LIVE → ОНОВИТИ LIVE** працює без ключа, токена і викликів Claude. DEMO залишається
початковим режимом. Для даних про громади увімкніть **Громади · архів статусів** у LIVE.
Панель джерел показує час перевірки, останній час даних і помилки. Модель погоди
для 22 центрів міст не є офіційною системою оповіщення. Порогові позначки спрацьовують
для грози, крижаної мряки або дощу, вітру від 50 км/год, температури від +35 або до −20 °C.
У LIVE спочатку відкриваються «Новини». Вкладка «На карті» залишає тільки записи з геолокацією, а «Погода» показує модельні прогнози окремо. Шість RSS-стрічок охоплюють Укрінформ, Суспільне й Українську правду. Регіональні заголовки Укрінформу включаються без тематичного фільтра. Для однозначних згадок на кшталт «у Львові» використовується центр міста, а не точне місце події.
Кнопка Claude оплачується окремо за умовами API. Оновлення кожні 10 хвилин працює,
поки відкрита видима вкладка LIVE. Фоновий збір при вимкненому Render не виконується.

**Архів громад** містить дев’ять історичних зрізів за [переліком №376 зі змінами
№2291 від 24.10.2026](https://dp-reintegration.gov.ua/api/media/file/Перелік-від-24-жовтня-2026-р.-%20№2291-1.pdf).
Межі [OCHA Ukraine / HDX, CC BY-IGO](https://data.humdata.org/dataset/cod-ab-ukr)
спрощені для відображення. Площі взято з поля area_sqkm первинного набору.
Колір означає наявність хоча б одного коду з чинним на вибрану дату записом про
тимчасову окупацію. Площа всіх таких громад не визначає площі окупації чи лінії фронту.
Порожнє місце не означає відсутності ризику. 6814 із 6817 записів зіставлено за
першими 9 символами КАТОТТГ. Три винятки — Прип’ять, Чорнобиль, Севастополь.
Кінцеву дату враховано включно. Зрізи ретроспективні, межі фіксовані для всіх дат.
Публікацію нової редакції перевіряє людина. Це не автоматичне оновлення переліку.

## 4.0 · Free sources and persistence

POST /api/public/refresh polls [Open-Meteo](https://open-meteo.com/) (CC BY 4.0),
Ukrinform, Ukrainska Pravda and Suspilne. Forecasts are separated from news by default. A single worker shares a ten-minute cache across clients.
No automatic paid calls. The status field public_live indicates public access,
live_enabled still describes protected AI availability. Weather flags are heuristic.
The administrative graph counts communities with listed codes, using a static
historical register, not current control. Rebuild from the cited edition and HDX
GeoJSON ZIP with PyMuPDF and Shapely in a separate environment via
`python scripts/build_register.py order.pdf ukr_admin_boundaries.geojson.zip`.
Review the dates, source schema, unmatched codes and tests before changing editions.

SQLite retains a rolling 30-day public history on local disk. To persist the public
feed across Render redeploys, set GEOPULSE_POSTGRES_URL to a private PostgreSQL
connection string in Environment, with TLS for remote hosts and table creation rights.
The optional mirror uses geopulse_public, inserts idempotently, restores the last
30 days on first successful refresh and retries failed transfers on later polls.
The remote table has no automatic expiry. Only public weather and filtered RSS
records are mirrored. Manual reports, AI and demo records remain SQLite-only.
On ephemeral hosts unsynced records can still be lost. Check archive in /api/status
after refreshing. Values are sqlite, postgres or offline.

## Version 3.0 — civil spatial analytics

Version 3.0 preserves the 2.0 API, SQLite event schema, DEMO/LIVE separation and all 58
existing tests. It adds elevation profiles, sampled terrain visibility, polygon geofencing,
GeoJSON/KML interchange, nearby-event discovery and a density layer. No new dependencies
or database migration are required for these modules.

| Module | Implementation / API |
| --- | --- |
| Elevation & sampled visibility | `backend/elevation.py`, `POST /api/elevation` |
| Polygon geometry & filtering | `backend/geometry.py`, `POST /api/polygon` |
| GeoJSON / KML interchange | `backend/gis_io.py`, `POST /api/gis/import`, `POST /api/gis/export` |
| Nearby events | `backend/correlations.py`, `GET /api/correlations` |
| Interactive GIS UI | `frontend/gis.js`, Leaflet and Leaflet.heat 0.2.0 |

## Quick start

Python **3.10+**; verified on **Python 3.15, macOS arm64**. Use a virtual environment. A network connection is required to install packages and load map/CDN assets.

```bash
cd geopulse-osint
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
# Add your Anthropic API key to .env for optional AI mode.
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**. The dashboard defaults to **DEMO** and is populated automatically with 12 clearly labeled synthetic fixtures, including one deliberately unlocated record. Demo mode requires no API key, scraping or geocoder calls; MGRS conversion and the demo brief run locally. Startup and explicit demo scans are idempotent. Stale synthetic timestamps are refreshed on demo reads so the portfolio remains populated; live timestamps are never changed.

For optional paid AI extraction, configure `ANTHROPIC_API_KEY`, restart the server, select **LIVE**, and click **Сканування Claude**. Your own key and API credits are required; a chat subscription does not supply API credits. Live mode never silently substitutes demo records. API docs: **http://127.0.0.1:8000/docs**.

## Architecture

```text
Configured RSS + public Telegram previews
  → bounded HTTP fetch + parse + publication timestamps
  → persistent raw-text SHA-256 deduplication
  → Claude JSON Schema extraction + Pydantic validation
  → cached, rate-limited Nominatim area lookup
  → SQLite → FastAPI → Leaflet dashboard
```

| Component | Responsibility |
| --- | --- |
| `backend/main.py` | API, access control, scan serialization, cooldowns, error handling |
| `backend/scraper.py` | Two RSS sources and one public Telegram preview; source status |
| `backend/ai_analyzer.py` | Schema-constrained Claude analysis and a source-bound situational brief |
| `backend/geocoder.py` | Nominatim cache, ambiguity rejection, WGS84 → MGRS |
| `backend/database.py` | SQLite WAL, parameterized queries, timestamps and separate demo/live records |
| `backend/demo.py` | Fixed, explicitly fictional demo fixtures and a deterministic local brief |
| `frontend/` | Responsive dark dashboard, filters, clustering, ruler, cursor coordinates and GeoJSON export |

No Node build step, Supabase account or frontend API key is required. All secrets stay on the server. Database files live in `data/` and are ignored by Git. The directory is created on startup. Frontend assets are served locally except Leaflet, marker clustering, Tailwind CDN, fonts and OpenStreetMap tiles (darkened using a CSS filter). Local CSS supplies the actual layout even if Tailwind/fonts are unavailable. A blocked Leaflet CDN disables the map but leaves the feed usable.

## Features and API

| Endpoint | Purpose |
| --- | --- |
| `GET /` | Dashboard |
| `GET /api/health` | Render health check; no external API calls |
| `GET /api/status` | Configured model, key presence and latest source-fetch status; no secrets |
| `GET /api/events?mode=live&event_type=air_alert&severity=high&hours=24` | Filtered events; supports `search`, `limit` (max 1000) |
| `POST /api/scan` | Body `{"mode":"live"}` or `{"mode":"demo"}` |
| `POST /api/brief` | Body `{"mode":"live","hours":6}`; latest 15 events from the requested time window |
| `GET /api/coordinates?lat=50.4501&lon=30.5234` | Local MGRS conversion for cursor tracking; no Nominatim request |

The default screen immediately loads 12 synthetic **DEMO** records; there is no automatic paid AI call. Demo and live rows never mix in the feed, map, metrics or brief. The frontend applies type, severity, search and 1/6/24-hour filters to the latest 1000 rows. KPI numbers describe that filtered subset; they are not verified incident totals. The brief uses its own clearly labeled six-hour window, independently of map filters. It cites stored event IDs. Live refresh retrieves saved rows only; scraping and paid AI calls happen only on an explicit scan/brief request.

Map controls: fit events, two-click straight-line distance ruler (Escape clears it), export the filtered located subset as GeoJSON, and switch the cursor coordinate display between WGS84 and MGRS. Event markers use distinct category symbols/colors and cluster at lower zoom. Feed cards focus their markers. An unresolved event remains visible in the feed and is excluded from the map.

## Configuration

| Variable | Default | Notes |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | empty | Required only for live AI calls |
| `ANTHROPIC_MODEL` | `claude-haiku-5-5` | Configurable; account access must be checked with a real call |
| `DATABASE_PATH` | `data/geopulse.sqlite3` | Relative to the project root unless absolute |
| `GEOCODER_USER_AGENT` | `geopulse_osint/0.1` | Set an identifying contact for deployment |
| `NOMINATIM_DOMAIN` | `nominatim.openstreetmap.org` | Can point to another compatible deployment |
| `SCAN_MAX_POSTS` | `12` | Maximum AI-analyzed posts per scan; clamped to 1–30 |
| `SCAN_COOLDOWN_SECONDS` | `60` | Minimum interval between live scans |
| `APP_TOKEN` | empty | Protects LIVE scan/brief; mandatory with the API key in public mode |
| `PUBLIC_DEMO` | false locally; true in Render Blueprint | Public mode disables paid LIVE requests unless both API key and access token are configured |

Model selection is explicit: there is no silent fallback to a different-priced model. If the configured model is unavailable, the UI reports that error. The default model ID follows the Anthropic documentation checked during development; actual account availability and credentials require a live verification.

Public sources are configured in `backend/scraper.py`: Ukrinform, Suspilne and the public `kpszsu` Telegram preview. Availability, RSS paths and Telegram HTML can change. Sources are fetched independently; failures are visible in the Sources panel. Redirects are not followed, response sizes are limited, dates are normalized to UTC, and RSS XML declarations/entities are rejected. Posts with known publication times older than 24 hours are skipped; unknown publication times remain explicitly unknown and use ingestion time for filtering. This application does not scrape private channels or bypass access controls.

## Geospatial accuracy and provenance

- News locations identify a **settlement/area**, not the incident's precise position. Nominatim returns an approximate area centroid. Ambiguous, multi-location or absent places should remain unresolved. LLM extraction can still make mistakes and needs human review.
- Event MGRS strings use **1 km grid precision** to avoid suggesting meter-level incident accuracy. The full WGS84 values still describe the geocoder's centroid, not a measured event location. Cursor MGRS uses 1 m grid precision because it describes the cursor itself.
- Every real record preserves source name, original excerpt, original link, publication time when supplied, ingestion time and geocode status. A source report is not independently verified. Severity is an editorial classification, not a probability or official warning.
- Deduplication normalizes raw text. It handles exact repeated text, not different reports about the same underlying incident. Message counts therefore cannot be interpreted as independent event counts or actual operational intensity.
- The dashboard is **not an official alert service**. There is no automatic refresh, route prediction or operational decision engine.

Nominatim is serialized to at most one request per 1.1 seconds and uses persistent positive/negative caching. Run **one Uvicorn worker / one application instance** with the public Nominatim service; the limiter is process-local. Before scaling, switch providers or self-host and add a shared queue. See the [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/).

## Verification

```bash
# Database behavior tests with only the Python standard library
python -m unittest tests.test_database -v

# Full tests: fixtures and mocks; no external APIs or API charges
python -m pip install -r requirements-dev.txt
python -m pytest -q

# Syntax checks
python -m compileall backend tests
node --check frontend/app.js
```

Tests cover persistent deduplication, demo/live isolation, time/type/severity filtering, unresolved locations, geocode cache behavior, parameterized queries, missing API keys, bearer authentication, cross-origin rejection, invalid coordinates, demo briefs, partial source failures, RSS/Telegram parsing, schema validation and ambiguous places.

Manual smoke test: start the server → demo scan → inspect all five event types → filter and search → select a card → read popup → move cursor → measure a distance → generate demo brief → export GeoJSON → switch to live and verify no demo rows appear. Then configure a real API key and verify live source collection, Claude account/model access, and Nominatim results separately.

Development-environment results and any unverified steps are recorded in `VERIFICATION.md`. An integration suite is supplied even when the environment cannot download its dependencies; its presence does not imply that it ran.

## Deploy the public demo on Render (Free)

The repository root contains `render.yaml` and `.python-version`. The Blueprint creates one Python Web Service on the **free** plan, installs `requirements.txt`, and starts:

```bash
uvicorn backend.main:app --host 0.0.0.0 --port $PORT
```

`PORT` is supplied by Render. Keep a single worker/instance for SQLite and the public Nominatim limiter. `/api/health` is the health-check endpoint. `.python-version` selects Python 3.15 (the major/minor version tested locally).

1. Create an **empty public GitHub repository** without an initial README, license or .gitignore.
2. From this local project root (already initialized and committed), replace YOUR_USERNAME and run:

   ```bash
   git remote add origin https://github.com/YOUR_USERNAME/geopulse-osint.git
   git push -u origin main
   ```

3. In [Render](https://dashboard.render.com/), choose **New → Blueprint**, connect that repository and review the proposed free Web Service. If adding a Web Service manually instead, choose Python, leave Root Directory empty, use Build Command `pip install -r requirements.txt`, Start Command shown above, and set `PUBLIC_DEMO=true`.
4. Deploy and open the generated HTTPS URL. DEMO is already selected and populated. The scan button and situational brief work on synthetic data **without Anthropic calls or API-credit consumption**. Map tiles/CDN assets still need internet access.

**No Anthropic key is required for this public demo.** The Blueprint deliberately contains neither a real key nor a required secret prompt.

### Optional authenticated LIVE mode

For local AI, set `ANTHROPIC_API_KEY` in your ignored `.env` and restart. On Render, add `ANTHROPIC_API_KEY` and a separate strong `APP_TOKEN` through **Environment**, leaving `PUBLIC_DEMO=true`. Both are required to enable LIVE there. Enter only APP_TOKEN through the dashboard access settings; the Anthropic key stays server-side. LIVE scan/brief requests require the bearer token. Public DEMO remains usable without it. Even if a key is accidentally configured without a token, public LIVE requests fail closed before scraping or Claude calls. Status reports whether LIVE is available; the browser disables its mode button otherwise.

Read endpoints expose stored records and source excerpts. The bearer token protects paid actions, not confidential read access. Use separate private hosting/authentication if storing private information.

### Free hosting limitations

Render Free services spin down after 15 minutes of inactivity and can take around a minute to wake. Their filesystem is ephemeral: SQLite is lost on sleep/restart/redeploy. This demo stores its DB under `/tmp/geopulse/` and reconstructs its 12 synthetic records on startup. Do not rely on a free instance for persistent LIVE history. For durable storage, use an appropriate paid disk/database configuration. See [Render Free limits](https://render.com/docs/free).

### Repository hygiene

`.gitignore` excludes `.env` and `.env.*` (except the blank `.env.example`), database files and SQLite sidecars, `data/`, virtual environments, caches and macOS metadata. Never commit secrets or live database exports. No remote repository or hosted service is created automatically by the local preparation step.

`requirements.txt` constrains package major versions. `requirements.lock.txt` records the locally tested macOS arm64/Python 3.15 environment; wheel availability may differ on Linux. The Blueprint uses the portable requirements file rather than copying a virtual environment into Git.

References: [FastAPI](https://fastapi.tiangolo.com/), [Claude models](https://platform.claude.com/docs/en/models/overview), [Claude structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs), [GeoPy](https://geopy.readthedocs.io/), [Leaflet](https://leafletjs.com/reference-1.9.4.html), [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/).

---

## Українською

**GeoPulse OSINT** — локальний дашборд для моніторингу повідомлень із відкритих джерел. Він збирає RSS/публічні Telegram-прев’ю, структурує текст через Claude, геокодує назви місцевостей і показує записи на темній карті.

### Запуск

1. Відкрийте термінал у папці проєкту. Перевірено на Python 3.15 (macOS arm64); мінімум Python 3.10.
2. Створіть та активуйте середовище: `python3 -m venv .venv`, потім `source .venv/bin/activate`.
3. Установіть бібліотеки: `python -m pip install -r requirements.txt`.
4. Якщо `.env` відсутній, скопіюйте `.env.example` у `.env`. Для реального режиму додайте власний `ANTHROPIC_API_KEY` та перевірте доступність `ANTHROPIC_MODEL` у вашому акаунті.
5. Запустіть `python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000`.
6. Відкрийте http://127.0.0.1:8000. **DEMO** одразу показує 12 синтетичних записів; ключ не потрібен. Для відкритих джерел оберіть **LIVE → ОНОВИТИ LIVE**.

### Що працює

- Збереження в SQLite, дедуплікація, окремі демо/реальні вибірки.
- AI-аналіз зі схемою JSON та перевіркою відповіді; звіт за останні 6 годин, до 15 записів.
- Фільтри, пошук, статистика вибірки, кластеризація, перехід від картки до маркера.
- WGS84/MGRS, координати курсора, лінійка відстаней, експорт GeoJSON.
- Статуси джерел, зрозумілі помилки, обмеження частоти запитів та кеш геокодування.

**Демозаписи вигадані.** У деморежимі AI-звіт формується локально, без Claude. Немає автоматичної підміни реальних новин демоданими.

**Мітки приблизні.** Координати центру населеного пункту не означають місце вибуху чи іншої події. MGRS для подій показує сітку 1 км. Якщо місце не визначене, запис зберігається у стрічці без точки на карті. Кілька джерел можуть описувати одну подію, тому лічильник повідомлень не є лічильником незалежно підтверджених інцидентів.

Якщо **LIVE** не працює: перевірте `.env`, API-баланс, модель, перезапуск сервера й панель джерел. У разі блокування RSS/Telegram використовуйте явно позначений деморежим. Якщо не видно карти — перевірте доступ до CDN/OpenStreetMap. Для публічного сервера потрібні захист доступу, постійний диск і перевірені умови хостингу; цей MVP запускається локально.

Перевірки: `python -m unittest tests.test_database -v`; повний набір після встановлення `requirements-dev.txt` — `python -m pytest -q`. Фактичні результати середовища дивіться у `VERIFICATION.md`.


### Map provider update (0.1.1)

During live browser verification, the original CARTO tile URL returned an API-key placeholder. The default was changed to the standard OpenStreetMap HTTPS tiles, darkened only at the tile-layer level using CSS. OSM attribution remains visible; markers and popups are not inverted. Browser cache headers and Referer are preserved. No tile prefetch or offline tile download is provided. Observe the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/); the public service is best-effort and is not intended as unlimited production hosting. Static asset URLs are versioned so existing browser sessions receive the fix on refresh.


### Публікація та безкоштовний Render

Після створення порожнього GitHub-репозиторію виконайте дві команди `git remote add origin …` та `git push -u origin main` із прикладу вище. Потім у Render оберіть **New → Blueprint** і підключіть репозиторій: `render.yaml` містить безкоштовний Python Web Service, health check і запуск через `$PORT`.

Публічне демо автоматично наповнюється 12 вигаданими повідомленнями й не витрачає API-баланс. **Не додавайте Anthropic-ключ для звичайного показу портфоліо.** Для навмисного ввімкнення LIVE на Render потрібні дві серверні змінні: `ANTHROPIC_API_KEY` та окремий `APP_TOKEN`. Ключі не зберігаються в Git.

Безкоштовний сервіс може засинати після 15 хвилин без запитів; перше відкриття після сну буде повільнішим. Локальна SQLite на такому тарифі не постійна — після перезапуску демозаписи створюються знову. Це підходить для демонстрації, а для тривалого збереження LIVE-даних потрібне постійне сховище.

## GeoPulse 2.0 — Civil crisis monitoring / Цивільний кризовий моніторинг

Version **2.0.0** adds document review, evidence quality and ellipsoidal GIS tools.
All existing scan/brief routes and legacy `event_type` values remain compatible.
SQLite migration adds columns and a temporary preview table; existing records and IDs are preserved.
The new `category` distinguishes `transport`, `infrastructure`, `emergency`,
`environment` and `monitoring` without changing legacy database constraints. New LIVE source scans also classify civil categories, including environmental reports.

### Multimodal Vision Ingestion — Preview & Confirm

Use **+ ДОДАТИ ЗВІТ / ЗОБРАЖЕННЯ** to paste a civil-service report or upload PNG,
JPEG or WebP (maximum 4 MiB). LIVE sends the submitted document to Anthropic using
[base64 image content blocks](https://platform.claude.com/docs/en/build-with-claude/vision)
and schema-constrained extraction; select a Vision-capable `ANTHROPIC_MODEL` available to your account.

1. `POST /api/ingest` with `action: "preview"` (default), `mode`, `text`, optional
   `image_base64` and `media_type`, `source_name`, `source_confidence`, `source_note`.
   The response contains `event`, `warnings`, `preview_token`, and `saved: false`.
2. Review all extracted fields, every coordinate digit and the source assessment.
3. Send `POST /api/ingest` with only `action: "confirm"`, the same `mode` and the
   opaque `preview_token`. Confirmation uses the server's draft, never a client-supplied event.
   Expiry: 15 minutes. Repeated confirmation is idempotent; confirmation and deduplication
   are atomic in one SQLite transaction. Tokens cannot cross DEMO/LIVE modes.

Supported local coordinates: decimal **latitude, longitude** with decimal dots;
labelled `lat: ... lon: ...`; hemisphere-labelled DMS/DMM (`50°27′00.36″N 30°31′24.24″E`);
and UTM-zone MGRS (`36U UA 24 91`). Multiple conflicting points, invalid ranges,
odd MGRS digit counts and malformed angular notation are rejected. A report represents
one point: create separate reports for separate places. Coordinates are assumed WGS84;
other coordinate reference systems, decimal commas, UPS polar grids and unlabelled
integer pairs are intentionally unsupported. Coverage: latitude −80…84°, longitude −180…180°.

An explicit coordinate bypasses Nominatim. MGRS refers to a grid cell: its **centre**
is shown, the original grid reference and cell resolution are preserved. Coordinate
resolution is metadata, not a measurement of real-world accuracy. A named place uses
cached Nominatim in LIVE or the existing local city fixtures in DEMO. Unresolved reports
remain in the feed with no marker. OCR coordinates always require human verification;
Claude never infers a location from the appearance of a map or landscape.

**DEMO does not call Claude or perform OCR.** It parses text coordinates and uses
labelled deterministic text classification. Image-only DEMO reports explicitly say
that no image content was recognized and receive no invented coordinates. Add a textual
coordinate or use **ДЕМО-ПРИКЛАД** to demonstrate the full workflow.

Images are checked for allowed MIME/signature, bounded in size, and PNG dimensions
are limited to 20 megapixels; full LIVE image decoding is performed by the provider.
Original images/base64 are not stored in SQLite: only a SHA-256 image digest and supplied
text are retained. Unconfirmed drafts are deleted on a subsequent preview after expiry;
confirmed drafts retain only their token digest, event ID, mode and expiry. Up to 200
unexpired drafts can exist. The total request-body limit is approximately 5.7 MB.

### Neutral SVG symbols and evidence quality

Five high-contrast local SVG symbols represent civil transport, infrastructure,
emergency, environmental and general-monitoring categories. Settings allow switching
between SVG and classic symbols; the old type filter and a new category filter coexist.
No new symbology CDN is required. Untrusted report/AI content is rendered as text.

Each card and popup shows **two separate badges**:

- `source_confidence`: high / medium / approximate — explicitly a **user assessment**,
  not an AI verification score. High/medium manual imports require a written rationale.
  Existing RSS/Telegram records default to unverified/approximate; AI cannot upgrade them.
- `geo_accuracy`: high / medium / approximate — describes coordinate representation
  quality. Decimal/DMS digit resolution, MGRS cell size and possible OCR errors are
  explained in the popup. A Nominatim centroid remains approximate. No badge establishes
  that a reported event happened at that coordinate.

### Buffer zones and geodetic measurements

**Буферна зона (Радіус)** supports concentric 5, 15, 50 and 150 km presets, plus a custom
radius from 0.001 to 1000 km. Choose radii and click the map. `POST /api/buffer` accepts
`center: {lat, lon}` and `radii_km`, returning GeoJSON polygons sampled every 3° using
GeographicLib direct geodesics on WGS84. Boundaries are sampled visual approximations;
these geometric buffers are not physical impact, flood, smoke or service-availability models.
Zones remain browser overlays and are not saved as events.

The **Лінійка** now accepts 2–100 points. `POST /api/measure` receives a `points` array
of `{lat, lon}` and returns total metres/kilometres plus each segment's initial **true
azimuth** using GeographicLib's WGS84 inverse geodesic. The map displays the latest
segment's azimuth and the total path length. This is not a projected grid/directional
angle: calculating one requires a named projection and convergence correction.
Coincident points have no defined azimuth. Escape ends and clears the measurement.

### Chat with Map — Civil Q&A

The analytical dialog includes a question field and a 1/6/24-hour window.
`POST /api/ask` accepts `{mode, question, hours}`. Retrieval uses a bounded snapshot
of the latest 250 same-mode records, deterministic keyword/place ranking and at most
40 records supplied to Claude. Statistics explicitly describe that bounded snapshot.
LIVE returns schema-validated `answer`, `findings` with `event_ids`, and `uncertainty`.
Every evidence ID must belong to the supplied context; invalid references reject the
response. The backend attaches actual coordinates/timestamps from SQLite as `references`.
The AI cannot execute SQL, call tools or change records. No context means no paid call.

DEMO produces a clearly labelled local keyword search and aggregate overview, not a
simulated semantic AI answer. Referenced markers/cards are highlighted; clicking an
ID clears conflicting filters, closes the dialog and focuses its marker. Unlocated
records are still valid evidence and are identified as having no location.

### Access, privacy, migration and verification

New LIVE ingestion and Q&A use the existing APP_TOKEN policy and fail closed on public
hosting; LIVE is serialized across the new routes and throttled to one request of each
type per 15 seconds per process. Existing scan/brief cooldowns remain. Cross-origin writes
are rejected. DEMO never spends API credits even if a key is configured. One worker is
required for SQLite/Nominatim/process-local rate limits.

**Confirmed reports are readable by visitors of this server, including public DEMO.**
Use fictional inputs for public demonstrations. Do not upload private documents, personal
identifiers or confidential information. This MVP is not a private document repository,
independent fact checker, official warning service or model of an incident's impact.

Before updating an installation, stop the server and back up its SQLite file, including
any pending WAL, using SQLite's backup facilities. Restart with the existing DB path;
`Database.initialize()` runs additive, idempotent migration. No table is dropped.
Legacy category labels are mapped to civil categories; original event types stay intact.

Run `python -m pytest -q` and `node --check frontend/app.js`. The v2 tests cover coordinate
formats and ambiguity, MGRS cell centres, Preview/Confirm/expiry/idempotence, mode isolation,
mocked Claude Vision transport, invalid uploads, Q&A evidence validation, authentication,
WGS84 azimuth/distances/buffers, and migration of a legacy database. See `VERIFICATION.md`
for actual execution results and the distinction between mocked and live API verification.

### Українською: робочий сценарій 2.0

1. У DEMO натисніть **ДОДАТИ ЗВІТ / ЗОБРАЖЕННЯ → ДЕМО-ПРИКЛАД → ПОПЕРЕДНІЙ ПЕРЕГЛЯД**.
2. Перевірте суть, WGS84, MGRS, тип і дві незалежні оцінки якості. Лише після
   **ПІДТВЕРДИТИ ТА НАНЕСТИ НА КАРТУ** запис з'явиться в SQLite та на карті.
3. Оберіть категорію, нейтральний SVG-стиль, буферну зону або багатоточкову лінійку.
4. В AI-зведенні поставте запитання. DEMO відповість локально, LIVE — через Claude.
   Посилання [#ID] показують реальні записи вибірки та підсвічують їх на карті.
5. Для AI у LIVE потрібні наявні серверні налаштування ключа/токена. DEMO не розпізнає
   зображення і не витрачає баланс. Точні цифри координат не роблять джерело достовірним.


## GeoPulse 3.0 — spatial analytics architecture

### Elevation profile and sampled terrain visibility

Draw at least two ruler points. The last segment opens an interactive SVG profile;
A/B height inputs (0–500 m above ground) recalculate the straight geometric sightline.
Sampling follows the WGS84 geodesic: 28 points by default (26 intermediate), configurable
22–32; supported segment length is 1 m–200 km. Hover or move the sample slider to inspect
elevation, distance and sampled clearance.

DEMO uses a deterministic **synthetic training surface**, never actual metres above sea
level. LIVE requests heights from the fixed Open-Meteo elevation endpoint, attributed to
**Open-Meteo / Copernicus DEM 2021 GLO-90 (90 m)**. Successful profiles are cached in the
existing SQLite geocache for 30 days; changing mast heights reuses terrain samples.
Requests are bounded to 3.5 seconds overall, 64 KB responses and at least five seconds
between uncached lookups per process. Failures suspend external lookups for 60 seconds
and return an explicitly labelled synthetic fallback. Public LIVE access follows APP_TOKEN
protection; terrain queries do not need an Anthropic key or spend AI credits.

The calculation includes approximate spherical Earth curvature, but not atmospheric
refraction, Fresnel clearance, buildings, trees or obstacles between samples. Green/red
indicates only the sampled DEM result. Synthetic profiles stay amber. **Neither mode
certifies radio connectivity, safe flight, surveying accuracy or continuous visibility.**
Open-Meteo failure does not stop the rest of the dashboard. Offline profile fallback
works locally, but an uncached browser still needs the map/CDN assets from the network.

### Polygon geofencing

Choose **Полігон**, click at least three vertices and finish with the button or double-click.
The server validates geometry, calculates WGS84 ellipsoidal area (km² / hectares) and
perimeter, then returns same-mode event IDs inside the selected zone. The checkbox
enables/disables feed and marker filtering without discarding the polygon; reset removes it.

Polygon containment uses straight longitude/latitude GeoJSON edges; measurements use
ellipsoidal geodesics. The outer boundary is included and hole boundaries excluded.
Regional dateline-crossing polygons are unwrapped. Self-intersections, invalid holes,
zero-area rings, latitude >= 85° in absolute value and longitude spans over 180° are
rejected. Limits: eight rings and 500 vertices per polygon. Filtering is a bounded snapshot
of up to 1,000 events; the API explicitly reports truncation.

### GeoJSON and KML interoperability

**Імпорт GeoJSON / KML** validates an uploaded UTF-8 file and adds a separate local map
layer. Point, LineString, Polygon and their Multi variants are supported; polygon holes
and optional altitudes are preserved. An imported polygon can become the active geofence.
Imported features do not create SQLite events, enter AI context, affect correlation counts
or contribute to the heatmap. Mode changes clear temporary GIS overlays.

The export dialog selects GeoJSON or KML and includes the current located event selection,
active polygon, ruler path, buffer polygons and/or imported overlays. Both use WGS84
longitude/latitude ordering; KML is compatible with Google Earth. Styles are not round-tripped.
Limits: 1 MB input, 500 features, 10,000 coordinates overall and 2,000 points per route.
Custom GeoJSON CRS, invalid coordinates and unsupported geometry are rejected. KML parsing
rejects DTD/entities, network links and active update/model/track elements; no referenced
resources are fetched. Imported text is escaped when displayed or exported.

### Nearby events and heatmap

Spatial correlation considers valid same-mode event locations within **15 km** and the
last **48 hours**, excluding future timestamps. A grid narrows candidates; final boundary
decisions use GeographicLib WGS84 distance. Up to 1,000 recent records are inspected.
Badges show the neighbor count; the button highlights available related cards/markers and
clears conflicting filters. Returned neighbor IDs are limited to 50 and truncation is labelled.
Proximity is a search relationship, **not evidence of causality or incident verification**.

The **Теплова карта (Heatmap)** layer uses equal-weight, located events from the current
filtered selection. It visualizes record density, not severity, physical risk or population
exposure. Leaflet.heat is loaded from a pinned CDN; if unavailable, ordinary markers still work.

### Українською: робочий сценарій 3.0

1. Відкрийте DEMO: усі попередні можливості 2.0 залишаються доступними.
2. Лінійкою поставте дві точки, перегляньте профіль і змініть висоти А/Б.
   Позначка «синтетична поверхня» означає навчальний розрахунок, а не реальний рельєф.
3. Намалюйте й замкніть полігон: з'являться площа, периметр і відфільтровані події.
4. Увімкніть тепловий шар або підсвітіть сусідні записи через бейдж кореляції.
5. Експортуйте GeoJSON/KML; імпортуйте файл як окремий шар. Дані імпорту не записуються
   до бази автоматично. Скиньте полігон або вимкніть його фільтр для повної стрічки.

### Verification and deployment

Run `python -m pytest -q`, `node --check frontend/app.js`,
`node --check frontend/gis.js` and `node --check frontend/zones.js`. The suite has **100 passing tests**
including the original 90 and 10 zone cases. See `VERIFICATION.md` for mocked and real-service coverage.

The existing `render.yaml` remains compatible: free Python service, install from
`requirements.txt`, start `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`, health
check `/api/health`, public DEMO and ephemeral `/tmp` SQLite storage. Keep the service
linked to GitHub `main` with automatic deployment enabled. Persistent storage/retention
requires a separate hosting decision; the free demo can recreate its 12 synthetic fixtures.

## Зони контролю та динаміка територій / Control zones

Увімкніть **Зони контролю** на панелі ГІС. DEMO відкриває останній із трьох
вигаданих зрізів в Атлантиці. Це тестова геометрія без прив’язки до реальних подій.
Перетягніть повзунок або використайте клавіші зі стрілками. Колір показує статус,
підказка — площу окремого полігона. Підсумки в км² охоплюють усі ділянки статусу.
Δ = поточна площа мінус попередня, без проміжного округлення. На першій даті Δ немає.
Вимкнення шару повертає попередній вид карти. Зміна режиму очищує шар.

**Завантажити GeoJSON** передає файл на сервер для перевірки та обчислень без запису
в SQLite. Використовуйте повні зрізи без перекриттів. Площі додаються, тому накладені
ділянки будуть враховані двічі. Відсутній статус на даті означає нуль.
Для додаткового зовнішнього шару LIVE задайте на сервері `ZONES_GEOJSON_URL` з прямою HTTPS-адресою довіреного
відкритого файлу без перенаправлень. Діють звичайні обмеження LIVE.
У DEMO зовнішній файл автоматично не запитується.

Enable **Зони контролю** and move the date slider to compare complete snapshots.
DEMO uses three synthetic dates via `GET /api/zones/demo`. The GeoJSON URL button loads the operator's
optional HTTPS source via `GET /api/zones/source` on demand.
File imports in either mode send JSON to `POST /api/gis/zones` for transient processing.
The response is a chronological array of date, features, areas and signed delta
by status. Missing statuses count as zero. The initial delta is null.
WGS84 ellipsoidal areas exclude holes and sum disjoint parts without dissolving overlaps.

Use a WGS84 FeatureCollection with closed Polygon or MultiPolygon rings in longitude,
latitude order, ISO date, optional name and status `occupied` (red), `contested` (grey)
or `liberated` (teal). Limits are 1,200,000 bytes, 5,000 positions overall and 500 per
polygon, including closing positions. Use regional polygons below 85° absolute latitude.
Split shapes crossing the antimeridian before importing.

```json
{"type":"FeatureCollection","features":[
  {"type":"Feature","properties":{"date":"2025-01-01","status":"contested","name":"A"},
   "geometry":{"type":"Polygon","coordinates":[[[-25,34],[-24,34],[-24,35],[-25,34]]]}},
  {"type":"Feature","properties":{"date":"2025-02-01","status":"liberated","name":"A"},
   "geometry":{"type":"Polygon","coordinates":[[[-25,34],[-24,34],[-24,35],[-25,34]]]}}
]}
```

Резервний прогноз для 22 міст на поточну годину — [MET Norway](https://api.met.no/weatherapi/locationforecast/2.0/documentation), CC BY 4.0. Вітер перераховано з м/с у км/год.
