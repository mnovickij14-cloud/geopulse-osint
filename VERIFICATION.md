# Verification record

Date: 2026-12-19 (Europe/Kyiv). Follow-up verification after the user installed dependencies and started the server from Terminal.

## GitHub / Render readiness — 0.2.0

- Full suite after deployment changes: **24 tests passed, 1 existing Starlette deprecation warning**. JavaScript syntax check passed.
- Fresh startup and restart seed exactly 12 synthetic records without duplicate rows. Stale demo timestamps refresh without changing live records.
- Public mode rejects LIVE requests before collection or paid AI if APP_TOKEN is absent; configured LIVE requires the correct bearer token. Demo scan/brief stay public and make no external calls. Both authenticated and local ingestion are covered with mocks.
- HTTPS browser origins behind a Render HTTP reverse proxy and invalid/cross-site origins are tested. Health check returns success without external API access.
- Added free Python Web Service Blueprint, runtime selection, ephemeral DB path and PORT-based startup. Blueprint settings were checked against Render documentation; no remote build or deployment has been performed.
- Repository candidates were scanned for Anthropic key patterns and the actual local key without printing it. .env.example has an empty key. git check-ignore verified secret/config copies, DB extensions/sidecars, caches, virtual environments and macOS metadata are excluded.

## Automated checks

- Full suite: **18 tests passed, 1 deprecation warning**. The user supplied a successful Terminal log; the agent independently reran the suite using the installed virtual environment with temporary test storage and cache writes disabled.
- Runtime: Python 3.15, macOS arm64. Exact package versions are recorded in `requirements.lock.txt`.
- Warning: Starlette warns that its current httpx TestClient integration is deprecated in favor of httpx2. It does not prevent tests or the server from running.
- Python syntax compilation and JavaScript syntax checks passed.
- All 42 directly referenced HTML IDs exist; 44 HTML IDs are unique.

## Browser checks against the actual FastAPI server

- Dashboard opened at http://127.0.0.1:8000.
- DEMO scan inserted 12 synthetic records: 11 approximately located, one intentionally unlocated. The local demo report generated successfully.
- Category filter: two alert records. Searching Kyiv: one matching record. Selecting the card opened its map popup with WGS84 and MGRS.
- LIVE scan completed successfully using the locally configured Anthropic key and claude-haiku-5-5.
- All three sources returned 15 candidate messages each. The bounded scan stored **8 relevant live records: 5 located, 3 unresolved**. Unresolved records stayed in the feed without arbitrary map markers.
- A real Claude brief was generated from the eight live records, with stored event IDs and publication-time caveats. This verifies API key, model access and structured extraction for this run.
- Cursor tracking displayed WGS84 plus an MGRS string returned by the real server.
- The two-click ruler displayed a straight-line measurement; Escape cleared it.
- GeoJSON export downloaded successfully and was parsed: FeatureCollection, five live Point features, source/provenance metadata and explicit area-centroid accuracy.

## Fix applied during browser verification

The original CARTO URL returned visible API-key placeholder tiles despite successful image loading. Version 0.1.1 uses OpenStreetMap standard HTTPS tiles, darkened at the tile layer using CSS. The actual map and attribution were visually verified afterward. Static asset URLs carry a version suffix to avoid stale JS/CSS. The three corrected frontend files were copied into the user's running Desktop project and verified there.

## Remaining limits

- These checks verify one local session, not continuous source availability or independent factual correctness of news.
- Markers identify approximate area centroids; incident-level accuracy is not claimed.
- Public deployment, multi-user access, prolonged load, retention and automatic background scheduling have not been verified.
- External source formats, API access and tile-service conditions can change.
- The agent shell cannot access external networks or bind a server. The user started the server; browser tools verified it. Terminal-app control was blocked by the computer-use tool.
- API keys, .env, databases and exported live data are excluded from the source archive.

## GeoPulse 2.0.0 upgrade — 2026-12-19

- All 24 pre-existing tests preserved and passing after the additive migration.
- Full suite at this checkpoint: **58 passed**, one existing Starlette/httpx deprecation
  warning. Executed with Python 3.15 from the existing local virtual environment;
  temporary databases isolated under `/tmp`, no API credits used by tests.
- `node --check frontend/app.js`: passed.
- New Vision requests tested with a mocked Anthropic transport, including image-before-text
  ordering, JSON schema validation and incomplete responses. No real image was transmitted
  to Anthropic during this automated verification. A configured model's live Vision/OCR
  accuracy remains account- and document-dependent.
- Numeric spatial tests compare ellipsoidal segment lengths/azimuths and all sampled
  buffer radii to GeographicLib, including coincident points. MGRS resolution and
  grid-centre semantics checked separately from source verification.

- Local Chrome smoke test completed: 12 records before Preview, still 12 after Preview,
  13 only after confirmation; saved WGS84/MGRS and separate source/geodata badges shown.
- Civil Q&A for Kyiv returned two same-mode references and highlighted both cards.
- Two-/three-point ruler displayed ellipsoidal total distance and last-segment true
  azimuth; 5/15 km buffer polygons rendered. SVG/classic style switch worked.
- Switched to existing LIVE records and back without scraping or paid calls; original
  saved LIVE data remained available after migration. Tested on localhost, not Render v2.
- Browser verification found a sentence-final punctuation bug in decimal coordinates;
  fixed and covered by a new regression test.
- Final additional regressions: compatible coarse MGRS/text WGS84 references retain the more precise supplied coordinate; LIVE scan preserves the new civil environmental category. Full suite: **58 passed**.
