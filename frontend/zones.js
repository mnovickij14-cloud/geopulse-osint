"use strict";
const zoneStyles = {
  occupied: ["Окуповано", "#9e2036", "#ff8491"],
  contested: ["Сіра зона", "#858d96", "#d2d9e0"],
  liberated: ["Звільнено", "#008779", "#53ebd7"]
};
const zoneNumber = new Intl.NumberFormat("uk-UA", {maximumFractionDigits: 4});
const zoneDelta = new Intl.NumberFormat("uk-UA", {maximumFractionDigits: 4, signDisplay: "exceptZero"});
let zoneLayer, zoneRequest, zoneView, zoneSlices = [];

function closeZones() {
  zoneRequest?.abort();
  zoneLayer?.remove();
  zoneLayer = null;
  zoneSlices = [];
  $("#zones-toggle").checked = false;
  $("#zones-panel").hidden = true;
  $("#zones-content").hidden = true;
  $("#zones-stats").replaceChildren();
  if (zoneView) map.setView(...zoneView, {animate: false});
  zoneView = null;
}

function drawZones() {
  const slider = $("#zones-range");
  const i = Number(slider.value);
  const slice = zoneSlices[i];
  zoneLayer?.remove();
  zoneLayer = L.geoJSON(slice.features, {
    style({properties: p}) {
      const [, fillColor, color] = zoneStyles[p.status];
      return {color, weight: 2, fillColor, fillOpacity: .54};
    },
    onEachFeature({properties: p}, layer) {
      const title = [p.name, zoneStyles[p.status][0], slice.date, zoneNumber.format(p.area) + " км²"];
      layer.bindTooltip(el("span", "", title.filter(Boolean).join(" · ")), {sticky: true});
    }
  }).addTo(map);
  slider.setAttribute("aria-valuetext", slice.date);
  $("#zones-date").textContent = slice.date;
  $("#zones-base").textContent = i ? "Δ від " + zoneSlices[i-1].date : "Перший зріз";
  $("#zones-stats").replaceChildren(...Object.entries(zoneStyles).map(([key, [title,,color]]) => {
    const cell = el("div", "", title);
    cell.style.borderColor = color;
    cell.append(el("strong", "", zoneNumber.format(slice.areas[key]) + " км²"),
      el("span", "", i ? "Δ " + zoneDelta.format(slice.delta[key]) + " км²" : "Δ —"));
    return cell;
  }));
}

async function loadZones(file) {
  zoneRequest?.abort();
  const {signal} = zoneRequest = new AbortController();
  const demo = state.mode === "demo";
  const message = $("#zones-message");
  message.textContent = "Завантаження…";
  try {
    if (file && file.size > 1200000) throw Error("Максимум 1,2 МБ.");
    const data = file ? JSON.parse(await file.text()) : undefined;
    if (signal.aborted) return;
    const slices = file ? await api("/api/gis/zones", data, signal)
      : await api(demo ? "/api/zones/demo" : "/api/zones/source", undefined, signal);
    if (signal.aborted) return;
    zoneSlices = slices;
    $("#zones-origin").textContent = file ? file.name : demo ? "DEMO · вигадані зони" : "Зовнішній GeoJSON";
    $("#zones-content").hidden = false;
    const last = slices.length - 1;
    Object.assign($("#zones-range"), {max: last, value: last, disabled: !last});
    message.textContent = "";
    drawZones();
    const bounds = L.latLngBounds([]);
    for (const slice of slices) for (const f of slice.features)
      for (const [x,y] of f.geometry.coordinates[0]) bounds.extend([y,x]);
    map.fitBounds(bounds, {animate:false, paddingTopLeft:[30,90],
      paddingBottomRight:[30, Math.min(map.getSize().y * .45, $("#zones-panel").offsetHeight + 55)], maxZoom:15});
  } catch (error) {
    if (!signal.aborted) message.textContent = error instanceof SyntaxError ? "Перевірте формат JSON." : error.message;
  }
}

function initZones() {
  const toggle = $("#zones-toggle"), file = $("#zones-file");
  toggle.disabled = !map;
  toggle.checked = false;
  toggle.onchange = () => {
    if (!toggle.checked) return closeZones();
    zoneView = [map.getCenter(), map.getZoom()];
    $("#zones-panel").hidden = false;
    $("#zones-origin").textContent = "Зони контролю";
    $("#zones-reload").textContent = state.mode === "demo" ? "Демо" : "Оновити з URL";
    loadZones();
  };
  $("#zones-reload").onclick = () => loadZones();
  $("#zones-close").onclick = closeZones;
  $("#zones-upload").onclick = () => file.click();
  file.onchange = () => {
    if (file.files[0]) loadZones(file.files[0]);
    file.value = "";
  };
  $("#zones-range").oninput = drawZones;
}
