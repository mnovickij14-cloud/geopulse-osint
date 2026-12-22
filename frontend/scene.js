"use strict";
(() => {
  const panel = $("#scene"), status = $("#scene-status"), places = $("#places");
  const pair = $("#pair"), comparison = $("#compare-images"), help = $("#scene-help");
  const instructions = help.textContent;
  const cdn = "https://unpkg.com/maplibre-gl@5.6.2/dist/";
  let world, engine, home, frame, generation = 0, timeout;
  const pressed = (id, value) => $(id).setAttribute("aria-pressed", String(value));
  const controls = () => $$("#scene .scene-tools button:not(#photos), #places");

  function loadEngine() {
    if (engine) return engine;
    engine = Promise.all(["maplibre-gl.css", "maplibre-gl.js"].map(file =>
      new Promise((resolve, reject) => {
        const resource = document.createElement(file.endsWith("css") ? "link" : "script");
        if (resource.tagName === "LINK") {
          resource.rel = "stylesheet";
          resource.href = cdn + file;
        } else resource.src = cdn + file;
        resource.onload = resolve;
        resource.onerror = reject;
        document.head.append(resource);
      })
    )).catch(error => { engine = null; throw error; });
    return engine;
  }

  function stopOrbit() {
    cancelAnimationFrame(frame);
    frame = null;
    pressed("#orbit", false);
  }
  function visit(detail = false) {
    stopOrbit();
    const [lng, lat, zoom] = places.value ? places.value.split(",").map(Number) : home;
    const center = detail ? world.getCenter() : [lng, lat];
    const level = detail ? 16.7 : zoom;
    world.flyTo({center, zoom:level, pitch:level < 12 ? 35 : 60, bearing:-24, duration:2100});
  }
  function terrain(enabled) {
    world.setTerrain(enabled ? {source:"elevation", exaggeration:1} : null);
    pressed("#relief", enabled);
  }

  $("#open-scene").onclick = async () => {
    const session = ++generation;
    const center = map.getCenter().wrap();
    home = [center.lng, center.lat, map.getZoom() - 1];
    panel.showModal();
    places.value = "";
    controls().forEach(node => node.disabled = true);
    status.textContent = "Завантажую 3D-карту…";
    timeout = setTimeout(() => {
      status.textContent = "Карта завантажується довше звичайного. Перевірте мережу або поверніться до 2D.";
    }, 16000);
    try {
      await loadEngine();
      if (session !== generation) return;
      world = new maplibregl.Map({
        container:"world", style:"https://tiles.openfreemap.org/styles/liberty",
        center:home.slice(0,2), zoom:home[2], pitch:35, maxPitch:75, maxZoom:19,
        canvasContextAttributes:{preserveDrawingBuffer:true}
      });
      world.addControl(new maplibregl.NavigationControl({visualizePitch:true}));
      world.on("error", e => {
        clearTimeout(timeout);
        if (e.sourceId === "elevation") {
          if (world.getTerrain()) terrain(false);
          status.textContent = "Висоти недоступні. Рельєф вимкнено.";
        } else status.textContent = "Частину карти не завантажено. Перевірте підключення.";
      });
      world.on("movestart", e => { if (e.originalEvent) stopOrbit(); });
      world.once("load", () => {
        clearTimeout(timeout);
        status.textContent = "";
        controls().forEach(node => node.disabled = false);
        const buildings = !!world.getLayer("building-3d");
        $("#blocks").disabled = !buildings;
        pressed("#blocks", buildings);
        world.addSource("elevation", {
          type:"raster-dem", encoding:"terrarium", tileSize:256, maxzoom:15,
          tiles:["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"]
        });
        terrain(true);
        if (home[2] < 12) status.textContent = "Виберіть місто вгорі або наблизьте потрібну ділянку.";
        world.once("movestart", () => { if (status.textContent.startsWith("Виберіть")) status.textContent = ""; });
      });
    } catch {
      if (session !== generation) return;
      clearTimeout(timeout);
      status.textContent = "3D недоступне. Перевірте WebGL 2 і доступ до CDN. Можна повернутися до 2D.";
    }
  };
  places.onchange = () => visit();
  $("#detail").onclick = () => visit(true);
  $("#blocks").onclick = () => {
    const show = world.getLayoutProperty("building-3d","visibility") === "none";
    world.setLayoutProperty("building-3d","visibility",show ? "visible" : "none");
    pressed("#blocks", show);
  };
  $("#relief").onclick = () => terrain(!world.getTerrain());
  $("#orbit").onclick = () => {
    if (frame) return stopOrbit();
    world.stop();
    pressed("#orbit", true);
    const start = performance.now(), bearing = world.getBearing();
    function tick(now) {
      const fraction = Math.min(1,(now-start)/30000);
      world.jumpTo({bearing:bearing + 360*fraction});
      if (fraction === 1) stopOrbit();
      else frame = requestAnimationFrame(tick);
    }
    frame = requestAnimationFrame(tick);
  };
  function capture() {
    const canvas = document.createElement("canvas"), source = world.getCanvas();
    canvas.width = source.width;
    canvas.height = source.height + 28;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(source,0,0);
    ctx.fillStyle = "#101b18";
    ctx.fillRect(0,source.height,canvas.width,28);
    ctx.fillStyle = "white";
    ctx.font = "13px sans-serif";
    ctx.fillText($("#scene small").textContent,6,source.height+18,canvas.width-12);
    return canvas;
  }
  $("#shot").onclick = () => {
    const canvas = capture();
    const link = document.createElement("a");
    link.download = "GeoPulse-3D.png";
    link.href = canvas.toDataURL();
    link.click();
  };

  let recorder;
  function stopRecording() {
    if (recorder?.state === "recording") recorder.stop();
  }
  $("#record").onclick = () => {
    if (recorder) return stopRecording();
    const mimeType = ["video/webm", "video/mp4"].find(t => window.MediaRecorder?.isTypeSupported(t));
    if (!mimeType || !HTMLCanvasElement.prototype.captureStream) {
      status.textContent = "Браузер не підтримує запис. Спробуйте PNG.";
      return;
    }
    const canvas = capture(), ctx = canvas.getContext("2d"), source = world.getCanvas();
    const stream = canvas.captureStream(25), chunks = [];
    const camera = world;
    const draw = () => ctx.drawImage(source,0,0,canvas.width,canvas.height-28);
    const cleanup = () => {
      clearTimeout(limit);
      camera.off("render",draw);
      stream.getTracks().forEach(track => track.stop());
      recorder = null;
      $("#record").textContent = "Запис відео";
    };
    const limit = setTimeout(stopRecording,60000);
    try {
      recorder = new MediaRecorder(stream,{mimeType});
      recorder.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
      recorder.onstop = () => {
        cleanup();
        if (!chunks.length) {
          status.textContent = "Не вдалося записати відео.";
          return;
        }
        const link = document.createElement("a");
        link.href = URL.createObjectURL(new Blob(chunks,{type:mimeType}));
        link.download = "GeoPulse-3D." + mimeType.split("/")[1];
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href),30000);
      };
      recorder.start();
      camera.on("render",draw);
      draw();
      $("#record").textContent = "● Зупинити й зберегти";
      if (!frame) $("#orbit").click();
    } catch {
      cleanup();
      status.textContent = "Запис недоступний у цьому браузері.";
    }
  };

  const photos = $$("#compare-images img"), split = $("#compare-images input");
  function resetPhotos() {
    photos.forEach(img => {
      if (img.src) URL.revokeObjectURL(img.src);
      img.removeAttribute("src");
    });
    comparison.hidden = true;
    panel.classList.remove("comparing");
    places.hidden = false;
    $("#photos").textContent = "Порівняти 2 знімки";
    help.textContent = instructions;
    pair.value = "";
  }
  split.oninput = () => {
    comparison.style.setProperty("--split",split.value+"%");
    photos[1].style.clipPath = "inset(0 0 0 "+split.value+"%)";
  };
  $("#photos").onclick = () => comparison.hidden ? pair.click() : resetPhotos();
  pair.onchange = async () => {
    const files = Array.from(pair.files);
    if (files.length !== 2 || files.some(f => f.size > 15000000 || !/^image\/(jpeg|png|webp)$/.test(f.type))) {
      pair.value = "";
      return alert("Оберіть разом два знімки PNG, JPEG чи WebP до 15 МБ кожен.");
    }
    const session = generation;
    stopRecording();
    stopOrbit();
    photos.forEach((img,i) => img.src = URL.createObjectURL(files[i]));
    try {
      await Promise.all(photos.map(img => img.decode()));
      if (session !== generation) return;
      comparison.hidden = false;
      places.hidden = true;
      panel.classList.add("comparing");
      split.value = 50;
      split.oninput();
      $("#photos").textContent = "Закрити порівняння";
      help.textContent = files[0].name+" ← Перетягуйте повзунок → "+files[1].name+" · Без автоматичного суміщення";
    } catch {
      if (session === generation) { resetPhotos(); alert("Не вдалося прочитати знімки."); }
    }
  };
  panel.addEventListener("close", () => {
    stopRecording();
    generation++;
    clearTimeout(timeout);
    stopOrbit();
    resetPhotos();
    world?.remove();
    world = null;
  });
})();
