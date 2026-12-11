/* GlobeFare — frontend monocromático (globe.gl + API FastAPI) */
const API = window.GLOBEFARE_API || ""; // mesma origem: o FastAPI serve este frontend
// Contornos Natural Earth (domínio público): 1:110m carrega rápido, 1:50m substitui em seguida (≈4x mais detalhe)
const COUNTRIES_LO =
  "https://cdn.jsdelivr.net/gh/vasturiano/globe.gl@master/example/datasets/ne_110m_admin_0_countries.geojson";
const COUNTRIES_HI =
  "https://cdn.jsdelivr.net/gh/nvkelso/natural-earth-vector@master/geojson/ne_50m_admin_0_countries.geojson";

// Qualidade adaptativa: nítido (até 2x) parado; resolução nativa enquanto gira/arrasta
const DPR = window.devicePixelRatio || 1;
const PR_IDLE = Math.min(2, Math.max(1.5, DPR));
const PR_MOVING = Math.min(DPR, 1.5);

// Escala de preço em tons de cinza: mais barato = mais claro
const BAND = { low: "#ffffff", mid: "#b8b8b8", high: "#7a7a7a", top: "#454545" };
// Sobre o país de origem (branco) a escala se inverte: mais barato = mais escuro
const BAND_ON_WHITE = { low: "#000000", mid: "#3c3c3a", high: "#6e6e6a", top: "#9a9a96" };
const isDomestic = (dest) => dest && dest.destination.country_code === originIso();
const bandColor = (dest) => (isDomestic(dest) ? BAND_ON_WHITE : BAND)[dest.band];
const C = {
  land: "#141413",          // países sem rotas
  landRoute: "#1f1f1d",     // países com destinos
  landHover: "#2e2e2b",
  landDest: "#4a4a46",      // país do destino selecionado
  landOrigin: "#f4f4f2",    // país de origem: totalmente branco
  stroke: "#3a3a37",
  globe: "#050505",
};
const MONTH_INITIALS = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"];

const state = {
  meta: null,
  originCountries: [],
  selection: null,          // { type: 'airport' | 'country', code }
  currency: "BRL",
  userPickedCurrency: false,
  month: "",
  stops: "",
  maxPrice: null,
  ceiling: null,
  routes: null,
  selectedDest: null,
  hoverDest: null,
  hoverCountry: null,
  airlineData: null,
  selectedAirline: null,
};

const $ = (s) => document.querySelector(s);
const el = {
  app: $("#app"), originSearch: $("#originSearch"), originList: $("#originList"), originCard: $("#originCard"),
  maxPrice: $("#maxPrice"), maxPriceLabel: $("#maxPriceLabel"), stopsSeg: $("#stopsSeg"),
  monthsSeg: $("#monthsSeg"), monthLabel: $("#monthLabel"), currency: $("#currency"),
  destList: $("#destList"), destFilter: $("#destFilter"), destCount: $("#destCount"),
  detail: $("#detail"), detailContent: $("#detailContent"), status: $("#status"),
  readout: $("#readout"), scaleTicks: $("#scaleTicks"),
};

// ---------------------------------------------------------------- formatação
const fmtMoney = (v, cur = state.currency) =>
  new Intl.NumberFormat("pt-BR", { style: "currency", currency: cur, maximumFractionDigits: 0 }).format(v);
const fmtCompact = (v, cur = state.currency) =>
  new Intl.NumberFormat("pt-BR", { style: "currency", currency: cur, notation: "compact", maximumFractionDigits: 1 }).format(v);
