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
const state = {view:"news",mode: "demo", events: [], filtered: [], type: "", severity: "", hours: 24,
  search: "", selected: null, token: "", scanning: false, liveAvailable: true, coordinateSystem: "WGS84", ruler: false, category: "", markerStyle: "svg", highlighted: new Set(), buffer: false};
let map, markers, measureLayer, bufferLayer, measurePoints = [], coordinateTimer, coordinateVersion = 0, loadVersion = 0;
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
  } catch { return el("span", "", "Без зовнішнього посилання"); }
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
  markers.addTo(map); measureLayer = L.layerGroup().addTo(map); bufferLayer = L.layerGroup().addTo(map);
  map.on("mousemove", trackCoordinates);
  map.on("click", e => { if (v3.drawing) addPolygonPoint(e.latlng); else if (state.ruler) addMeasurePoint(e.latlng); else if (state.buffer) addBuffer(e.latlng); });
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
  node.append(el("div", "type-label", categoryFor(event).label), el("h3", "", event.location_name || "Місце не визначене"),
    el("p", "", event.summary));
  if (hasCoordinates(event)) node.append(el("div", "popup-meta", `WGS84 ${event.lat.toFixed(6)}, ${event.lon.toFixed(6)}`),
    el("div", "popup-meta", `MGRS ${event.mgrs_coords || "—"}`));
  node.append(correlationBadge(event), qualityBadges(event), el("p", "popup-note", geoNote(event)), el("p", "popup-note", event.source_note || "Джерело незалежно не перевірено."),
    sourceLink(event.source_url, `${event.source_name} ↗`));
  return node;
}
function drawMarkers() {
  if (!markers) return;
  markers.clearLayers(); markerLookup.clear();
  for (const event of state.filtered.filter(hasCoordinates)) {
    const type = categoryFor(event);
    const marker = L.marker([event.lat, event.lon], {
      title: `${event.location_name}: ${type.label}`, keyboard: true,
      icon: L.divIcon({className: `event-marker${state.selected === event.id || state.highlighted.has(event.id) ? " selected" : ""}`,
        // Only hardcoded category constants enter the icon HTML.
        html: markerHTML(type),
        iconSize: [30, 30], iconAnchor: [15, 15]}),
    }).bindPopup(popup(event));
    marker.on("click", () => { state.selected = event.id; highlightCards(); });
    markers.addLayer(marker); markerLookup.set(event.id, marker);
  }
}
function highlightCards() {
  $$(".event-card").forEach(card => card.classList.toggle("selected", Number(card.dataset.id) === state.selected || state.highlighted.has(Number(card.dataset.id))));
}
function selectEvent(event) {
  state.selected = event.id; highlightCards();
  const marker = markerLookup.get(event.id);
  if (!marker || !map) { toast("Для цього повідомлення немає визначеної геолокації."); return; }
  // Open an independent popup even when two records share a clustered coordinate.
  map.stop();
  map.flyTo(marker.getLatLng(), Math.min(map.getMaxZoom(), Math.max(map.getZoom(), 9)), {duration: .6});
  L.popup({autoPan:false}).setLatLng(marker.getLatLng()).setContent(popup(event)).openOn(map);
  if (matchMedia("(max-width:620px)").matches) $(".map-panel").scrollIntoView({behavior: "smooth", block: "start"});
}
function drawFeed() {
  const feed = $("#event-feed"); feed.replaceChildren();
  if (!state.filtered.length) {
    const empty = el("div", "empty-state");
    empty.append(el("div", "empty-symbol", "⌖"), el("h2", "", state.events.length ? "Немає збігів" : "Поки без повідомлень"),
      el("p", "", state.events.length ? "Змініть фільтри, інтервал часу або вкладку." : state.mode === "demo" ? "Натисніть RUN DEMO SCAN, щоб завантажити навчальну вибірку." : "Зачекайте на оновлення або натисніть «Оновити LIVE»."));
    feed.append(empty); return;
  }
  const fragment = document.createDocumentFragment();
  for (const event of state.filtered) {
    const type = categoryFor(event);
    const card = el("article", "event-card"); card.dataset.id = event.id; card.tabIndex = 0;
    card.setAttribute("aria-label", `${event.location_name || "Без геолокації"}. ${type.label}. Показати на карті`);
    card.style.setProperty("--event-color", type.color);
    const top = el("div", "card-top"), typeLabel = el("span", "type-label");
    typeLabel.append(el("span", "type-symbol", type.symbol), document.createTextNode(type.label));
    const time = el("time", "card-time", `${utcTime(event.published_at || event.created_at)} UTC`);
    time.dateTime = event.published_at || event.created_at;
    time.title = event.published_at ? `Час публікації: ${event.published_at}` : `Час отримання: ${event.created_at}. Час джерела невідомий.`;
    top.append(typeLabel, time);
    if (state.mode === "live" && event.raw_text?.startsWith("RSS ")) {
      card.classList.add("headline-card");
      card.append(top, el("h3","headline",event.summary));
      if (hasCoordinates(event)) card.append(el("div","headline-place","⌖ "+event.location_name+" · центр міста"));
      const line = el("div","card-source");
      line.append(el("span","",event.source_name),sourceLink(event.source_url,"Читати ↗"));
      card.append(line);
      const activate = () => hasCoordinates(event) ? selectEvent(event) : line.querySelector("a")?.click();
      card.setAttribute("aria-label",event.summary + (hasCoordinates(event) ? ". Показати місто" : ". Читати джерело"));
      card.onclick = activate;
      card.onkeydown = e => { if (e.target===card && ["Enter"," "].includes(e.key)) { e.preventDefault(); activate(); } };
      fragment.append(card);
      continue;
    }
    const location = el("div", "card-location", event.location_name || "Без геолокації");
    location.append(el("span", `severity-badge ${event.severity}`, SEVERITY[event.severity]));
    const source = el("div", "card-source");
    source.append(el("span", "", event.is_demo ? "DEMO / синтетичний запис" : event.source_name), sourceLink(event.source_url, "Джерело ↗"));
    card.append(top, location, el("p", "card-summary", event.summary),
      el("div", "card-coordinates", event.mgrs_coords ? `⌖ ${event.mgrs_coords}` : "⌖ Координати не встановлені"), qualityBadges(event), correlationBadge(event), source);
    card.addEventListener("click", () => selectEvent(event));
    card.addEventListener("keydown", e => { if (e.target === card && ["Enter", " "].includes(e.key)) { e.preventDefault(); selectEvent(event); } });
    fragment.append(card);
  }
  feed.append(fragment); highlightCards();
}
function splitFeed(events) {
  const news = [], weather = [];
  for (const event of events) {
    const forecast = ["Open-Meteo", "MET Norway"].includes(event.source_name);
    (forecast ? weather : news).push(event);
  }
  return {news, located: news.filter(hasCoordinates), weather};
}
function render() {
  const since = Date.now() - state.hours * 3600000, search = state.search.toLocaleLowerCase("uk-UA");
  const matches = state.events.filter(e => (!state.type || e.event_type === state.type)
    && (!v3.fence || !v3.fenceEnabled || v3.fenceIds.has(e.id))
    && (!state.category || categoryFor(e).key === state.category)
    && (!state.severity || e.severity === state.severity)
    && new Date(e.published_at || e.created_at).getTime() >= since
    && `${e.summary} ${e.location_name || ""} ${e.region_name || ""}`.toLocaleLowerCase("uk-UA").includes(search));
  state.filtered = matches;
  if (state.mode === "live") {
    const groups = splitFeed(matches);
    state.filtered = groups[state.view];
    $$("[data-view]").forEach(button => {
      button.querySelector("b").textContent = groups[button.dataset.view].length;
      button.setAttribute("aria-pressed", String(button.dataset.view === state.view));
    });
    $("#feed-footer-text").textContent = state.view === "weather"
      ? "Прогноз для міст · Open-Meteo / MET Norway"
      : groups.news.length + " новин · " + groups.located.length + " з містом · решта лише у стрічці";
  }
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
  drawFeed(); drawMarkers(); drawHeatmap();
}
async function loadEvents() {
  const version = ++loadVersion, mode = state.mode;
  try {
    const result = await api(`/api/events?mode=${mode}&hours=48&limit=1000`);
    if (version !== loadVersion || mode !== state.mode) return;
    state.events = result.events; render(); refreshSpatialContext();
    $("#last-updated").textContent = `Оновлення: ${utcTime(result.generated_at)} UTC`;
    if (result.possibly_truncated) toast("Показано до 1000 останніх повідомлень. Показники стосуються цієї вибірки.");
  } catch (error) { if (version === loadVersion) toast(error.message || "Не вдалося отримати події.", true); }
}
async function setMode(mode) {
  if (state.scanning || mode === state.mode) return;
  civilRequest?.abort();
  state.view = "news";
  $("#live-tabs").hidden = mode !== "live";
  $(".feed-section-label").hidden = mode === "live";
  $("#event-feed").scrollTop = 0;
  $("#public-health").hidden = mode !== "live";
  $("#ai-extra").hidden = mode !== "live" || !state.aiEnabled;
  $("#zones-label").textContent = mode === "demo" ? "Зони контролю" : "Громади · архів статусів";
  closeZones();
  resetV3Mode();
  map?.stop(); map?.closePopup();
  state.mode = mode; state.events = []; state.selected = null; state.highlighted.clear(); $("#ask-result").replaceChildren(); $("#brief-content").textContent="";
  $$("[data-mode]").forEach(b => b.classList.toggle("selected", b.dataset.mode === mode));
  $("#scan-label").textContent = mode === "demo" ? "RUN DEMO SCAN" : "ОНОВИТИ LIVE";
  $("#feed-footer-text").textContent = mode === "demo" ? "DEMO · вигадані повідомлення" : "LIVE · публічні повідомлення, не верифіковані";
  const badge = $("#map-mode-badge"); badge.classList.toggle("live", mode === "live");
  badge.replaceChildren(el("i", `tiny-dot ${mode === "demo" ? "amber" : "mint"}-bg`),
    document.createTextNode(mode === "demo" ? "DEMO DATA" : "PUBLIC SOURCES"),
    el("span", "", mode === "demo" ? "НЕ РЕАЛЬНІ ПОДІЇ" : "ПОТРЕБУЄ ПЕРЕВІРКИ"));
  render();
  if (mode === "live") {
    loadEvents();
    await refreshCivil();
  } else await loadEvents();
}
let civilRequest;
async function refreshCivil() {
  if (state.mode !== "live" || state.scanning) return;
  civilRequest?.abort();
  const {signal} = civilRequest = new AbortController();
  const badge = $("#public-health");
  badge.textContent = "Перевіряю джерела…";
  try {
    const data = await api("/api/public/refresh", {}, signal);
    if (signal.aborted) return;
    const failed = data.sources.filter(s => s.status === "error");
    const count = data.sources.filter(s=>s.count>0).length;
    badge.dataset.warning = Boolean(failed.length || !count || data.archive==="offline");
    badge.textContent = "Джерела · " + utcTime(data.checked) + " UTC · " +
      (count ? count + " з даними · " + failed.length + " недоступні ↗" : "Немає свіжих даних · показано кеш") +
      (data.archive==="offline" ? " · архів офлайн" : "");
  } catch (error) {
    if (signal.aborted) return;
    badge.dataset.warning = "true";
    badge.textContent = "Помилка оновлення · показано кеш · " + error.message;
  }
  if (!signal.aborted && state.mode==="live") await loadEvents();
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
    $("#scan-label").textContent = state.mode === "demo" ? "RUN DEMO SCAN" : "ОНОВИТИ LIVE";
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
    if (mode !== state.mode) return;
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
    const archive = {postgres:"PostgreSQL", sqlite:"SQLite · тимчасово на Render", offline:"PostgreSQL недоступний, локальна черга"};
    container.append(el("p","", "Публічний LIVE · " + (data.checked || "ще не перевірено") + " · " + archive[data.archive]));
    for (const source of [...data.civil_sources, ...data.sources.map(s=>({...s,name:"AI · "+s.name}))]) {
      const row = el("div", "source-row"), name = el("div", "", source.name);
      name.append(sourceLink(source.url, source.url));
      row.append(name, el("span", `source-status ${source.status}`, `${names[source.status] || source.status} · ${source.count} ${source.reason || source.latest || ""}`)); container.append(row);
    }
    container.append(el("div", "system-detail", `Claude: ${data.ai_configured ? "ключ налаштовано (дійсність не перевірена)" : "ключ не налаштовано"}\nМодель: ${data.model}\nГеокодування: Nominatim, кеш, приблизний центр місцевості.\nВідкрита вкладка LIVE оновлюється кожні 10 хв. Погода © Open-Meteo / MET Norway (CC BY 4.0). Порожньо означає відсутність свіжих збігів. Claude запускається вручну.`));
    container.lastChild.style.whiteSpace = "pre-line";
  } catch (error) { container.textContent = error.message; }
}
function fitMap() {
  if (!map) return;
  map.stop(); map.closePopup();
  const coords = state.filtered.filter(hasCoordinates).map(e => [e.lat, e.lon]);
  if (coords.length) map.fitBounds(L.latLngBounds(coords), {paddingTopLeft: [65, 125], paddingBottomRight: [65, 130], maxZoom: 9});
  else map.setView([48.65, 31.6], 6);
}
function toggleRuler(force) {
  stopPolygonDrawing();
  ++measureVersion;
  if (state.buffer) toggleBuffer(false);
  state.ruler = typeof force === "boolean" ? force : !state.ruler;
  $("#ruler-button").setAttribute("aria-pressed", String(state.ruler));
  $("#ruler-hint").hidden = !state.ruler;
  if(state.ruler) $("#ruler-hint").textContent="Оберіть дві точки на карті · Esc — завершити";
  if (map) map.getContainer().style.cursor = state.ruler ? "crosshair" : "";
  if (!state.ruler) { measurePoints = []; measureLayer?.clearLayers(); clearElevation(); }
}
let measureVersion=0;
async function addMeasurePoint(point) {
  if (measurePoints.length>=100) { toast("Максимум 100 точок. Завершіть вимір клавішею Esc."); return; }
  measurePoints.push(point);
  const version=++measureVersion;
  measureLayer.clearLayers();
  measurePoints.forEach(p=>L.circleMarker(p,{radius:4,color:"#b9f68d",fillOpacity:1}).addTo(measureLayer));
  if (measurePoints.length<2) { $("#ruler-hint").textContent="Оберіть наступну точку · Esc — очистити"; return; }
  L.polyline(measurePoints,{color:"#b9f68d",weight:2,dashArray:"5,6"}).addTo(measureLayer);
  try {
    const result=await api("/api/measure",{points:measurePoints.map(p=>({lat:p.lat,lon:p.lng}))});
    if (version!==measureVersion || !state.ruler) return;
    const last=result.segments.at(-1), azimuth=last.initial_azimuth_deg;
    requestElevation();
    $("#ruler-hint").textContent=`WGS84 · Разом ${result.distance_km.toFixed(3)} км / ${result.distance_m.toFixed(1)} м · Останній сегмент: ${azimuth===null?"азимут не визначений":azimuth.toFixed(2)+"° істинний початковий азимут"} · ${measurePoints.length} точок · Клік — продовжити · Esc — очистити`;
  } catch(error) { if(version===measureVersion) toast(error.message,true); }
}
function exportGeoJSON() { openDialog("#gis-export-dialog"); }
const CATEGORIES = {
  transport:{key:"transport",label:"ЛОГІСТИКА / ТРАНСПОРТ",symbol:"⇢",color:"#c4a7f2",path:'<path d="M3 6h12v10H3zM15 10h4l3 4v2h-7M6 6v5h6V6"/><circle cx="7" cy="18" r="2"/><circle cx="18" cy="18" r="2"/>'},
  infrastructure:{key:"infrastructure",label:"ЕНЕРГЕТИКА / ІНФРАСТРУКТУРА",symbol:"ϟ",color:"#8fc3f5",path:'<path d="M13 2 5 13h6l-1 9 9-13h-6z"/>'},
  emergency:{key:"emergency",label:"НАДЗВИЧАЙНІ ПОДІЇ",symbol:"!",color:"#ff998d",path:'<path d="m12 3 10 18H2zM12 9v5M12 17v1"/>'},
  environment:{key:"environment",label:"ПОГОДА / ДОВКІЛЛЯ",symbol:"≈",color:"#72d7c6",path:'<path d="M3 17c4-7 8 7 12 0s5 1 7 0M4 12c3-6 7 5 10 0s6 0 8-1M12 3c-4 0-6 3-5 6 4 1 8-2 5-6z"/>'},
  monitoring:{key:"monitoring",label:"ЗАГАЛЬНИЙ МОНІТОРИНГ",symbol:"i",color:"#c5ed9e",path:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7v1"/>'}
};
function categoryFor(event) {
  const fallback={movement:"transport",infrastructure:"infrastructure",air_alert:"emergency",explosion:"emergency",info:"monitoring"};
  return CATEGORIES[event.category] || CATEGORIES[fallback[event.event_type]] || CATEGORIES.monitoring;
}
function markerHTML(type) {
  // Hardcoded SVG paths only; source text is always rendered with textContent.
  return `<div class="marker-core" style="--event-color:${type.color}">${state.markerStyle==="classic"?`<span>${type.symbol}</span>`:`<svg viewBox="0 0 24 24" aria-hidden="true">${type.path}</svg>`}</div>`;
}
const QUALITY={high:"Висока",medium:"Середня",approximate:"Приблизна"};
function qualityBadges(event) {
  const node=el("div","quality-badges");
  node.append(el("span",`quality-badge ${event.source_confidence || "approximate"}`,`Джерело: ${QUALITY[event.source_confidence] || "Приблизна"}`),
    el("span",`quality-badge ${event.geo_accuracy || "approximate"}`,`Геодані: ${hasCoordinates(event)?QUALITY[event.geo_accuracy] || "Приблизна":"Не визначено"}`));
  node.title=`Оцінка джерела — користувацька, не незалежна верифікація. ${geoNote(event)}`;
  return node;
}
function geoNote(event) {
  if (!hasCoordinates(event)) return "Координати не встановлені.";
  if(event.geocode_status==="area_centroid") return "Приблизний центр населеного пункту. MGRS: сітка 1 км. Місце події не виміряне.";
  return `Явно наведені координати; ${event.coordinate_format || "WGS84"}. Роздільність запису ≈ ${event.coordinate_resolution_m?.toFixed(2) || "невідома"} м; фактична точність та зв’язок із подією не підтверджені.`;
}
function toggleBuffer(force) {
  stopPolygonDrawing();
  ++bufferVersion;
  state.buffer=typeof force==="boolean"?force:!state.buffer;
  if(state.buffer && state.ruler) { state.ruler=false; ++measureVersion; measurePoints=[]; measureLayer?.clearLayers(); clearElevation(); $("#ruler-hint").hidden=true; $("#ruler-button").setAttribute("aria-pressed","false"); }
  $("#buffer-controls").hidden=!state.buffer;
  $("#buffer-button").setAttribute("aria-pressed",String(state.buffer));
  if(map) map.getContainer().style.cursor=state.buffer||state.ruler?"crosshair":"";
}
let bufferVersion=0;
async function addBuffer(point) {
  const radii=$$("input[name=radius]:checked").map(i=>Number(i.value));
  const custom=$("#custom-radius").value;
  if(custom) radii.push(Number(custom));
  if(!radii.length || radii.some(r=>!Number.isFinite(r)||r<=0||r>1000)) { toast("Оберіть радіус у межах 0.001–1000 км.",true); return; }
  const version=++bufferVersion;
  $("#buffer-result").textContent="Обчислення зони…";
  try {
    const data=await api("/api/buffer",{center:{lat:point.lat,lon:point.lng},radii_km:radii});
    if(version!==bufferVersion || !state.buffer) return;
    v3.bufferFeatures=data.features;
    bufferLayer.clearLayers();
    L.geoJSON(data,{style:{color:"#91c9f7",weight:1.5,fillOpacity:.035,dashArray:"6,5"},onEachFeature:(feature,layer)=>layer.bindTooltip(`${feature.properties.radius_km} км · геометричний буфер WGS84`)}).addTo(bufferLayer);
    L.circleMarker(point,{radius:4,color:"#91c9f7",fillOpacity:1}).addTo(bufferLayer);
    $("#buffer-result").textContent=`Центр ${point.lat.toFixed(5)}, ${point.lng.toFixed(5)} · ${[...new Set(radii)].sort((a,b)=>a-b).join(" / ")} км`;
  }catch(error){ if(version===bufferVersion) {$("#buffer-result").textContent="Не вдалося побудувати зону.";toast(error.message,true);} }
}
$("#buffer-button").addEventListener("click",()=>map?toggleBuffer():toast("Карта недоступна.",true));
$("#clear-buffers").addEventListener("click",()=>{++bufferVersion;v3.bufferFeatures=[];bufferLayer?.clearLayers();$("#buffer-result").textContent="Зони очищено.";});
$("#buffer-controls").addEventListener("submit",e=>e.preventDefault());
$("#category").addEventListener("change",e=>{state.category=e.target.value;render();});
$("#marker-style").addEventListener("change",e=>{state.markerStyle=e.target.value;drawMarkers();});

let ingestMode="demo", previewToken=null, previewFingerprint=null, imageObjectURL=null, previewBusy=false;
function invalidatePreview(){previewToken=null;$("#ingest-preview").hidden=true;$("#confirm-ingest").hidden=true;}
function reportFingerprint(){return JSON.stringify([$("#report-text").value,$("#report-image").files[0]?.name,$("#report-image").files[0]?.lastModified,$("#report-source").value,$("#report-confidence").value,$("#report-note").value]);}
$("#ingest-button").addEventListener("click",()=>{
  ingestMode=state.mode;invalidatePreview();$("#ingest-status").textContent="";$("#ingest-mode").textContent=`${ingestMode.toUpperCase()} · PREVIEW → CONFIRM`;openDialog("#ingest-dialog");
});
$("#ingest-form").addEventListener("input",invalidatePreview);
$("#report-example").addEventListener("click",()=>{
  $("#report-text").value="Навчальний звіт комунальної служби: ремонт електромережі, Київ. WGS84: 50.4501, 30.5234. Це вигаданий приклад.";
  invalidatePreview();
});
$("#report-image").addEventListener("change",()=>{
  invalidatePreview(); if(imageObjectURL) URL.revokeObjectURL(imageObjectURL);
  const file=$("#report-image").files[0]; const img=$("#image-preview");img.hidden=true;img.removeAttribute("src");
  if(file && ["image/png","image/jpeg","image/webp"].includes(file.type) && file.size<=4*1024*1024){imageObjectURL=URL.createObjectURL(file);img.src=imageObjectURL;img.hidden=false;}
});
function readImage(file){return new Promise((resolve,reject)=>{
  if(!file){resolve(null);return;}
  if(!["image/png","image/jpeg","image/webp"].includes(file.type)||file.size>4*1024*1024){reject(new Error("Потрібен PNG/JPEG/WebP до 4 МіБ."));return;}
  const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(",")[1]);reader.onerror=()=>reject(new Error("Не вдалося прочитати файл."));reader.readAsDataURL(file);
});}
$("#ingest-form").addEventListener("submit",async e=>{
  e.preventDefault();if(previewBusy)return;previewBusy=true;invalidatePreview();
  $("#preview-submit").disabled=true;$("#ingest-status").textContent="Аналізуємо документ…";
  const fingerprint=reportFingerprint();
  try{
    const file=$("#report-image").files[0];const encoded=await readImage(file);
    const body={mode:ingestMode,action:"preview",text:$("#report-text").value,source_name:$("#report-source").value,source_confidence:$("#report-confidence").value,source_note:$("#report-note").value};
    if(encoded){body.image_base64=encoded;body.media_type=file.type;}
    const data=await api("/api/ingest",body);
    if(fingerprint!==reportFingerprint()||ingestMode!==data.mode){$("#ingest-status").textContent="Ввід змінився. Повторіть Preview.";return;}
    const event=data.event,node=$("#ingest-preview");node.replaceChildren(el("h3","","Перевірте перед збереженням"));
    const fields=[["Режим",data.mode.toUpperCase()],["Суть",event.summary],["Категорія",categoryFor(event).label],["Важливість",SEVERITY[event.severity]],["Місце",event.location_name||"Не визначено"],["WGS84",hasCoordinates(event)?`${event.lat.toFixed(6)}, ${event.lon.toFixed(6)}`:"Немає координат"],["MGRS",event.mgrs_coords||"—"],["Геодані",geoNote(event)],["Джерело",`${event.source_name}: ${QUALITY[event.source_confidence]}. ${event.source_note}`]];
    const list=el("dl");fields.forEach(([key,value])=>list.append(el("dt","",key),el("dd","",value)));node.append(list,el("p","preview-warnings",data.warnings.join("\n")));
    previewToken=data.preview_token;previewFingerprint=fingerprint;node.hidden=false;$("#confirm-ingest").hidden=false;
    $("#ingest-status").textContent="Ще не збережено. Preview діє 15 хвилин.";
  }catch(error){$("#ingest-status").textContent=error.message;}finally{previewBusy=false;$("#preview-submit").disabled=false;}
});
$("#confirm-ingest").addEventListener("click",async()=>{
  if(!previewToken||previewFingerprint!==reportFingerprint()){invalidatePreview();return;}
  $("#confirm-ingest").disabled=true;
  try{
    const data=await api("/api/ingest",{mode:ingestMode,action:"confirm",preview_token:previewToken});
    invalidatePreview();$("#ingest-dialog").close();toast(data.added?"Звіт підтверджено і збережено.":"Цей звіт уже збережений.");
    if(state.mode===data.mode){await loadEvents();if(hasCoordinates(data.event))selectEvent(data.event);}
  }catch(error){$("#ingest-status").textContent=error.message;}finally{$("#confirm-ingest").disabled=false;}
});
$("#ask-form").addEventListener("submit",async e=>{
  e.preventDefault();const mode=state.mode;const result=$("#ask-result");$("#ask-submit").disabled=true;result.textContent="Аналізуємо вибірку…";
  try{
    const data=await api("/api/ask",{mode,question:$("#ask-question").value,hours:Number($("#ask-hours").value)});
    if(mode!==state.mode)return;
    result.replaceChildren(el("p","",`${data.mode.toUpperCase()} · ${data.model||"локальний DEMO-пошук"} · ${data.retrieved_count} записів для відповіді / ${data.statistics.count} у вибірці за ${data.hours} год.`),el("p","",data.answer));
    data.findings.forEach(f=>result.append(el("p","",f.text)));
    result.append(el("p","preview-warnings",data.uncertainty));
    if(data.possibly_truncated)result.append(el("p","preview-warnings","Вибірка обмежена останніми 250 повідомленнями; статистика не охоплює всю історію."));
    data.references.forEach(ref=>{
      const row=el("div","evidence-row");const button=el("button","",`[#${ref.id}] ${ref.location_name||"Без геолокації"} · показати на карті`);button.type="button";
      row.append(button,el("div","",`${ref.mgrs_coords||"MGRS відсутній"} · ${ref.published_at||ref.created_at} · Геодані: ${QUALITY[ref.geo_accuracy]||"Приблизна"}`));
      button.addEventListener("click",()=>{
        $("#brief-dialog").close();state.type="";state.category="";state.severity="";state.search="";state.hours=Math.max(state.hours,data.hours);
        $("#category").value="";$("#severity").value="";$("#search").value="";$("#hours").value=String(state.hours);$$("[data-type]").forEach(b=>b.classList.toggle("selected",b.dataset.type===""));render();
        const event=state.events.find(x=>x.id===ref.id);if(event){state.view=splitFeed([event]).weather.length?"weather":"news";render();selectEvent(event);}else toast("Запис поза завантаженою вибіркою карти.");
      });result.append(row);
    });
    state.highlighted=new Set(data.event_ids);drawMarkers();highlightCards();
  }catch(error){if(mode===state.mode)result.textContent=error.message;}finally{$("#ask-submit").disabled=false;}
});

