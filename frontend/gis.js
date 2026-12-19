"use strict";
// This deferred module is loaded before app.js; initialization runs after the map exists.
const v3={drawing:false,draft:[],fence:null,fenceIds:new Set(),fenceEnabled:false,
  correlations:{},epoch:0,heat:false,heatLayer:null,imports:[],bufferFeatures:[],
  polygonLayer:null,draftLayer:null,importLayer:null,profileLayer:null,profile:null,profileVersion:0,profileTimer:null};
function svgNode(name,attributes={}){const n=document.createElementNS("http://www.w3.org/2000/svg",name);Object.entries(attributes).forEach(([k,v])=>n.setAttribute(k,String(v)));return n;}
function initGIS(){
  if(map){v3.polygonLayer=L.layerGroup().addTo(map);v3.draftLayer=L.layerGroup().addTo(map);v3.importLayer=L.layerGroup().addTo(map);v3.profileLayer=L.layerGroup().addTo(map);map.on("dblclick",()=>{if(v3.drawing&&v3.draft.length>=3)finishPolygon();});}
  $("#polygon-tool").addEventListener("click",()=>{
    if(!map){toast("Карта недоступна.",true);return;}
    if(v3.drawing){stopPolygonDrawing();return;}
    toggleRuler(false);toggleBuffer(false);v3.drawing=true;v3.draft=[];map.doubleClickZoom.disable();
    $("#polygon-tool").setAttribute("aria-pressed","true");$("#finish-polygon").hidden=false;$("#polygon-stats").textContent="Оберіть щонайменше 3 вершини на карті, потім «Замкнути полігон».";map.getContainer().style.cursor="crosshair";
  });
  $("#finish-polygon").addEventListener("click",finishPolygon);
  $("#reset-polygon").addEventListener("click",resetFence);
  $("#fence-enabled").addEventListener("change",e=>{v3.fenceEnabled=e.target.checked;render();});
  $("#heat-toggle").addEventListener("change",e=>{
    if(!map||!window.L?.heatLayer){e.target.checked=false;toast("Leaflet.heat недоступний. Інші інструменти працюють.",true);return;}
    v3.heat=e.target.checked;drawHeatmap();
  });
  $("#gis-import-button").addEventListener("click",()=>openDialog("#gis-import-dialog"));
  $("#gis-import-form").addEventListener("submit",importGIS);
  $("#clear-imports").addEventListener("click",()=>{v3.imports=[];v3.importLayer?.clearLayers();$("#clear-imports").hidden=true;$("#gis-notice").textContent="Імпортований шар очищено.";});
  $("#gis-export-form").addEventListener("submit",exportGIS);
  ["#height-a","#height-b"].forEach(id=>$(id).addEventListener("input",()=>{clearTimeout(v3.profileTimer);++v3.profileVersion;v3.profileTimer=setTimeout(requestElevation,250);}));
  $("#profile-sample").addEventListener("input",profileReadout);
  $("#elevation-chart").addEventListener("pointermove",e=>{const r=e.currentTarget.getBoundingClientRect();if(!v3.profile)return;const n=v3.profile.samples.length;$("#profile-sample").value=Math.max(0,Math.min(n-1,Math.round(((e.clientX-r.left)/r.width*1000-55)/920*(n-1))));profileReadout();});
  $("#close-elevation").addEventListener("click",()=>{$("#elevation-panel").hidden=true;});
}
function stopPolygonDrawing(){
  v3.drawing=false;v3.draft=[];v3.draftLayer?.clearLayers();$("#finish-polygon").hidden=true;$("#polygon-tool").setAttribute("aria-pressed","false");
  if(map){map.doubleClickZoom.enable();map.getContainer().style.cursor=state.ruler||state.buffer?"crosshair":"";}
}
function addPolygonPoint(point){
  if(v3.draft.length>=200){toast("Максимум 200 вершин намальованої зони.",true);return;}
  if(v3.draft.length&&map.distance(point,v3.draft.at(-1))<1)return;
  v3.draft.push(point);v3.draftLayer.clearLayers();
  v3.draft.forEach(p=>L.circleMarker(p,{radius:4,color:"#d8b3f5",fillOpacity:1}).addTo(v3.draftLayer));
  if(v3.draft.length>1)L.polyline(v3.draft,{color:"#d8b3f5",dashArray:"5,5"}).addTo(v3.draftLayer);
  $("#polygon-stats").textContent=`${v3.draft.length} вершин · «Замкнути полігон» або подвійний клік · Esc — скасувати малювання`;
}
async function finishPolygon(){
  if(v3.draft.length<3){toast("Потрібно щонайменше 3 вершини.",true);return;}
  const ring=v3.draft.map(p=>[p.lng,p.lat]);ring.push([...ring[0]]);stopPolygonDrawing();await applyFence([ring]);
}
async function applyFence(rings){
  const mode=state.mode,epoch=++v3.epoch;$("#polygon-stats").textContent="Перевіряємо геометрію…";
  try{
    const data=await api("/api/polygon",{mode,coordinates:rings,hours:48});
    if(epoch!==v3.epoch||mode!==state.mode)return;
    v3.fence=data.geometry;v3.fenceIds=new Set(data.event_ids);v3.fenceEnabled=true;
    v3.polygonLayer.clearLayers();L.geoJSON({type:"Feature",geometry:data.geometry,properties:{}},{style:{color:"#d8b3f5",fillOpacity:.09,weight:2}}).addTo(v3.polygonLayer);
    $("#polygon-stats").textContent=`WGS84 · ${data.area_km2.toFixed(3)} км² / ${data.area_hectares.toFixed(2)} га · периметр ${(data.perimeter_m/1000).toFixed(3)} км`;
    $("#reset-polygon").hidden=false;$("#fence-enabled").disabled=false;$("#fence-enabled").checked=true;
    render();if(data.possibly_truncated)toast("Полігон перевірено для останніх 1000 повідомлень.");
  }catch(error){$("#polygon-stats").textContent=error.message;toast(error.message,true);}
}
function resetFence(){++v3.epoch;stopPolygonDrawing();v3.fence=null;v3.fenceIds.clear();v3.fenceEnabled=false;v3.polygonLayer?.clearLayers();$("#reset-polygon").hidden=true;$("#fence-enabled").checked=false;$("#fence-enabled").disabled=true;$("#polygon-stats").textContent="";render();}
async function refreshSpatialContext(){
  const epoch=++v3.epoch,mode=state.mode;
  const fence=v3.fence;
  const results=await Promise.allSettled([api(`/api/correlations?mode=${mode}`),fence?api("/api/polygon",{mode,coordinates:fence.coordinates,hours:48}):Promise.resolve(null)]);
  if(epoch!==v3.epoch||mode!==state.mode)return;
  if(results[0].status==="fulfilled"){
    v3.correlations=results[0].value.correlations;
    if(results[0].value.possibly_truncated)$("#gis-notice").textContent="Кореляція: останні 1000 повідомлень за 48 год. Поруч ≠ пов’язані.";
  }else{v3.correlations={};$("#gis-notice").textContent="Кореляція тимчасово недоступна; основна стрічка працює.";}
  if(fence&&results[1].status==="fulfilled"&&results[1].value)v3.fenceIds=new Set(results[1].value.event_ids);
  render();
}
function correlationBadge(event){
  const node=el("div","correlation-badge"),group=v3.correlations[String(event.id)];
  if(!group?.count){node.hidden=true;return node;}
  const b=el("button","",`Просторова кореляція: знайдено ${group.count} подій поруч`);b.type="button";
  b.title="15 км / останні 48 годин. Близькість не доводить зв’язок. Підсвічуються до 50 сусідів; джерела можуть дублювати одну подію.";
  b.addEventListener("click",e=>{
    e.stopPropagation();state.highlighted=new Set([event.id,...group.event_ids]);state.type="";state.category="";state.severity="";state.search="";state.hours=48;
    $("#category").value="";$("#severity").value="";$("#search").value="";$("#hours").value="48";$$("[data-type]").forEach(x=>x.classList.toggle("selected",x.dataset.type===""));
    v3.fenceEnabled=false;$("#fence-enabled").checked=false;render();
    const refs=state.events.filter(e=>state.highlighted.has(e.id)&&hasCoordinates(e));if(refs.length&&map)map.fitBounds(L.latLngBounds(refs.map(e=>[e.lat,e.lon])),{padding:[70,100],maxZoom:11});
    toast(`Підсвічено ${refs.length} доступних записів. Поруч ≠ пов’язані; період змінено на 48 годин.`);
  });node.append(b);return node;
}
function drawHeatmap(){
  if(!map||!window.L?.heatLayer)return;
  if(!v3.heat){if(v3.heatLayer)map.removeLayer(v3.heatLayer);if($("#gis-notice").textContent.startsWith("Heatmap:"))$("#gis-notice").textContent="Шари імпорту локальні для вкладки; вони не змінюють базу подій.";return;}
  const points=state.filtered.filter(hasCoordinates).map(e=>[e.lat,e.lon,1]);
  if(!v3.heatLayer)v3.heatLayer=L.heatLayer(points,{radius:28,blur:22,minOpacity:.25,maxZoom:11});else v3.heatLayer.setLatLngs(points);
  if(!map.hasLayer(v3.heatLayer))v3.heatLayer.addTo(map);
  $("#gis-notice").textContent=`Heatmap: щільність ${points.length} повідомлень поточної вибірки. Це не кількість незалежних інцидентів.`;
}
function clearElevation(){clearTimeout(v3.profileTimer);++v3.profileVersion;v3.profile=null;v3.profileLayer?.clearLayers();$("#elevation-panel").hidden=true;}
async function requestElevation(){
  if(measurePoints.length<2||!state.ruler)return;
  const a=measurePoints.at(-2),b=measurePoints.at(-1),heightA=Number($("#height-a").value),heightB=Number($("#height-b").value);
  const version=++v3.profileVersion,mode=state.mode;
  $("#elevation-panel").hidden=false;$("#profile-status").textContent="Завантаження профілю…";
  if(!Number.isFinite(heightA)||!Number.isFinite(heightB)||heightA<0||heightA>500||heightB<0||heightB>500){$("#profile-status").textContent="Висоти мають бути в межах 0–500 м.";return;}
  try{
    const data=await api("/api/elevation",{mode,start:{lat:a.lat,lon:a.lng},end:{lat:b.lat,lon:b.lng},height_a_m:heightA,height_b_m:heightB,samples:28});
    if(version!==v3.profileVersion||mode!==state.mode||!state.ruler)return;
    v3.profile=data;drawElevation(data);
    v3.profileLayer.clearLayers();L.polyline([a,b],{color:data.synthetic?"#dfbe7c":data.visible_at_samples?"#91dfb0":"#f58f87",weight:4,dashArray:data.synthetic?"6,5":null}).addTo(v3.profileLayer);
  }catch(error){if(version===v3.profileVersion){v3.profile=null;v3.profileLayer?.clearLayers();$("#elevation-chart").replaceChildren();$("#profile-status").textContent=error.message;$("#profile-attribution").textContent="";$("#profile-limitations").textContent="Профіль не побудовано.";}}
}
function drawElevation(data){
  const chart=$("#elevation-chart");chart.replaceChildren();const samples=data.samples;
  const top=samples.map(s=>s.line_height_m-s.earth_bulge_m),ground=samples.map(s=>s.elevation_m);
  const min=Math.min(...ground,...top)-10,max=Math.max(...ground,...top)+10,range=Math.max(1,max-min),distance=data.distance_m;
  const x=s=>55+920*s.distance_m/distance,y=v=>140-115*(v-min)/range;
  for(let i=0;i<=4;i++){const value=min+range*i/4;chart.append(svgNode("line",{x1:55,x2:975,y1:y(value),y2:y(value),stroke:"#334939","stroke-width":1}));const label=svgNode("text",{x:48,y:y(value)+4,"text-anchor":"end",fill:"#a6baa0","font-size":10});label.textContent=value.toFixed(0);chart.append(label);}
  const groundPoints=samples.map(s=>`${x(s)},${y(s.elevation_m)}`).join(" ");
  chart.append(svgNode("polygon",{points:`55,140 ${groundPoints} 975,140`,fill:"#4e6a4a",opacity:.6}));
  chart.append(svgNode("polyline",{points:groundPoints,fill:"none",stroke:"#b4caa6","stroke-width":2}));
  chart.append(svgNode("polyline",{points:samples.map((s,i)=>`${x(s)},${y(top[i])}`).join(" "),fill:"none",stroke:data.synthetic?"#dfbe7c":data.visible_at_samples?"#91dfb0":"#f58f87","stroke-width":2,"stroke-dasharray":"6 4"}));
  [0,.5,1].forEach(f=>{const label=svgNode("text",{x:55+920*f,y:159,fill:"#a6baa0","font-size":10,"text-anchor":"middle"});label.textContent=`${(distance*f/1000).toFixed(2)} км`;chart.append(label);});
  chart.append(svgNode("line",{id:"profile-cursor",x1:55,x2:55,y1:20,y2:140,stroke:"#e8dfba","stroke-width":1}));
  const prefix=data.synthetic?"СИНТЕТИЧНА СИМУЛЯЦІЯ · ":"ОЦІНКА ЗА DEM · ";
  $("#profile-status").textContent=prefix+(data.visible_at_samples?"перешкод у зразках не знайдено":`перекриття у зразку на ${(data.first_obstruction_m/1000).toFixed(2)} км`);
  $("#profile-status").className=data.synthetic?"synthetic":data.visible_at_samples?"clear":"blocked";
  $("#profile-attribution").textContent=`${data.attribution}${data.cached?" · кеш":""} · ${samples.length} зразків · крок ${(data.sample_spacing_m).toFixed(1)} м. ${data.fallback_reason||""}`;
  $("#profile-limitations").textContent=data.limitations;
  $("#profile-sample").max=samples.length-1;$("#profile-sample").value=0;profileReadout();
}
function profileReadout(){
  if(!v3.profile)return;const i=Number($("#profile-sample").value),s=v3.profile.samples[i];
  $("#profile-readout").textContent=`${(s.distance_m/1000).toFixed(3)} км · ${v3.profile.synthetic?"умовна висота":"висота DEM"} ${s.elevation_m.toFixed(1)} м · геометричний просвіт ${s.clearance_m.toFixed(1)} м`;
  const cursor=$("#profile-cursor");if(cursor){const x=55+920*s.distance_m/v3.profile.distance_m;cursor.setAttribute("x1",x);cursor.setAttribute("x2",x);}
}
function resetV3Mode(){
  ++v3.epoch;stopPolygonDrawing();v3.fence=null;v3.fenceIds.clear();v3.fenceEnabled=false;v3.correlations={};v3.imports=[];v3.bufferFeatures=[];
  v3.polygonLayer?.clearLayers();v3.importLayer?.clearLayers();bufferLayer?.clearLayers();toggleRuler(false);toggleBuffer(false);clearElevation();
  $("#reset-polygon").hidden=true;$("#fence-enabled").checked=false;$("#fence-enabled").disabled=true;$("#polygon-stats").textContent="";$("#clear-imports").hidden=true;
}
async function importGIS(e){
  e.preventDefault();const file=$("#gis-file").files[0],mode=state.mode;$("#import-submit").disabled=true;
  try{
    if(!file||file.size>1_000_000)throw Error("Оберіть файл до 1 МБ.");
    if(!map)throw Error("Карта недоступна.");
    const format=file.name.toLowerCase().endsWith('.kml')?'kml':'geojson';
    const data=await api('/api/gis/import',{format,content:await file.text()});if(mode!==state.mode)return;
    v3.imports=data.feature_collection.features;
    v3.importLayer.clearLayers();
    const layer=L.geoJSON(data.feature_collection,{style:{color:"#a0bfda",weight:2,fillOpacity:.06},pointToLayer:(feature,latlng)=>L.circleMarker(latlng,{radius:6,color:"#a0bfda",fillOpacity:.6}),onEachFeature:(feature,object)=>{
      const p=el("div","import-popup");p.append(el("strong","",feature.properties.name||feature.properties.location_name||"Імпортована геометрія"),el("p","",feature.properties.description||feature.properties.summary||"Локальний, неперевірений шар"));
      if(feature.geometry.type==='Polygon'){const select=el("button","","Вибрати цю зону");select.type="button";select.addEventListener("click",()=>{map.closePopup();applyFence(feature.geometry.coordinates);});p.append(select);}object.bindPopup(p);
    }}).addTo(v3.importLayer);
    if(layer.getBounds().isValid())map.fitBounds(layer.getBounds(),{padding:[60,100],maxZoom:11});
    $("#import-status").textContent=`Додано ${data.feature_count} об’єктів. SQLite не змінено.`;$("#gis-notice").textContent=data.notice;$("#clear-imports").hidden=false;$("#gis-import-dialog").close();toast(`Імпортовано ${data.feature_count} об’єктів у локальний шар.`);
  }catch(error){$("#import-status").textContent=error.message;}finally{$("#import-submit").disabled=false;}
}
function exportCollection(){
  let features=[];
  if($("#export-events").checked)features.push(...state.filtered.filter(hasCoordinates).map(e=>({type:"Feature",geometry:{type:"Point",coordinates:[e.lon,e.lat]},properties:{id:e.id,location_name:e.location_name,summary:e.summary,category:categoryFor(e).key,event_type:e.event_type,severity:e.severity,mgrs:e.mgrs_coords,published_at:e.published_at,created_at:e.created_at,source_url:e.source_url,is_demo:Boolean(e.is_demo),geo_accuracy:e.geo_accuracy,source_confidence:e.source_confidence,geocode_status:e.geocode_status}})));
  if($("#export-polygon").checked&&v3.fence)features.push({type:"Feature",geometry:v3.fence,properties:{name:"Полігон відбору",layer:"selection"}});
  if($("#export-route").checked&&measurePoints.length>=2)features.push({type:"Feature",geometry:{type:"LineString",coordinates:measurePoints.map(p=>[p.lng,p.lat])},properties:{name:"Лінія вимірювання",layer:"measurement",note:"Геометричний вимір, не спланований маршрут"}});
  if($("#export-buffers").checked)features.push(...v3.bufferFeatures.map(f=>({...f,properties:{...f.properties,layer:"buffer",name:`Буфер ${f.properties.radius_km} км`}})));
  if($("#export-imports").checked)features.push(...v3.imports.map(f=>({...f,properties:{...f.properties,layer:"imported_unverified"}})));
  features=features.map(f=>({...f,properties:{...f.properties,geopulse_mode:state.mode}}));
  return {type:"FeatureCollection",features};
}
async function exportGIS(e){
  e.preventDefault();$("#export-submit").disabled=true;
  try{
    const format=$("#gis-format").value,collection=exportCollection();if(!collection.features.length)throw Error("У вибраних шарах немає геометрій для експорту.");
    const data=await api('/api/gis/export',{format,feature_collection:collection});const blob=new Blob([data.content],{type:data.media_type});const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=`geopulse-${state.mode}-${new Date().toISOString().slice(0,10)}.${format}`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);$("#export-status").textContent=`Експортовано ${data.feature_count} об’єктів.`;toast(`Експорт ${format.toUpperCase()}: ${data.feature_count} об’єктів.`);
  }catch(error){$("#export-status").textContent=error.message;}finally{$("#export-submit").disabled=false;}
}