const fmtDur = (min) => `${Math.floor(min / 60)}h${String(min % 60).padStart(2, "0")}`;
const fmtStops = (n) => (n === 0 ? "direto" : n === 1 ? "1 escala" : `${n} escalas`);
const fmtKm = (km) => `${km.toLocaleString("pt-BR")} km`;
const MONTHS_PT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const fmtMonth = (ym) => { const [y, m] = ym.split("-"); return `${MONTHS_PT[+m - 1]}/${y.slice(2)}`; };
const fmtCoord = (lat, lon) => {
  const f = (v, p, n, w) => {
    const a = Math.abs(v), d = Math.floor(a), mi = Math.round((a - d) * 60);
    return `${String(d).padStart(w, "0")}°${String(mi).padStart(2, "0")}′${v >= 0 ? p : n}`;
  };
  return `${f(lat, "N", "S", 2)} ${f(lon, "L", "O", 3)}`;
};
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const norm = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const rgba = (hex, a) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`; };
const pad2 = (n) => String(n).padStart(2, "0");

async function api(path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null));
  const res = await fetch(`${API}${path}${qs.toString() ? "?" + qs : ""}`);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

let statusTimer;
function status(msg, error = false, ms = 0) {
  clearTimeout(statusTimer);
  el.status.textContent = msg;
  el.status.classList.toggle("error", error);
  if (ms) statusTimer = setTimeout(() => (el.status.textContent = ""), ms);
}

function midpoint(a, b) {
  const v = (lat, lng) => { const p = lat * Math.PI / 180, l = lng * Math.PI / 180; return [Math.cos(p) * Math.cos(l), Math.cos(p) * Math.sin(l), Math.sin(p)]; };
  const [x1, y1, z1] = v(a.lat, a.lon), [x2, y2, z2] = v(b.lat, b.lon);
  const x = x1 + x2, y = y1 + y2, z = z1 + z2, len = Math.hypot(x, y, z) || 1;
  return { lat: Math.asin(z / len) * 180 / Math.PI, lng: Math.atan2(y, x) * 180 / Math.PI };
}

// ---------------------------------------------------------------- globo
const container = document.getElementById("globe");
const globeConfig = {
  animateIn: true,
  rendererConfig: { antialias: true, alpha: false, powerPreference: "high-performance" },
};
const g = new Globe(container, globeConfig);
const world = typeof g === "function" ? g(container) : g;
world.renderer().setPixelRatio(PR_IDLE);
world.globeCurvatureResolution?.(2); // esfera mais lisa (default 4°)
// textura provisória: o mapa real é desenhado num canvas e trocado em seguida (ver paintMap)
world.globeImageUrl("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgZWUFAAAiABDqcpKFAAAAAElFTkSuQmCC");

world
  .backgroundColor("#000000")
  .showGraticules(true)
  .atmosphereColor("#ffffff")
  .atmosphereAltitude(0.11)
  // países
  .polygonCapColor(polyCap)
  .polygonSideColor(() => "rgba(0,0,0,0.9)")
  .polygonStrokeColor((f) => (f.iso && f.iso === originIso() ? "#9a9a96" : C.stroke))
  .polygonAltitude((f) => (f.iso === originIso() ? 0.014 : f.iso === destIso() ? 0.008 : 0.005))
  .polygonsTransitionDuration(0)
  .polygonCapCurvatureResolution(2) // só os países destacados são vetoriais: pode ser fino
  .polygonLabel(polyLabel)
  .onPolygonClick((f) => onCountryClick(f.iso))
  .onGlobeClick(({ lat, lng }) => onCountryClick(countryAt(lat, lng)?.iso))
  // arcos
  .arcStartLat((d) => d.startLat).arcStartLng((d) => d.startLng)
  .arcEndLat((d) => d.endLat).arcEndLng((d) => d.endLng)
  .arcColor(arcColor).arcStroke(arcStroke)
  .arcAltitudeAutoScale(0.42)
  .arcCurveResolution(110).arcCircularResolution(6)
  .arcDashLength((d) => (lit(d) ? 0.32 : 1)).arcDashGap((d) => (lit(d) ? 0.08 : 0))
  .arcDashInitialGap((d) => d.order || 0)
  .arcDashAnimateTime((d) => (lit(d) ? 1500 : 0))
  .arcsTransitionDuration(800)
  .arcLabel((d) => (d.kind === "route" ? destTip(d.dest) : legTip(d)))
  .onArcHover((d) => setHover(d && d.kind === "route" ? d.dest.destination.iata : null))
  .onArcClick((d) => d.kind === "route" && selectDest(d.dest.destination.iata))
  // pontos
  .pointLat((d) => d.lat).pointLng((d) => d.lon)
  .pointColor((d) => (d.isOrigin ? "#000000" : d.isVia ? (d.country_code === originIso() ? "#000000" : "#ffffff") : bandColor(d.dest)))
  .pointAltitude((d) => (d.isOrigin ? 0.022 : 0.018)) // acima do país de origem elevado (0.014)
  .pointRadius((d) => (d.isOrigin ? 0.5 : d.isVia ? 0.3 : d.iata === state.selectedDest || d.iata === state.hoverDest ? 0.55 : 0.28) * Math.max(0.35, strokeScale))
  .pointResolution(16)
  .pointLabel((d) => (d.isOrigin ? originTip(d) : d.isVia ? "" : destTip(d.dest)))
  .onPointHover((d) => setHover(d && !d.isOrigin && !d.isVia ? d.iata : null))
  .onPointClick((d) => !d.isOrigin && !d.isVia && selectDest(d.iata))
  // anéis (pulso na origem)
  .ringLat((d) => d.lat).ringLng((d) => d.lon)
  .ringColor(() => (t) => `rgba(20,20,20,${0.9 - t * 0.9})`)
  .ringAltitude(0.016)
  .ringMaxRadius(3.2).ringPropagationSpeed(2).ringRepeatPeriod(1400)
  // rótulos
  .labelLat((d) => d.lat).labelLng((d) => d.lon).labelText((d) => d.text)
  .labelSize((d) => d.size).labelDotRadius(0).labelColor((d) => d.color)
  .labelResolution(4).labelAltitude(0.022);

const mat = world.globeMaterial();
mat.emissive?.set?.("#000000");
mat.shininess = 0;

world.controls().autoRotate = true;
world.controls().autoRotateSpeed = 0.3;
const stopSpin = () => (world.controls().autoRotate = false);
container.addEventListener("pointerdown", stopSpin);
container.addEventListener("wheel", stopSpin, { passive: true });
new ResizeObserver(([e]) => world.width(e.contentRect.width).height(e.contentRect.height)).observe(container);
// resolução adaptativa durante a interação
let idleTimer;
world.controls().addEventListener("start", () => { clearTimeout(idleTimer); world.renderer().setPixelRatio(PR_MOVING); });
world.controls().addEventListener("end", () => { idleTimer = setTimeout(() => world.renderer().setPixelRatio(PR_IDLE), 250); });

// ---------------------------------------------------------------- países
// Todos os países são pintados numa única textura de alta resolução (1 draw call);
// só origem, destino e país sob o mouse viram polígonos 3D vetoriais.
let countryFeatures = [];
let hiResLoaded = false;
const A3_FIX = { FRA: "FR", NOR: "NO" };
const prepCountries = (geo) =>
  geo.features
    .filter((f) => f.properties.ISO_A2 !== "AQ")
    .map((f) => {
      const p = f.properties;
      const eh = p.ISO_A2_EH && p.ISO_A2_EH !== "-99" ? p.ISO_A2_EH : null;
      f.iso = p.ISO_A2 && p.ISO_A2 !== "-99" ? p.ISO_A2 : eh || A3_FIX[p.ADM0_A3] || null;
      f.name = p.NAME;
      f.polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
      let [x0, y0, x1, y1] = [180, 90, -180, -90];
      for (const poly of f.polys) for (const [x, y] of poly[0]) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
      f.bbox = [x0, y0, x1, y1];
      return f;
    });
const loadCountries = (url, hi) =>
  fetch(url).then((r) => r.json()).then((geo) => {
    if (!hi && hiResLoaded) return;
    countryFeatures = prepCountries(geo);
    if (hi) hiResLoaded = true;
    mapKey = "";
    paintMap();
    updateOverlays(true);
  });
loadCountries(COUNTRIES_LO, false).catch(() => status("Contornos dos países indisponíveis (sem internet?)", true, 4000));
loadCountries(COUNTRIES_HI, true).catch(() => {}); // se falhar, mantém a versão leve

// textura equiretangular: 8192 px de largura em GPUs que suportam bem, 4096 nas demais
const MAX_TEX = world.renderer().capabilities.maxTextureSize;
const TEX_W = MAX_TEX >= 16384 ? 8192 : Math.min(4096, MAX_TEX);
const mapCanvas = Object.assign(document.createElement("canvas"), { width: TEX_W, height: TEX_W / 2 });
let mapTexture = null;
let mapKey = "";
function countryPath(f) {
  if (f.path && f.pathW === TEX_W) return f.path;
  const W = TEX_W, H = TEX_W / 2, path = new Path2D();
  for (const poly of f.polys)
    for (const ring of poly) {
      ring.forEach(([lon, lat], i) => {
        const x = ((lon + 180) / 360) * W, y = ((90 - lat) / 180) * H;
        i ? path.lineTo(x, y) : path.moveTo(x, y);
      });
      path.closePath();
    }
  f.path = path; f.pathW = W;
  return path;
}
function paintMap() {
  if (!countryFeatures.length) return;
  const key = `${hiResLoaded}|${[...routeCountries.keys()].sort().join(",")}`;
  if (key === mapKey) return; // nada mudou: evita redesenhar/reenviar a textura
  mapKey = key;
  const ctx = mapCanvas.getContext("2d");
  const W = mapCanvas.width, H = mapCanvas.height;
  ctx.fillStyle = C.globe;
  ctx.fillRect(0, 0, W, H);
  for (const f of countryFeatures) {
    ctx.fillStyle = routeCountries.has(f.iso) ? C.landRoute : C.land;
    ctx.fill(countryPath(f), "evenodd");
  }
  ctx.strokeStyle = C.stroke;
  ctx.lineWidth = (TEX_W / 8192) * 1.6;
  ctx.lineJoin = "round";
  for (const f of countryFeatures) ctx.stroke(countryPath(f));
  uploadMap();
}
function uploadMap() {
  const m = world.globeMaterial();
  if (!m.map) return setTimeout(uploadMap, 60); // espera a textura provisória para reaproveitar a classe Texture do three.js
  if (!mapTexture) {
    const Tex = m.map.constructor;
    mapTexture = new Tex(mapCanvas);
    if ("colorSpace" in m.map) mapTexture.colorSpace = m.map.colorSpace;
    mapTexture.anisotropy = world.renderer().capabilities.getMaxAnisotropy();
    m.map = mapTexture;
    m.color.set("#ffffff");
    m.needsUpdate = true;
  }
  mapTexture.needsUpdate = true;
}

function inRing(x, y, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
function countryAt(lat, lng) {
  for (const f of countryFeatures) {
    const [x0, y0, x1, y1] = f.bbox;
    if (lng < x0 || lng > x1 || lat < y0 || lat > y1) continue;
    for (const poly of f.polys)
      if (inRing(lng, lat, poly[0]) && !poly.slice(1).some((h) => inRing(lng, lat, h))) return f;
  }
  return null;
}

// hover de país por coordenada (sem raycast em centenas de malhas)
let hoverRaf = 0, lastPointer = null;
container.addEventListener("pointermove", (e) => {
  lastPointer = e;
  if (hoverRaf) return;
  hoverRaf = requestAnimationFrame(() => {
    hoverRaf = 0;
    const r = container.getBoundingClientRect();
    const c = world.toGlobeCoords?.(lastPointer.clientX - r.left, lastPointer.clientY - r.top);
    const f = c ? countryAt(c.lat, c.lng) : null;
    const iso = f && countryClickable(f.iso) ? f.iso : null;
    if (!state.hoverDest) container.style.cursor = iso ? "pointer" : "";
    if (iso !== state.hoverCountry) { state.hoverCountry = iso; updateOverlays(); }
  });
});
container.addEventListener("pointerleave", () => { if (state.hoverCountry) { state.hoverCountry = null; updateOverlays(); } });

let overlayKey = "";
function updateOverlays(force = false) {
  const o = originIso(), d = destIso(), h = state.hoverCountry;
  const key = `${o}|${d}|${h}|${countryFeatures.length}|${hiResLoaded}`;
  if (!force && key === overlayKey) return;
  overlayKey = key;
  const want = new Set([o, d, h].filter(Boolean));
  world.polygonsData(countryFeatures.filter((f) => want.has(f.iso)));
}

function originIso() {
  const sel = state.selection;
  if (!sel) return null;
  return sel.type === "country" ? sel.code : countryOf(sel)?.code;
}
function destIso() {
  if (!state.selectedDest || !state.routes) return null;
  return state.routes.destinations.find((d) => d.destination.iata === state.selectedDest)?.destination.country_code;
}
let routeCountries = new Map(); // iso -> destino mais barato
function polyCap(f) {
  if (f.iso === originIso()) return C.landOrigin;
  if (f.iso === destIso()) return C.landDest;
  return C.landHover;
}
function countryClickable(iso) {
  return iso && (routeCountries.has(iso) || state.originCountries.some((c) => c.code === iso));
}
function paintPolygons() {
  paintMap();
  updateOverlays();
}
function polyLabel(f) {
  const best = routeCountries.get(f.iso);
  const isOrigin = f.iso === originIso();
  const canOrigin = state.originCountries.some((c) => c.code === f.iso);
  let body = "";
  if (isOrigin) body = `<div class="tt-row"><span>status</span><span>origem atual</span></div>`;
  else if (best) body = `<div class="tt-row"><span>a partir de</span><span>${fmtMoney(best.min_price, best.currency)}</span></div>
      <div class="tt-row"><span>destino</span><span>${esc(best.destination.city)} ${best.destination.iata}</span></div>`;
  else body = `<div class="tt-row"><span>rotas</span><span>nenhuma</span></div>`;
  if (canOrigin && !isOrigin) body += `<div class="tt-k" style="margin-top:6px">clique para usar como origem</div>`;
  return `<div class="tt-k">País</div><div class="tt-h">${esc(f.name)}</div>${body}`;
}
function onCountryClick(iso) {
  if (!iso) return;
  const asOrigin = state.originCountries.find((c) => c.code === iso);
  if (asOrigin && iso !== originIso()) {
    setOrigin(asOrigin.airports.length > 1 ? { type: "country", code: iso } : { type: "airport", code: asOrigin.airports[0].iata });
  } else if (routeCountries.has(iso)) {
    selectDest(routeCountries.get(iso).destination.iata);
  }
}

// ---------------------------------------------------------------- arcos e pontos
function lit(d) {
  if (d.kind === "leg") return true;
  const i = d.dest.destination.iata;
  return (i === state.selectedDest && state.selectedAirline === null) || i === state.hoverDest;
}
function arcColor(d) {
  if (d.kind === "leg") return d.domestic ? ["#000000", "#000000"] : ["#8c8c88", "#ffffff"];
  const c = bandColor(d.dest), dom = isDomestic(d.dest);
  const focus = state.hoverDest || state.selectedDest;
  if (lit(d)) return dom ? ["#000000", "#000000"] : ["#8c8c88", "#ffffff"];
  if (dom && !focus) return [rgba(c, 0.9), c];
  if (focus) return [rgba(c, 0.03), rgba(c, 0.1)];
  return [rgba("#8c8c88", 0.55), rgba(c, 0.9)];
}
// A espessura dos arcos é em graus: afina conforme o zoom para manter o traço nítido
let strokeScale = 1;
world.controls().addEventListener("change", () => {
  const alt = world.pointOfView().altitude;
  const s = Math.round(Math.min(1, Math.max(0.2, alt / 2.3)) * 20) / 20;
  if (s === strokeScale) return;
  strokeScale = s;
  clearTimeout(strokeTimer); // reconstrói os tubos só quando o zoom assenta
  strokeTimer = setTimeout(() => world.arcStroke(arcStroke).pointRadius(world.pointRadius()), 140);
});
let strokeTimer;
function arcStroke(d) {
  if (d.kind === "leg") return 0.9 * strokeScale;
  if (lit(d)) return 0.8 * strokeScale;
  return (0.12 + (1 - d.dest.intensity) * 0.38) * strokeScale; // mais barato = traço mais grosso
}

function destTip(d) {
  return `<div class="tt-k">${d.destination.iata} · ${esc(d.country_name)}</div>
    <div class="tt-h">${esc(d.destination.city)}</div>
    <div class="tt-row"><span>menor preço</span><span>${fmtMoney(d.min_price, d.currency)}</span></div>
    <div class="tt-row"><span>companhia</span><span>${esc(d.cheapest_airline.name)}</span></div>
    <div class="tt-row"><span>duração</span><span>${fmtDur(d.cheapest_duration_min)} · ${fmtStops(d.cheapest_stops)}</span></div>
    <div class="tt-row"><span>mais rápida</span><span>${fmtDur(d.fastest_duration_min)}</span></div>
    <div class="tt-row"><span>distância</span><span>${fmtKm(d.distance_km)}</span></div>`;
}
function originTip(o) {
  return `<div class="tt-k">Origem · ${o.iata}</div><div class="tt-h">${esc(o.city)}</div><div class="tt-row"><span>${esc(o.name)}</span></div>`;
}
function legTip(d) {
  return `<div class="tt-k">${esc(d.airline)}</div><div class="tt-h">${d.from} → ${d.to}</div>`;
}

function setHover(iata) {
  if (state.hoverDest === iata) return;
  state.hoverDest = iata;
  container.style.cursor = iata ? "pointer" : "";
  redraw();
}

let routeArcs = [];
function buildArcs() {
  const r = state.routes;
  const origins = Object.fromEntries(r.origins.map((o) => [o.iata, o]));
  routeArcs = r.destinations.map((d, i) => {
    const o = origins[d.origin_iata];
    return { kind: "route", dest: d, order: (i % 9) / 9, startLat: o.lat, startLng: o.lon, endLat: d.destination.lat, endLng: d.destination.lon };
  });
  routeCountries = new Map();
  for (const d of r.destinations) {
    const iso = d.destination.country_code;
    if (!routeCountries.has(iso) || routeCountries.get(iso).min_price > d.min_price) routeCountries.set(iso, d);
  }
}

function currentOption() {
  return state.selectedAirline !== null && state.airlineData ? state.airlineData.options[state.selectedAirline] : null;
}
function legArcs() {
  const opt = currentOption();
  if (!opt) return [];
  const d = state.airlineData;
  const origin = state.routes.origins.find((o) => o.iata === opt.origin_iata) || d.origin;
  const path = [origin, ...opt.via, d.destination];
  return path.slice(0, -1).map((a, i) => ({
    kind: "leg", airline: opt.airline.name, domestic: [a, path[i + 1]].every((p) => p.country_code === originIso()), from: a.iata, to: path[i + 1].iata,
    startLat: a.lat, startLng: a.lon, endLat: path[i + 1].lat, endLng: path[i + 1].lon,
  }));
}

function redraw(transition = false) {
  if (!state.routes) return;
  const r = state.routes;
  world.arcsTransitionDuration(transition ? 800 : 0);
  world.arcsData([...routeArcs, ...legArcs()]);
  const opt = currentOption();
  world.pointsData([
    ...r.origins.map((o) => ({ ...o, isOrigin: true })),
    ...r.destinations.map((d) => ({ ...d.destination, dest: d })),
    ...(opt ? opt.via.map((v) => ({ ...v, isVia: true })) : []),
  ]);
  world.ringsData(r.origins);

  const labels = r.origins.map((o) => ({ lat: o.lat, lon: o.lon, text: o.iata, size: 0.9, color: "#000000" }));
  for (const iata of new Set([state.selectedDest, state.hoverDest])) {
    const d = iata && r.destinations.find((x) => x.destination.iata === iata);
    if (d) labels.push({ lat: d.destination.lat, lon: d.destination.lon, text: d.destination.city, size: 0.95, color: isDomestic(d) ? "#000000" : "#ffffff" });
  }
  if (opt) for (const v of opt.via) labels.push({ lat: v.lat, lon: v.lon, text: v.iata, size: 0.7, color: "#d0d0cc" });
  world.labelsData(labels);
  world.arcColor(arcColor).arcStroke(arcStroke).pointRadius(world.pointRadius());
  paintPolygons();
  renderBoard();
}

function flyToOrigin(altitude = 2.3, ms = 1500) {
  const o = state.routes?.origins?.[0];
  if (o) world.pointOfView({ lat: o.lat - 6, lng: o.lon, altitude }, ms);
}
function flyToRoute(a, b, km) {
  world.pointOfView({ ...midpoint(a, b), altitude: Math.min(3.1, Math.max(1.0, 0.65 + km / 7200)) }, 1400);
}

// ---------------------------------------------------------------- dados
const originParams = () => (state.selection.type === "airport" ? { origin_iata: state.selection.code } : { origin_country: state.selection.code });
const filterParams = () => ({ currency: state.currency, departure_month: state.month, stops: state.stops });

let routesReq = 0;
async function loadRoutes({ fly = false } = {}) {
  const id = ++routesReq;
  status("consultando tarifas…");
  try {
    const data = await api("/api/routes", { ...originParams(), ...filterParams(), max_price: state.maxPrice });
    if (id !== routesReq) return;
    state.routes = data;
    state.ceiling = data.stats.price_ceiling;
    updatePriceLabel();
    if (state.selectedDest && !data.destinations.some((d) => d.destination.iata === state.selectedDest)) closeDetail(false);
    buildArcs();
    redraw(true);
    renderReadout();
    if (fly) flyToOrigin();
    if (pendingDest) {
      const want = pendingDest;
      pendingDest = null;
      if (data.destinations.some((d) => d.destination.iata === want)) selectDest(want);
    }
    if (state.selectedDest) loadAirlines(state.selectedDest, { fly: false, keep: true });
    status(data.stats.count ? "" : "nenhum destino com esses filtros", false, data.stats.count ? 0 : 4000);
  } catch (e) {
    console.error(e);
    status("API indisponível — o backend está rodando?", true);
  }
}

async function loadAirlines(iata, { fly = true, keep = false } = {}) {
  try {
    const data = await api(`/api/routes/${iata}/airlines`, { ...originParams(), ...filterParams() });
    if (state.selectedDest !== iata) return;
    const prev = keep ? currentOption()?.airline.iata : null;
    state.airlineData = data;
    const idx = prev ? data.options.findIndex((o) => o.airline.iata === prev) : -1;
    state.selectedAirline = idx >= 0 ? idx : null;
    renderDetail();
    redraw();
    if (fly) flyToRoute(data.origin, data.destination, data.distance_km);
  } catch (e) {
    console.error(e);
    status("erro ao carregar companhias", true, 4000);
  }
}

// parâmetros de URL compartilháveis: ?origin=GRU&dest=LIS
let pendingDest = new URLSearchParams(location.search).get("dest")?.toUpperCase() || null;
function setUrlParam(key, value) {
  const url = new URL(location.href);
  value ? url.searchParams.set(key, value) : url.searchParams.delete(key);
  history.replaceState(null, "", url);
}

function selectDest(iata) {
  if (state.selectedDest === iata) return;
  state.selectedDest = iata;
  setUrlParam("dest", iata);
  state.selectedAirline = null;
  state.airlineData = null;
  stopSpin();
  el.detail.hidden = false;
  el.app.classList.add("has-detail");
  el.detailContent.innerHTML = `<div class="empty">carregando…</div>`;
  redraw();
  loadAirlines(iata);
}
function closeDetail(draw = true) {
  state.selectedDest = null;
  state.selectedAirline = null;
  state.airlineData = null;
  el.detail.hidden = true;
  el.app.classList.remove("has-detail");
  setUrlParam("dest", null);
  if (draw) redraw();
}

// ---------------------------------------------------------------- painel de destino
function renderDetail() {
  const d = state.airlineData, opts = d.options;
  const r = state.routes;
  const rank = r.destinations.findIndex((x) => x.destination.iata === d.destination.iata) + 1;
  const cheapest = opts.find((o) => o.is_cheapest), fastest = opts.find((o) => o.is_fastest);

  const mp = d.month_prices;
  const max = Math.max(...mp.map((x) => x.price), 1), min = Math.min(...mp.map((x) => x.price));
  const chart = mp.length ? `
    <div class="d-section">
      <div class="label"><span>Menor tarifa por mês</span><span class="mono">${state.month ? fmtMonth(state.month) : "clique para filtrar"}</span></div>
      <div class="mchart">${mp.map((x) => `<button data-m="${x.month}" class="${x.month === state.month ? "on" : ""} ${x.price === min ? "min" : ""}"
          title="${fmtMonth(x.month)} · ${fmtMoney(x.price, d.currency)}"><i style="height:${Math.max(6, (x.price / max) * 100)}%"></i></button>`).join("")}</div>
      <div class="mchart-x mono">${mp.map((x) => `<span class="${x.month === state.month ? "on" : ""}">${MONTH_INITIALS[+x.month.slice(5) - 1]}</span>`).join("")}</div>
    </div>` : "";

  el.detailContent.innerHTML = `
    <div class="d-head">
      <div class="d-kicker label">Destino ${pad2(rank)} / ${pad2(r.stats.count)}</div>
      <h2 class="d-city">${esc(d.destination.city)}</h2>
      <div class="d-meta mono">${d.destination.iata} · ${esc(d.country_name)} · ${fmtKm(d.distance_km)} de ${d.origin.iata}<br/>
        <span class="dim">${fmtCoord(d.destination.lat, d.destination.lon)}</span></div>
    </div>
    <div class="d-figures mono">
      <div><span class="label">A partir de</span><b>${cheapest ? fmtMoney(cheapest.price, d.currency) : "—"}</b></div>
      <div><span class="label">Mais rápido</span><b>${fastest ? fmtDur(fastest.duration_min) : "—"}</b></div>
      <div><span class="label">Companhias</span><b>${pad2(opts.length)}</b></div>
    </div>
    ${chart}
    <div class="d-section" style="padding-bottom:0;border-bottom:0">
      <div class="label"><span>Opções por companhia</span><span>${state.month ? fmtMonth(state.month) : "todos os meses"}</span></div>
    </div>
    ${opts.length ? "" : `<div class="empty">Nenhuma tarifa com esses filtros.</div>`}
    <ol class="opts">${opts.map((o, i) => {
      const origin = o.origin_iata;
      const nodes = [origin, ...o.via.map((v) => v.iata), d.destination.iata];
      const path = nodes.map((n, k) => `<span class="node ${k > 0 && k < nodes.length - 1 ? "stop" : ""}">${n}</span>`).join(`<span class="leg"></span>`);
      return `<li class="opt ${i === state.selectedAirline ? "on" : ""}" data-i="${i}">
        <div class="opt-top"><span class="opt-name">${esc(o.airline.name)}<small>${o.airline.iata}</small></span>
          <span class="opt-price mono">${fmtMoney(o.price, o.currency)}</span></div>
        <div class="opt-path mono">${path}</div>
        <div class="opt-meta mono"><span><b>${fmtDur(o.duration_min)}</b></span><span>${fmtStops(o.stops)}</span>
          <span>${esc(o.baggage.toLowerCase())}</span><span>${fmtMonth(o.departure_month)}</span>${o.other_fares ? `<span>+${o.other_fares} tarifas</span>` : ""}</div>
        ${o.is_cheapest || o.is_fastest ? `<div class="tags mono">${o.is_cheapest ? `<span class="tag solid">Menor tarifa</span>` : ""}${o.is_fastest ? `<span class="tag">Rota mais rápida</span>` : ""}</div>` : ""}
      </li>`;
    }).join("")}</ol>`;

  el.detailContent.querySelectorAll(".opt").forEach((n) => n.addEventListener("click", () => {
    const i = +n.dataset.i;
    state.selectedAirline = state.selectedAirline === i ? null : i;
    renderDetail();
    redraw();
    const opt = currentOption();
    if (opt) {
      const pts = [d.origin, ...opt.via, d.destination];
      const span = Math.max(...pts.map((p) => Math.hypot(p.lat - d.origin.lat, p.lon - d.origin.lon))) * 111;
      flyToRoute(d.origin, opt.via.length ? opt.via[Math.floor(opt.via.length / 2)] : d.destination, Math.max(d.distance_km, span));
    }
  }));
  el.detailContent.querySelectorAll(".mchart button").forEach((b) => b.addEventListener("click", () => setMonth(state.month === b.dataset.m ? "" : b.dataset.m)));
}

// ---------------------------------------------------------------- quadro de destinos
function renderBoard() {
  const r = state.routes;
  if (!r) return;
  const q = norm(el.destFilter.value.trim());
  const max = r.stats.max_price || 1;
  el.destCount.textContent = pad2(r.stats.count);
  const rows = r.destinations
    .map((d, i) => ({ d, i }))
    .filter(({ d }) => !q || norm(`${d.destination.city} ${d.destination.iata} ${d.country_name}`).includes(q));
  el.destList.innerHTML = rows.map(({ d, i }) => `
    <li data-iata="${d.destination.iata}" class="${d.destination.iata === state.selectedDest ? "on" : ""}">
      <span class="rank mono">${pad2(i + 1)}</span>
      <span class="code mono">${d.destination.iata}</span>
      <span class="city">${esc(d.destination.city)}</span>
      <span class="price mono">${fmtMoney(d.min_price, d.currency)}</span>
      <span class="meter" style="grid-column:3/5"><i style="width:${Math.max(2, (d.min_price / max) * 100)}%"></i></span>
      <span class="sub mono"><span>${esc(d.country_name)}</span><span>${fmtStops(d.cheapest_stops)} · ${fmtDur(d.cheapest_duration_min)}</span></span>
    </li>`).join("") || `<li class="empty" style="display:block">Nada encontrado.</li>`;
}
el.destList.addEventListener("click", (e) => { const li = e.target.closest("li[data-iata]"); if (li) selectDest(li.dataset.iata); });
el.destList.addEventListener("mouseover", (e) => { const li = e.target.closest("li[data-iata]"); if (li) setHover(li.dataset.iata); });
el.destList.addEventListener("mouseleave", () => setHover(null));
el.destFilter.addEventListener("input", renderBoard);

function renderReadout() {
  const r = state.routes, o = r.origins[0], s = r.stats;
  const label = state.selection.type === "country" ? r.origins.map((x) => x.iata).join(" · ") : o.iata;
  el.readout.innerHTML = `<b>${label}</b> &nbsp;${fmtCoord(o.lat, o.lon)}<br/>
    ${pad2(s.count)} destinos · ${state.currency} · ${state.month ? fmtMonth(state.month) : "todos os meses"} · ${state.stops === "" ? "qualquer escala" : state.stops === "0" ? "somente direto" : "até " + state.stops + " escala(s)"}`;
  const ticks = s.count ? [s.min_price, ...s.band_limits, s.max_price] : [];
  el.scaleTicks.innerHTML = ticks.length >= 2 ? ticks.filter((_, i) => i === 0 || i === ticks.length - 1 || i === 2).map((t) => `<span>${fmtCompact(t)}</span>`).join("") : "";
}

// ---------------------------------------------------------------- origem (busca)
let comboItems = [], comboActive = 0;
function renderOriginList() {
  const q = norm(el.originSearch.value.trim());
  comboItems = [];
  for (const c of state.originCountries) {
    const cHit = !q || norm(`${c.name} ${c.code}`).includes(q);
    const aps = c.airports.filter((a) => cHit || norm(`${a.city} ${a.iata} ${a.name}`).includes(q));
    if (!aps.length) continue;
    if (c.airports.length > 1) comboItems.push({ type: "country", code: c.code, label: c.name, right: "todos" });
    for (const a of aps) comboItems.push(c.airports.length > 1
      ? { type: "airport", code: a.iata, label: a.city, right: a.iata, sub: true }
      : { type: "airport", code: a.iata, label: c.name, right: `${a.city} · ${a.iata}`, top: true });
  }
  comboActive = Math.max(0, Math.min(comboActive, comboItems.length - 1));
  el.originList.innerHTML = comboItems.map((it, i) =>
    `<li data-i="${i}" class="${it.sub ? "airport" : "country"} ${i === comboActive ? "active" : ""}"><span>${esc(it.label)}</span><span class="code mono">${esc(it.right)}</span></li>`
  ).join("") || `<li class="airport">Nenhuma origem encontrada</li>`;
  el.originList.hidden = false;
}
function pickOrigin(it) {
  el.originList.hidden = true;
  el.originSearch.value = "";
  el.originSearch.blur();
  setOrigin({ type: it.type, code: it.code });
}
el.originSearch.addEventListener("focus", renderOriginList);
el.originSearch.addEventListener("input", () => { comboActive = 0; renderOriginList(); });
el.originSearch.addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown") { comboActive++; renderOriginList(); e.preventDefault(); }
  else if (e.key === "ArrowUp") { comboActive--; renderOriginList(); e.preventDefault(); }
  else if (e.key === "Enter" && comboItems[comboActive]) pickOrigin(comboItems[comboActive]);
  else if (e.key === "Escape") { el.originList.hidden = true; el.originSearch.blur(); }
});
el.originList.addEventListener("mousedown", (e) => { const li = e.target.closest("li[data-i]"); if (li) { e.preventDefault(); pickOrigin(comboItems[+li.dataset.i]); } });
el.originSearch.addEventListener("blur", () => setTimeout(() => (el.originList.hidden = true), 120));

function countryOf(sel) {
  return state.originCountries.find((c) => (sel.type === "country" ? c.code === sel.code : c.airports.some((a) => a.iata === sel.code)));
}

function setOrigin(sel) {
  state.selection = sel;
  const country = countryOf(sel);
  if (country && !state.userPickedCurrency && state.meta.currencies.some((c) => c.code === country.currency)) {
    state.currency = country.currency;
    el.currency.value = country.currency;
  }
  state.maxPrice = null;
  el.maxPrice.value = 100;
  if (sel.type === "country") {
    el.originCard.innerHTML = `<span class="iata">${country.code}</span><span class="city">${esc(country.name)} — todos os aeroportos</span>
      <span class="meta mono">${country.airports.map((a) => a.iata).join(" · ")} · ${country.currency}</span>`;
  } else {
    const a = country.airports.find((x) => x.iata === sel.code);
    el.originCard.innerHTML = `<span class="iata">${a.iata}</span><span class="city">${esc(a.city)}, ${esc(country.name)}</span>
      <span class="meta mono">${fmtCoord(a.lat, a.lon)} · ${country.currency}</span>`;
  }
  closeDetail(false);
  setUrlParam("origin", sel.code);
  loadRoutes({ fly: true });
}

// ---------------------------------------------------------------- filtros
const sliderToPrice = (v) => Math.max(1, Math.round((state.ceiling * v) / 100));
function updatePriceLabel() {
  const v = +el.maxPrice.value;
  el.maxPriceLabel.textContent = v >= 100 || !state.ceiling ? "sem limite" : `até ${fmtMoney(sliderToPrice(v))}`;
}
let priceTimer;
el.maxPrice.addEventListener("input", () => {
  const v = +el.maxPrice.value;
  state.maxPrice = v >= 100 ? null : sliderToPrice(v);
  updatePriceLabel();
  clearTimeout(priceTimer);
  priceTimer = setTimeout(loadRoutes, 220);
});

el.stopsSeg.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  state.stops = b.dataset.v;
  el.stopsSeg.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
  loadRoutes();
});

function renderMonths() {
  el.monthsSeg.innerHTML = `<button class="all ${state.month ? "" : "on"}" data-m="">Todos</button>` +
    state.meta.months.map((m) => `<button data-m="${m}" class="${m === state.month ? "on" : ""}" title="${fmtMonth(m)}">${MONTHS_PT[+m.slice(5) - 1]}</button>`).join("");
  el.monthLabel.textContent = state.month ? fmtMonth(state.month) : "todos";
}
function setMonth(m) {
  state.month = m;
  renderMonths();
  loadRoutes();
}
el.monthsSeg.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setMonth(b.dataset.m); });

el.currency.addEventListener("change", () => {
  state.currency = el.currency.value;
  state.userPickedCurrency = true;
  state.maxPrice = null;
  el.maxPrice.value = 100;
  loadRoutes();
});

$("#resetView").addEventListener("click", () => {
  closeDetail();
  setHover(null);
  flyToOrigin(2.7, 1200);
  world.controls().autoRotate = true;
});
$("#closePanel").addEventListener("click", () => closeDetail());
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !["INPUT", "SELECT"].includes(document.activeElement.tagName)) closeDetail();
});

// ---------------------------------------------------------------- início
(async function init() {
  status("carregando…");
  try {
    const [meta, origins] = await Promise.all([api("/api/meta"), api("/api/origins")]);
    state.meta = meta;
    state.originCountries = origins;
    el.currency.innerHTML = meta.currencies.map((c) => `<option value="${c.code}">${c.code} — ${esc(c.name)}</option>`).join("");
    el.currency.value = state.currency;
    renderMonths();
    const want = new URLSearchParams(location.search).get("origin")?.toUpperCase() || "GRU";
    const isCountry = origins.some((c) => c.code === want);
    const isAirport = origins.some((c) => c.airports.some((a) => a.iata === want));
    setOrigin(isCountry ? { type: "country", code: want } : { type: "airport", code: isAirport ? want : origins[0].airports[0].iata });
  } catch (e) {
    console.error(e);
    status("não foi possível conectar à API — veja o README", true);
  }
})();
