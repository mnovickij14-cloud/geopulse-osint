# GeoPulse OSINT

**Public-source news → Claude extraction → approximate geocoding → a dark geospatial dashboard.**

A local-first portfolio MVP built with Python, FastAPI, SQLite, Anthropic Claude, Nominatim and Leaflet. English documentation is followed by Ukrainian instructions.

## Quick start

Python **3.10+**; verified on **Python 3.15, macOS arm64**. Use a virtual environment. A network connection is required to install packages and load map/CDN assets.

```bash
cd geopulse-osint
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
# Add your Anthropic API key to .env for LIVE mode.
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**. The dashboard defaults to **DEMO** and is populated automatically with 12 clearly labeled synthetic fixtures, including one deliberately unlocated record. Demo mode requires no API key, scraping or geocoder calls; MGRS conversion and the demo brief run locally. Startup and explicit demo scans are idempotent. Stale synthetic timestamps are refreshed on demo reads so the portfolio remains populated; live timestamps are never changed.

For real data, configure `ANTHROPIC_API_KEY`, restart the server, select **LIVE**, and click **RUN AI SCAN**. Your own key and API credits are required; a chat subscription does not supply API credits. Live mode never silently substitutes demo records. API docs: **http://127.0.0.1:8000/docs**.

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

For local LIVE, set `ANTHROPIC_API_KEY` in your ignored `.env` and restart. On Render, add `ANTHROPIC_API_KEY` and a separate strong `APP_TOKEN` through **Environment**, leaving `PUBLIC_DEMO=true`. Both are required to enable LIVE there. Enter only APP_TOKEN through the dashboard access settings; the Anthropic key stays server-side. LIVE scan/brief requests require the bearer token. Public DEMO remains usable without it. Even if a key is accidentally configured without a token, public LIVE requests fail closed before scraping or Claude calls. Status reports whether LIVE is available; the browser disables its mode button otherwise.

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
6. Відкрийте http://127.0.0.1:8000. **DEMO** одразу показує 12 синтетичних записів; ключ не потрібен. Для відкритих джерел оберіть **LIVE → RUN AI SCAN**.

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