$("#scan-button").addEventListener("click", () => state.mode === "live" ? refreshCivil() : runScan());
$("#ai-extra").addEventListener("click", () => { if (state.mode === "live") runScan(); });
$("#public-health").addEventListener("click",showSources);
setInterval(() => { if (!document.hidden) refreshCivil(); },600000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshCivil(); });
$("#demo-button").addEventListener("click", runScan);
$("#brief-button").addEventListener("click", showBrief);
$("#nav-brief").addEventListener("click", showBrief);
$("#nav-sources").addEventListener("click", showSources);
$("#nav-settings").addEventListener("click", () => openDialog("#settings-dialog"));
$("#nav-map").addEventListener("click", () => $(".map-panel").scrollIntoView({behavior: "smooth"}));
$("#refresh-button").addEventListener("click", () => state.mode === "live" ? refreshCivil() : loadEvents());
$("#fit-map").addEventListener("click", fitMap);
$("#ruler-button").addEventListener("click", () => { if (map) toggleRuler(); else toast("Карта недоступна.", true); });
$("#export-button").addEventListener("click", exportGeoJSON);
$("#coordinate-toggle").addEventListener("click", () => {
  state.coordinateSystem = state.coordinateSystem === "WGS84" ? "MGRS" : "WGS84";
  $("#coordinate-system").textContent = state.coordinateSystem;
});
$$("[data-view]").forEach(button => button.addEventListener("click", () => {
  state.view = button.dataset.view;
  state.selected = null;
  map?.closePopup();
  $("#event-feed").scrollTop = 0;
  render();
  if (!$("#zones-toggle").checked && state.filtered.some(hasCoordinates)) fitMap();
}));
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
  if (e.key === "Escape" && !$("#scene").open) { stopPolygonDrawing(); toggleRuler(false); toggleBuffer(false); }
  if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName) && !$$("dialog").some(d => d.open)) { e.preventDefault(); $("#search").focus(); }
});
function updateClock() { $("#clock").textContent = `${new Date().toLocaleTimeString("uk-UA", {timeZone: "UTC"})} UTC`; }
async function loadCapabilities() {
  try {
    const data = await api("/api/status");
    state.liveAvailable = data.public_live === true;
    state.aiEnabled = data.live_enabled;
    state.zoneSource = data.zone_source;
    $("#ai-extra").hidden = state.mode !== "live" || !state.aiEnabled;
  } catch { state.liveAvailable = true; }
  const liveButton = $("[data-mode=live]");
  liveButton.disabled = state.scanning || !state.liveAvailable;
  liveButton.title = state.liveAvailable ? "Публічні джерела без Claude" : "DEMO працює без ключа; LIVE має налаштувати адміністратор";
}
updateClock(); setInterval(updateClock, 1000);
// Reapply time filters as events age; no implicit scraping or paid calls.
setInterval(render, 60000);
initMap(); initGIS(); initZones(); render(); loadEvents(); loadCapabilities();
