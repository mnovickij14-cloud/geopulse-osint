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

const registerStyle = ["Громади", "#296888", "#8edaff"];
function drawZones() {
  const slider = $("#zones-range");
  const i = Number(slider.value);
  const slice = zoneSlices[i];
  zoneLayer?.remove();
  zoneLayer = L.geoJSON(slice.features, {
    style({properties: p}) {
      const [, fillColor, color] = slice.register ? registerStyle : zoneStyles[p.status];
      return {color, weight: 2, fillColor, fillOpacity: .54};
    },
    onEachFeature({properties: p}, layer) {
      const title = slice.register ? [p.name, slice.date, "Кодів у переліку " + p.count] : [p.name, zoneStyles[p.status][0], slice.date, zoneNumber.format(p.area) + " км²"];
      layer.bindTooltip(el("span", "", title.filter(Boolean).join(" · ")), {sticky: true});
    }
  }).addTo(map);
  slider.setAttribute("aria-valuetext", slice.date);
  $("#zones-date").textContent = slice.date;
  $("#zones-base").textContent = i ? "Δ від " + zoneSlices[i-1].date : "Перший зріз";
  zoneHistory(zoneSlices, i);
  $("#zones-note").hidden = !slice.register;
  const fields = slice.register ? {listed:["Коди в переліку"], communities:["Громади"], coverage:["Площа громад"]} : zoneStyles;
  $("#zones-stats").replaceChildren(...Object.entries(fields).map(([key, [title,,color]]) => {
    const cell = el("div", "", title);
    cell.style.borderColor = color || registerStyle[2];
    const unit = !slice.register || key==="coverage" ? " км²" : "";
    cell.append(el("strong", "", zoneNumber.format(slice.areas[key]) + unit),
      el("span", "", i ? "Δ " + zoneDelta.format(slice.delta[key]) + unit : "Δ —"));
    return cell;
  }));
}

async function loadZones(file, external=false) {
  zoneRequest?.abort();
  const {signal} = zoneRequest = new AbortController();
  const demo = state.mode === "demo";
  const message = $("#zones-message");
  message.textContent = "Завантаження…";
  try {
    if (file && file.size > 1200000) throw Error("Максимум 1,2 МБ.");
    const data = file ? JSON.parse(await file.text()) : undefined;
    if (signal.aborted) return;
    const register = !demo && !file && !external;
    const slices = register ? registerSlices(await api("/static/register.json?v=20261024", undefined, signal)) : file ? await api("/api/gis/zones", data, signal)
      : await api(demo ? "/api/zones/demo" : "/api/zones/source", undefined, signal);
    if (signal.aborted) return;
    zoneSlices = slices;
    $("#zones-origin").textContent = file ? file.name : demo ? "DEMO · вигадані зони" : register ? "Громади · архів №2291" : "Зовнішній GeoJSON";
    $("#zones-content").hidden = false;
    const last = slices.length - 1;
    Object.assign($("#zones-range"), {max: last, value: last, disabled: !last});
    message.textContent = "";
    drawZones();
    const bounds = L.latLngBounds([]);
    for (const f of register ? slices.at(-1).features : slices.flatMap(s=>s.features))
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
    $("#zones-reload").textContent = state.mode === "demo" ? "Демо" : "Перелік громад";
    $("#zones-external").hidden = state.mode === "demo" || !state.zoneSource;
    loadZones();
  };
  $("#zones-external").onclick = () => loadZones(null,true);
  $("#zones-reload").onclick = () => loadZones();
  $("#zones-close").onclick = closeZones;
  $("#zones-upload").onclick = () => file.click();
  file.onchange = () => {
    if (file.files[0]) loadZones(file.files[0]);
    file.value = "";
  };
  $("#zones-range").oninput = drawZones;
}

// Register coverage describes administrative units, never a territorial boundary.
function registerSlices(data) {
  const slices = data.dates.map((date,i) => {
    const features = [], areas = {listed:0, communities:0, coverage:0};
    for (const f of data.features) {
      const count = f.properties.counts[i];
      if (!count) continue;
      areas.listed += count;
      areas.communities++;
      areas.coverage += f.properties.area;
      features.push({...f, properties:{...f.properties,count,status:"register"}});
    }
    areas.coverage = Math.round(areas.coverage);
    return {date,features,areas,register:true};
  });
  for (let i=1; i<slices.length; i++) {
    const current = slices[i];
    current.delta = {};
    for (const key in current.areas) current.delta[key] = current.areas[key]-slices[i-1].areas[key];
  }
  return slices;
}

function zoneHistory(slices,i) {
  const svg = $("#zones-history");
  svg.replaceChildren();
  svg.hidden = slices.length < 2;
  svg.style.display = svg.hidden ? "none" : "block";
  const keys = slices[i].register ? ["communities"] : Object.keys(zoneStyles);
  const max = Math.max(1,...slices.flatMap(s=>keys.map(k=>s.areas[k])));
  const x = n=>4+292*n/Math.max(1,slices.length-1);
  for (const key of keys) {
    const line=document.createElementNS(svg.namespaceURI,"polyline");
    line.setAttribute("points",slices.map((s,n)=>x(n)+","+(34-30*s.areas[key]/max)).join(" "));
    line.setAttribute("stroke",zoneStyles[key]?.[2] || "#8edaff");
    svg.append(line);
  }
  const cursor=document.createElementNS(svg.namespaceURI,"line");
  cursor.setAttribute("x1",x(i)); cursor.setAttribute("x2",x(i));
  cursor.setAttribute("y2",36); cursor.setAttribute("stroke","white"); svg.append(cursor);
}
