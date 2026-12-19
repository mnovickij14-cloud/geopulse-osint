"use strict";
// Keep optional Tailwind utilities without resetting the custom dashboard styles.
if (window.tailwind) window.tailwind.config = {corePlugins: {preflight: false}};
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const TYPES = {
  air_alert: {label: "ПОВІТРЯНА ТРИВОГА", symbol: "△", color: "#f37d72"},
  movement: {label: "РУХ", symbol: "⇢", color: "#b69be9"},
  explosion: {label: "ВИБУХ", symbol: "✳", color: "#e8b969"},
  infrastructure: {label: "ІНФРАСТРУКТУРА", symbol: "ϟ", color: "#7cafe4"},
  info: {label: "ІНФОРМАЦІЯ", symbol: "i", color: "#b9f68d"},
};
const SEVERITY = {high: "ВИСОКА", medium: "СЕРЕДНЯ", low: "НИЗЬКА"};
const state = {mode: "demo", events: [], filtered: [], type: "", severity: "", hours: 24,
  search: "", selected: null, token: "", scanning: false, liveAvailable: false, coordinateSystem: "WGS84", ruler: false};
let map, markers, measureLayer, measurePoints = [], coordinateTimer, coordinateVersion = 0, loadVersion = 0;
const markerLookup = new Map();
const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
};
function toast(message, error = false) {
  const node = el("div", `toast${error ? " error" : ""}`, message);
  $("#toast-region").append(node);
  setTimeout(() => node.remove(), error ? 12000 : 6500);
}
function openDialog(id) { const d = $(id); if (!d.open) d.showModal(); }
async function api(path, body, signal) {
  const response = await fetch(path, {method: body === undefined ? "GET" : "POST", signal,
    headers: {...(body === undefined ? {} : {"Content-Type": "application/json"}),
      ...(state.token ? {Authorization: `Bearer ${state.token}`} : {})},
    ...(body === undefined ? {} : {body: JSON.stringify(body)})});
  let data;
  try { data = await response.json(); }
  catch { throw new Error("Сервер повернув неочікувану відповідь."); }
  if (!response.ok) {
    if (response.status === 401) openDialog("#settings-dialog");
    throw new Error(typeof data.detail === "string" ? data.detail : `Помилка запиту (${response.status})`);
  }
  return data;
}
function sourceLink(url, text) {
  try {
    const parsed = new URL(url);
    if (!["https:", "http:"].includes(parsed.protocol)) return el("span", "", "Посилання відсутнє");
    const a = el("a", "", text); a.href = parsed.href; a.target = "_blank"; a.rel = "noopener noreferrer";
    a.addEventListener("click", e => e.stopPropagation()); return a;
  } catch { return el("span", "", "Синтетичний приклад"); }
}
function utcTime(value) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleTimeString("uk-UA", {hour: "2-digit", minute: "2-digit", timeZone: "UTC"});
}
function hasCoordinates(event) { return Number.isFinite(event.lat) && Number.isFinite(event.lon); }
function initMap() {
  if (!window.L) {
    const warning = el("div", "map-error", "Не завантажилася бібліотека карти. Перевірте доступ до CDN. Стрічка й фільтри доступні.");
    $(".map-panel").append(warning); return;
  }
  map = L.map("map", {zoomControl: false, minZoom: 3, maxZoom: 16}).setView([48.65, 31.6], 6);
  L.control.zoom({position: "topright"}).addTo(map);
  let tileErrors = 0, tileWarning;
  const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    className: "dark-map-tiles", maxZoom: 19,
  }).addTo(map);
  tiles.on("tileerror", () => {
    tileErrors++;
    if (tileErrors === 6) {
      tileWarning = el("div", "map-error", "Підкладка карти недоступна. Маркери та координати працюють; перевірте інтернет.");
      $(".map-panel").append(tileWarning);
    }
  });
  tiles.on("tileload", () => { if (tileWarning) { tileWarning.remove(); tileWarning = null; } });
  markers = L.markerClusterGroup ? L.markerClusterGroup({showCoverageOnHover: false, maxClusterRadius: 36,
    iconCreateFunction: c => L.divIcon({html: String(c.getChildCount()), className: "marker-cluster", iconSize: [34, 34]})}) : L.layerGroup();
  markers.addTo(map); measureLayer = L.layerGroup().addTo(map);
  map.on("mousemove", trackCoordinates);
  map.on("click", e => { if (state.ruler) addMeasurePoint(e.latlng); });
  new ResizeObserver(() => map.invalidateSize()).observe($("#map"));
}
function trackCoordinates(e) {
  const {lat, lng} = e.latlng;
  const wgs = `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
  $("#cursor-coordinates").textContent = wgs;
  clearTimeout(coordinateTimer);
  const version = ++coordinateVersion;
  coordinateTimer = setTimeout(async () => {
    if (lat < -80 || lat > 84) return;
    try {
      const data = await api(`/api/coordinates?lat=${lat.toFixed(6)}&lon=${lng.toFixed(6)}`);
      if (version === coordinateVersion) {
        $("#cursor-coordinates").textContent = state.coordinateSystem === "WGS84" ? `${wgs} · ${data.mgrs}` : data.mgrs;
        $("#cursor-coordinates").title = `WGS84: ${wgs} / MGRS: ${data.mgrs}`;
      }
    } catch { if (version === coordinateVersion) $("#cursor-coordinates").textContent = `${wgs} · MGRS недоступний`; }
  }, 250);
}
function popup(event) {
  const node = el("div", "popup");
  node.append(el("div", "type-label", TYPES[event.event_type].label), el("h3", "", event.location_name || "Місце не визначене"),
    el("p", "", event.summary));
  if (hasCoordinates(event)) node.append(el("div", "popup-meta", `WGS84 ${event.lat.toFixed(4)}, ${event.lon.toFixed(4)}`),
    el("div", "popup-meta", `MGRS ${event.mgrs_coords || "—"} · сітка 1 км`));
  node.append(el("p", "popup-note", "Приблизний центр місцевості. Точне місце події не встановлено."),
    sourceLink(event.source_url, `${event.source_name} ↗`));
  return node;
}
function drawMarkers() {
  if (!markers) return;
  markers.clearLayers(); markerLookup.clear();
  for (const event of state.filtered.filter(hasCoordinates)) {
    const type = TYPES[event.event_type];
    const marker = L.marker([event.lat, event.lon], {
      title: `${event.location_name}: ${type.label}`, keyboard: true,
      icon: L.divIcon({className: `event-marker${state.selected === event.id ? " selected" : ""}`,
        // Only hardcoded category constants enter the icon HTML.
        html: `<div class="marker-core" style="--event-color:${type.color}"><span>${type.symbol}</span></div>`,
        iconSize: [30, 30], iconAnchor: [15, 15]}),
    }).bindPopup(popup(event));
    marker.on("click", () => { state.selected = event.id; highlightCards(); });
    markers.addLayer(marker); markerLookup.set(event.id, marker);
  }
}
function highlightCards() {
  $$(".event-card").forEach(card => card.classList.toggle("selected", Number(card.dataset.id) === state.selected));
}
function selectEvent(event) {
  state.selected = event.id; highlightCards();
  const marker = markerLookup.get(event.id);
  if (!marker || !map) { toast("Для цього повідомлення немає визначеної геолокації."); return; }
  const reveal = () => { map.flyTo(marker.getLatLng(), Math.max(map.getZoom(), 9), {duration: .6}); marker.openPopup(); };
  if (markers.zoomToShowLayer) markers.zoomToShowLayer(marker, reveal); else reveal();
  if (matchMedia("(max-width:620px)").matches) $(".map-panel").scrollIntoView({behavior: "smooth", block: "start"});
}
function drawFeed() {
  const feed = $("#event-feed"); feed.replaceChildren();
  if (!state.filtered.length) {
    const empty = el("div", "empty-state");
    empty.append(el("div", "empty-symbol", "⌖"), el("h2", "", state.events.length ? "Немає збігів" : "Поки без повідомлень"),
      el("p", "", state.events.length ? "Змініть фільтри або пошуковий запит." : state.mode === "demo" ? "Натисніть RUN DEMO SCAN, щоб завантажити навчальну вибірку." : "Натисніть RUN AI SCAN для перевірки відкритих джерел. Потрібен серверний API-ключ."));
    feed.append(empty); return;
  }
  const fragment = document.createDocumentFragment();
  for (const event of state.filtered) {
    const type = TYPES[event.event_type] || TYPES.info;
    const card = el("article", "event-card"); card.dataset.id = event.id; card.tabIndex = 0;
    card.setAttribute("aria-label", `${event.location_name || "Без геолокації"}. ${type.label}. Показати на карті`);
    card.style.setProperty("--event-color", type.color);
    const top = el("div", "card-top"), typeLabel = el("span", "type-label");
    typeLabel.append(el("span", "type-symbol", type.symbol), document.createTextNode(type.label));
    const time = el("time", "card-time", `${utcTime(event.published_at || event.created_at)} UTC`);
    time.dateTime = event.published_at || event.created_at;
    time.title = event.published_at ? `Час публікації: ${event.published_at}` : `Час отримання: ${event.created_at}. Час джерела невідомий.`;
    top.append(typeLabel, time);
    const location = el("div", "card-location", event.location_name || "Без геолокації");
    location.append(el("span", `severity-badge ${event.severity}`, SEVERITY[event.severity]));
    const source = el("div", "card-source");
    source.append(el("span", "", event.is_demo ? "DEMO / синтетичний запис" : event.source_name), sourceLink(event.source_url, "Джерело ↗"));
    card.append(top, location, el("p", "card-summary", event.summary),
      el("div", "card-coordinates", event.mgrs_coords ? `⌖ ${event.mgrs_coords} · приблизно, сітка 1 км` : "⌖ Координати не встановлені"), source);
    card.addEventListener("click", () => selectEvent(event));
    card.addEventListener("keydown", e => { if (e.target === card && ["Enter", " "].includes(e.key)) { e.preventDefault(); selectEvent(event); } });
    fragment.append(card);
  }
  feed.append(fragment); highlightCards();
}
function render() {
  const since = Date.now() - state.hours * 3600000, search = state.search.toLocaleLowerCase("uk-UA");
  state.filtered = state.events.filter(e => (!state.type || e.event_type === state.type)
    && (!state.severity || e.severity === state.severity)
    && new Date(e.published_at || e.created_at).getTime() >= since
    && `${e.summary} ${e.location_name || ""} ${e.region_name || ""}`.toLocaleLowerCase("uk-UA").includes(search));
  const count = state.filtered.length;
  const regions = new Map();
  state.filtered.forEach(e => { if (e.region_name) regions.set(e.region_name, (regions.get(e.region_name) || 0) + 1); });
  const located = state.filtered.filter(hasCoordinates).length;
  $("#total-count").textContent = String(count).padStart(2, "0");
  $("#high-count").textContent = String(state.filtered.filter(e => e.severity === "high").length).padStart(2, "0");
  $("#region-count").textContent = String(regions.size).padStart(2, "0");
  const top = [...regions].sort((a, b) => b[1] - a[1])[0];
  $("#top-region").textContent = top ? `${top[0]} · ${top[1]}` : "немає даних";
  $("#located-count").replaceChildren(document.createTextNode(String(count ? Math.round(located / count * 100) : 0).padStart(2, "0")), el("span", "metric-unit", "%"));
  $("#unlocated-count").textContent = `${count - located} без координат`;
  $("#time-metric").textContent = `за ${state.hours} ${state.hours === 1 ? "годину" : state.hours === 24 ? "години" : "годин"}`;
  $("#feed-count").textContent = count;
  $("#map-hint").hidden = state.events.length > 0 || state.mode === "live";
  drawFeed(); drawMarkers();
}
async function loadEvents() {
  const version = ++loadVersion, mode = state.mode;
  try {
    const result = await api(`/api/events?mode=${mode}&hours=24&limit=1000`);
    if (version !== loadVersion || mode !== state.mode) return;
    state.events = result.events; render();
    $("#last-updated").textContent = `Оновлення: ${utcTime(result.generated_at)} UTC`;
    if (result.possibly_truncated) toast("Показано до 1000 останніх повідомлень. Показники стосуються цієї вибірки.");
  } catch (error) { if (version === loadVersion) toast(error.message || "Не вдалося отримати події.", true); }
}
async function setMode(mode) {
  if (state.scanning || mode === state.mode) return;
  if (mode === "live" && !state.liveAvailable) { toast("LIVE не налаштований. Публічне DEMO працює без API-ключа."); return; }
  state.mode = mode; state.events = []; state.selected = null;
  $$("[data-mode]").forEach(b => b.classList.toggle("selected", b.dataset.mode === mode));
  $("#scan-label").textContent = mode === "demo" ? "RUN DEMO SCAN" : "RUN AI SCAN";
  $("#feed-footer-text").textContent = mode === "demo" ? "DEMO · вигадані повідомлення" : "LIVE · публічні повідомлення, не верифіковані";
  const badge = $("#map-mode-badge"); badge.classList.toggle("live", mode === "live");
  badge.replaceChildren(el("i", `tiny-dot ${mode === "demo" ? "amber" : "mint"}-bg`),
    document.createTextNode(mode === "demo" ? "DEMO DATA" : "PUBLIC SOURCES"),
    el("span", "", mode === "demo" ? "НЕ РЕАЛЬНІ ПОДІЇ" : "ПОТРЕБУЄ ПЕРЕВІРКИ"));
  render(); await loadEvents();
}
async function runScan() {
  if (state.scanning) return;
  state.scanning = true;
  const mode = state.mode;
  $("#scan-button").disabled = true; $("#demo-button").disabled = true;
  $$("[data-mode]").forEach(b => b.disabled = true);
  $("#scan-icon").classList.add("spinning"); $("#scan-label").textContent = "СКАНУВАННЯ…";
  try {
    const data = await api("/api/scan", {mode});
    toast(`${mode === "demo" ? "DEMO" : "AI scan"}: додано ${data.added}, повторів ${data.duplicates}, без координат ${data.unlocated}.`);
    if (data.errors?.length) toast(data.errors.join(" "), true);
    const unavailable = data.sources?.filter(s => s.status !== "ok");
    if (unavailable?.length) toast(`Частина джерел недоступна: ${unavailable.map(s => s.name).join(", ")}.`, true);
    await loadEvents(); fitMap();
  } catch (error) { toast(error.message || "Помилка сканування.", true); }
  finally {
    state.scanning = false; $("#scan-button").disabled = false; $("#demo-button").disabled = false;
    $$("[data-mode]").forEach(b => b.disabled = b.dataset.mode === "live" && !state.liveAvailable); $("#scan-icon").classList.remove("spinning");
    $("#scan-label").textContent = state.mode === "demo" ? "RUN DEMO SCAN" : "RUN AI SCAN";
  }
}
async function showBrief() {
  if ($("#brief-button").disabled) return;
  const mode = state.mode;
  openDialog("#brief-dialog"); $("#brief-content").textContent = "Готуємо зведення…";
  $("#brief-subtitle").textContent = `${mode.toUpperCase()} · до 15 останніх повідомлень за 6 годин · незалежно від фільтрів карти`;
  $("#brief-button").disabled = true;
  try {
    const data = await api("/api/brief", {mode, hours: 6});
    $("#brief-content").textContent = data.brief;
    $("#brief-subtitle").textContent = `${mode.toUpperCase()} · ${data.event_count} повідомлень за ${data.hours} годин · ${data.model || "локальний демозвіт"} · ${utcTime(data.generated_at)} UTC`;
  } catch (error) { $("#brief-content").textContent = error.message || "Помилка зведення."; }
  finally { $("#brief-button").disabled = false; }
}
async function showSources() {
  openDialog("#sources-dialog"); const container = $("#sources-content"); container.textContent = "Завантаження…";
  try {
    const data = await api("/api/status"); container.replaceChildren();
    const names = {ok: "ДОСТУПНЕ", empty: "ПОРОЖНЬО", error: "НЕДОСТУПНЕ", not_scanned: "НЕ ПЕРЕВІРЕНО"};
    for (const source of data.sources) {
      const row = el("div", "source-row"), name = el("div", "", source.name);
      name.append(sourceLink(source.url, source.url));
      row.append(name, el("span", `source-status ${source.status}`, `${names[source.status] || source.status} · ${source.count}`)); container.append(row);
    }
    container.append(el("div", "system-detail", `Claude: ${data.ai_configured ? "ключ налаштовано (дійсність не перевірена)" : "ключ не налаштовано"}\nМодель: ${data.model}\nГеокодування: Nominatim, кеш, приблизний центр місцевості.\nДжерела перевіряються під час реального сканування. Автооновлення не ввімкнено.`));
    container.lastChild.style.whiteSpace = "pre-line";
  } catch (error) { container.textContent = error.message; }
}
function fitMap() {
  if (!map) return;
  const coords = state.filtered.filter(hasCoordinates).map(e => [e.lat, e.lon]);
  if (coords.length) map.fitBounds(L.latLngBounds(coords), {paddingTopLeft: [65, 125], paddingBottomRight: [65, 130], maxZoom: 9});
  else map.setView([48.65, 31.6], 6);
}
function toggleRuler(force) {
  state.ruler = typeof force === "boolean" ? force : !state.ruler;
  $("#ruler-button").setAttribute("aria-pressed", String(state.ruler));
  $("#ruler-hint").hidden = !state.ruler;
  if (map) map.getContainer().style.cursor = state.ruler ? "crosshair" : "";
  if (!state.ruler) { measurePoints = []; measureLayer?.clearLayers(); }
}
function addMeasurePoint(point) {
  if (measurePoints.length === 2) { measurePoints = []; measureLayer.clearLayers(); }
  measurePoints.push(point);
  L.circleMarker(point, {radius: 4, color: "#b9f68d", fillOpacity: 1}).addTo(measureLayer);
  if (measurePoints.length === 2) {
    const distance = map.distance(...measurePoints);
    const text = distance < 1000 ? `${distance.toFixed(0)} м` : `${(distance / 1000).toFixed(2)} км`;
    L.polyline(measurePoints, {color: "#b9f68d", weight: 2, dashArray: "5,6"}).addTo(measureLayer)
      .bindTooltip(text, {permanent: true, direction: "center", className: "distance-label"}).openTooltip();
    $("#ruler-hint").textContent = `${text} по прямій · Клік — новий вимір · Esc — завершити`;
  } else $("#ruler-hint").textContent = "Оберіть другу точку · Esc — завершити";
}
function exportGeoJSON() {
  const features = state.filtered.filter(hasCoordinates).map(e => ({type: "Feature", geometry: {type: "Point", coordinates: [e.lon, e.lat]},
    properties: {id: e.id, summary: e.summary, event_type: e.event_type, severity: e.severity,
      location_name: e.location_name, mgrs: e.mgrs_coords, published_at: e.published_at, source_url: e.source_url,
      is_demo: Boolean(e.is_demo), accuracy: "area_centroid_not_incident_location"}}));
  if (!features.length) { toast("У вибірці немає подій із координатами."); return; }
  const blob = new Blob([JSON.stringify({type: "FeatureCollection", features}, null, 2)], {type: "application/geo+json"});
  const url = URL.createObjectURL(blob), a = document.createElement("a");
  a.href = url; a.download = `geopulse-${state.mode}-${new Date().toISOString().slice(0, 10)}.geojson`;
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
$("#scan-button").addEventListener("click", runScan);
$("#demo-button").addEventListener("click", runScan);
$("#brief-button").addEventListener("click", showBrief);
$("#nav-brief").addEventListener("click", showBrief);
$("#nav-sources").addEventListener("click", showSources);
$("#nav-settings").addEventListener("click", () => openDialog("#settings-dialog"));
$("#nav-map").addEventListener("click", () => $(".map-panel").scrollIntoView({behavior: "smooth"}));
$("#refresh-button").addEventListener("click", loadEvents);
$("#fit-map").addEventListener("click", fitMap);
$("#ruler-button").addEventListener("click", () => { if (map) toggleRuler(); else toast("Карта недоступна.", true); });
$("#export-button").addEventListener("click", exportGeoJSON);
$("#coordinate-toggle").addEventListener("click", () => {
  state.coordinateSystem = state.coordinateSystem === "WGS84" ? "MGRS" : "WGS84";
  $("#coordinate-system").textContent = state.coordinateSystem;
});
$$("[data-mode]").forEach(b => b.addEventListener("click", () => setMode(b.dataset.mode)));
$$("[data-type]").forEach(b => b.addEventListener("click", () => {
  state.type = b.dataset.type; $$("[data-type]").forEach(t => t.classList.toggle("selected", t === b)); render();
}));
$("#severity").addEventListener("change", e => { state.severity = e.target.value; render(); });
$("#hours").addEventListener("change", e => { state.hours = Number(e.target.value); render(); });
$("#search").addEventListener("input", e => { state.search = e.target.value.trim(); render(); });
$$(".close-dialog").forEach(b => b.addEventListener("click", () => b.closest("dialog").close()));
$$("dialog").forEach(d => d.addEventListener("click", e => { if (e.target === d) { const r = d.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) d.close(); } }));
$("#token-form").addEventListener("submit", e => {
  e.preventDefault(); state.token = $("#access-token").value.trim(); $("#access-token").value = "";
  $("#settings-dialog").close(); toast("Токен застосовано для поточної вкладки.");
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape") toggleRuler(false);
  if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName) && !$$("dialog").some(d => d.open)) { e.preventDefault(); $("#search").focus(); }
});
function updateClock() { $("#clock").textContent = `${new Date().toLocaleTimeString("uk-UA", {timeZone: "UTC"})} UTC`; }
async function loadCapabilities() {
  try {
    const data = await api("/api/status");
    state.liveAvailable = data.live_enabled === true;
  } catch { state.liveAvailable = false; }
  const liveButton = $("[data-mode=live]");
  liveButton.disabled = state.scanning || !state.liveAvailable;
  liveButton.title = state.liveAvailable ? "LIVE запити можуть потребувати APP_TOKEN" : "DEMO працює без ключа; LIVE має налаштувати адміністратор";
}
updateClock(); setInterval(updateClock, 1000);
// Reapply time filters as events age; no implicit scraping or paid calls.
setInterval(render, 60000);
initMap(); render(); loadEvents(); loadCapabilities();
