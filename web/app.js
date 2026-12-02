/* Corridor heat dashboard. Data: web/data/*.json produced by `python -m heatrisk.build`. */
(() => {
  "use strict";

  const YEARS = [2005, 2010, 2015, 2020, 2025];
  const state = { tab: "heat", metric: "rel_lst", year: 2025, hsview: "year", budget: 100,
                  compare: false, left: 2005, right: 2025, imagery: true, selected: null };
  const $ = (id) => document.getElementById(id);
  const fmt = (v, d = 1) => (v === null || v === undefined || Number.isNaN(v) ? "–" : Number(v).toFixed(d));
  const signed = (v, d = 1) => (v === null || v === undefined ? "–" : (v > 0 ? "+" : "") + Number(v).toFixed(d));

  // Heat ramp: monsoon teal → granite pale → laterite.
  const HEAT = [[-6, "#173f4d"], [-3, "#2b7a8c"], [-1, "#9cc4c4"], [0, "#efe6cf"], [1, "#eab587"], [3, "#c8562f"], [6, "#6e170b"]];
  const WATER = [[-0.5,"#b37842"],[0,"#f4eedc"],[0.5,"#167398"]];
  const NDVI = [[0.05, "#cdb98f"], [0.2, "#b9b77a"], [0.35, "#7fa65a"], [0.5, "#3e7f3a"], [0.65, "#1d5228"]];
  const NDBI = [[-0.25, "#2f6b4a"], [-0.1, "#9cb48f"], [0, "#e7e1d2"], [0.1, "#b49aa6"], [0.25, "#5b3f5e"]];

  let cells, summary, stations, maps = [], ranges = {};

  const groups = {school:["Education","#65d9fc"], health:["Health","#ee93cb"], bus_stop:["Bus stops","#aeed78"]};
  const byCell = new Map();
  let analysis, facilities, ranked, walking;
  function zoneField() {
    return $("zone").value === "year" ? "hot_" + state.year : $("zone").value;
  }
  let areaTools;
  function prepareAnalysis() {
    cells.features.forEach(f => byCell.set(f.properties.cell_id, f));
    ranked = cells.features.filter(f => f.properties.priority_rank > 0)
      .sort((a,b) => a.properties.priority_rank - b.properties.priority_rank);
    facilities = {type:"FeatureCollection", features:analysis.facilities.map(([lon,lat,group,id]) => {
      const p = byCell.get(id).properties;
      const flags = Object.fromEntries(YEARS.map(y => ["hot_"+y,p["hot_"+y]]));
      return {type:"Feature",properties:{group,...flags,persistent:p.persistent,emerging_2025:p.emerging_2025},
        geometry:{type:"Point",coordinates:[lon,lat]}};
    })};
  }
  function focusCell(f) {
    select(f.id);
    const ring = f.geometry.coordinates[0];
    maps[0].flyTo({center:ring[0].map((v,i) => (v+ring[2][i])/2),zoom:14});
    $("drawer").open = true;
  }
  function plot(labels, values, maximum) {
    return labels.map((label,i) => '<div class="plot-row"><span>'+label+'</span><meter min="0" max="'+maximum+'" value="'+values[i]+'"></meter><b>'+values[i]+'</b></div>').join("");
  }
  function renderCooling() {
    const year = state.year, profile = analysis.cooling[year][$("cool-source").value];
    const bands = profile.bands || [];
    const extent = Math.max(1,...bands.map(b => Math.abs(b.mean_rel_lst || 0)));
    const rows = bands.map((b,i) => {
      const v = b.mean_rel_lst, width = Math.abs(v || 0)/extent*48;
      return '<tr><td>'+ (i ? bands[i-1].upper_m : 0)+'–'+b.upper_m+'</td><td class="profile-bar"><i style="left:'+(v<0?50-width:50)+'%;width:'+width+'%"></i></td><td>'+signed(v,2)+'</td><td>'+b.n+'</td></tr>';
    });
    $("profile").innerHTML = '<h3>'+year+' · Mean relative surface temperature</h3><table><thead><tr><th>Metres</th><th>− / +</th><th>°C</th><th>Cells</th></tr></thead><tbody>'+rows.join("")+'</tbody></table><p>Source cells · '+profile.n_source_cells+'</p>';
  }
  function setupTools() {
    $("groups").insertAdjacentHTML("beforeend",Object.entries(groups).map(([k,[label,color]]) =>
      '<label><input type="checkbox" value="'+k+'" checked> <span style="color:'+color+'">●</span> '+label+' · <b id="count-'+k+'"></b></label>').join(""));
    for (const id of ["groups","zone","cool-source","opacity","walking"]) $(id).addEventListener("input", repaint);
    $("shortlist").onclick = e => { const b=e.target.closest("button"); if(b) focusCell(byCell.get(b.value)); };
    $("csv").onclick = () => {
      const rows=[["rank","cell_id","score","heat","persistence","deficit","exposure","schools","health","bus_stops","indicative_cooling_c"]];
      for(const {properties:p} of ranked.slice(0,state.budget)) {
        const s=analysis.scores[p.cell_id];
        rows.push([p.priority_rank,p.cell_id,p.priority_score,s.heat,s.persistence,s.deficit,s.exposure,p.n_school,p.n_health,p.n_bus_stop,p.indicative_cooling_c]);
      }
      const a=document.createElement("a");
      a.href=URL.createObjectURL(new Blob([rows.map(r=>r.join(",")).join("\n")],{type:"text/csv"}));
      a.download="greening-top-"+state.budget+".csv"; a.click(); setTimeout(()=>URL.revokeObjectURL(a.href),1000);
    };
    for(const station of stations.features) $("places").append(new Option(station.properties.name,station.properties.name));
    $("search").onsubmit = e => {
      e.preventDefault();
      const q=$("query").value.trim().toLowerCase(), cell=byCell.get(q);
      const station=stations.features.find(f=>f.properties.name.toLowerCase()===q);
      if(cell) focusCell(cell);
      else if(station) maps[0].flyTo({center:station.geometry.coordinates,zoom:14});
      $("search-status").textContent=cell||station ? "Found" : "No matching cell or station";
    };
    $("reset-map").onclick=()=>maps[0].fitBounds([[77.546,12.646],[77.854,12.953]],{padding:45});
    $("share").onclick=async()=>{
      const q=new URLSearchParams();
      for(const k of ["tab","metric","year","hsview","budget","left","right","compare","imagery"]) q.set(k,state[k]);
      for(const id of ["zone","cool-source","opacity"]) q.set(id,$(id).value);
      q.set("groups",Array.from($("groups").querySelectorAll(":checked"),x=>x.value).join(","));
      if(state.selected!==null) q.set("cell",cells.features[state.selected].properties.cell_id);
      const m=maps[0], c=m.getCenter();
      q.set("view",[c.lng,c.lat,m.getZoom()].map(v=>v.toFixed(5)).join(","));
      const url=new URL(location.href); url.hash=q.toString(); history.replaceState(null,"",url);
      try { await navigator.clipboard.writeText(url.href); $("search-status").textContent="Link copied"; }
      catch { $("search-status").textContent="Copy the updated address from your browser"; }
    };
  }
  function restoreView() {
    const q=new URLSearchParams(location.hash.slice(1));
    if(!q.size) return;
    for(const k of ["metric","hsview"]) {
      const r=Array.from(document.getElementsByName(k)).find(x=>x.value===q.get(k));
      if(r) {state[k]=r.value;r.checked=true;}
    }
    for(const k of ["left","right","year"]) if(YEARS.includes(+q.get(k))) state[k]=+q.get(k);
    $("left-year").value=state.left; $("right-year").value=state.right;
    for(const id of ["budget","opacity","zone","cool-source"]) if(q.has(id)) {
      const el=$(id); if(!el.options || Array.from(el.options).some(o=>o.value===q.get(id))) el.value=q.get(id);
    }
    state.budget=+$("budget").value;
    state.imagery=$("imagery").checked=q.get("imagery")!=="false";
    if(q.has("groups")) $("groups").querySelectorAll("input").forEach(i=>i.checked=q.get("groups").split(",").includes(i.value));
    const tab=Array.from(document.querySelectorAll(".tabs button")).find(b=>b.dataset.tab===q.get("tab"));
    setTab(tab?.dataset.tab || "heat");
    if(state.tab==="heat" && q.get("compare")==="true") { $("compare").checked=true; setCompare(true); }
    const cell=byCell.get(q.get("cell")); if(cell) select(cell.id);
    const view=(q.get("view")||"").split(",").map(Number);
    if(view.length===3 && view.every(Number.isFinite) && Math.abs(view[1])<=85) maps[0].jumpTo({center:view.slice(0,2),zoom:view[2]});
  }

  function ramp(field, stops) {
    const expr = ["interpolate", ["linear"], ["get", field]];
    stops.forEach(([v, c]) => expr.push(v, c));
    return ["case", ["==", ["typeof", ["get", field]], "number"], expr, "rgba(0,0,0,0)"];
  }

  function scaled(stops, lo, hi) {
    const a = stops[0][0], b = stops[stops.length - 1][0];
    return stops.map(([v, c]) => [lo + (v - a) / (b - a) * (hi - lo), c]);
  }

  function pct(arr, p) {
    const v = arr.filter((x) => x !== null).sort((x, y) => x - y);
    return v[Math.floor((v.length - 1) * p)];
  }

  // --- Paint for the current state -------------------------------------------------------
  function temperatureRange(year) {
    if (!state.compare) return ranges["lst_c_"+year];
    const a=ranges["lst_c_"+state.left], b=ranges["lst_c_"+state.right];
    return [Math.min(a[0],b[0]), Math.max(a[1],b[1])];
  }
  function fillFor(year) {
    if (state.tab === "exposure") return ["case",["==",["get",zoneField()],1],"#c8562f","rgba(0,0,0,0)"];
    if (state.tab === "cooling") return ramp("rel_lst_"+year, HEAT);
    if (state.tab === "hotspots") {
      const f = state.hsview === "year" ? `hot_${year}` : state.hsview === "persistent" ? "persistent" : "emerging_2025";
      return ["case", ["==", ["get", f], 1], "#c8562f", "rgba(239,230,207,0.2)"];
    }
    if (state.tab === "green") {
      return ["case", ["all", [">=", ["get", "priority_rank"], 1], ["<=", ["get", "priority_rank"], state.budget]],
        "#3e9b55", "rgba(239,230,207,0.2)"];
    }
    if (state.tab === "metro") return ramp("rel_lst_change_2015_2025", scaled(HEAT, -3, 3));
    switch (state.metric) {
      case "rel_lst": return ramp(`rel_lst_${year}`, HEAT);
      case "lst_c": return ramp(`lst_c_${year}`, scaled(HEAT, ...temperatureRange(year)));
      case "ndwi": return ramp("ndwi_"+year, WATER);
      case "ndvi": return ramp(`ndvi_${year}`, NDVI);
      case "ndbi": return ramp(`ndbi_${year}`, NDBI);
      case "change": return ramp("rel_lst_change_2015_2025", scaled(HEAT, -3, 3));
      default: return "#888";
    }
  }

  function legendHTML() {
    const bar = (stops, ticks, caption) => {
      const g = stops.map(([, c], i) => `${c} ${(i / (stops.length - 1)) * 100}%`).join(",");
      return `<div class="caption">${caption}</div><div class="bar" style="background:linear-gradient(to right,${g})"></div>
        <div class="ticks">${ticks.map((t) => `<span>${t}</span>`).join("")}</div>`;
    };
    if (["exposure","hotspots"].includes(state.tab)) return "Orange · Hotspot zone";
    if (state.tab === "green") return "Green · Prioritized cells";
    if (state.tab === "metro") return bar(HEAT,["−3 °C","0","+3 °C"],"Relative warming 2015–25");
    if (state.metric === "ndwi" && state.tab !== "cooling") return bar(WATER,["−0.5","0","+0.5"],"Water index");
    if (state.tab === "cooling" || state.metric === "rel_lst") return bar(HEAT, ["−6 °C", "0", "+6 °C"], "Cooler or hotter than the corridor median");
    if (state.metric === "lst_c") { const [lo, hi] = temperatureRange(state.year); return bar(HEAT, [`${fmt(lo)} °C`, `${fmt(hi)} °C`], `Surface temperature, Jan–Apr ${state.compare ? state.left+" / "+state.right : state.year}`); }
    if (state.metric === "ndvi") return bar(NDVI, ["bare", "", "dense green"], "Vegetation (NDVI)");
    if (state.metric === "ndbi") return bar(NDBI, ["green", "", "built-up"], "Built-up index (NDBI)");
    return bar(scaled(HEAT, -3, 3), ["cooled 3 °C", "no change", "warmed 3 °C"], "Change in relative temperature, 2015 → 2025");
  }

  function repaint() {
    areaTools.refreshMaps();
    const yrs = state.compare ? [state.left, state.right] : [state.year];
    maps.forEach((m, i) => {
      if (!m.getLayer("cells")) return;
      m.setPaintProperty("cells", "fill-color", fillFor(yrs[i] ?? state.year));
      m.setPaintProperty("cells", "fill-opacity", +$("opacity").value/100);
      m.setLayoutProperty("imagery", "visibility", state.imagery ? "visible" : "none");
      const enabled=Array.from($("groups").querySelectorAll(":checked"), el=>el.value);
      m.setLayoutProperty("facilities","visibility",state.tab==="exposure"?"visible":"none");
      m.setFilter("facilities",["all",["==",["get",zoneField()],1],["in",["get","group"],["literal",enabled]]]);
      const showMetro = state.tab === "metro";
      ["catchments", "stations", "station-labels"].forEach((id) => m.setLayoutProperty(id, "visibility", showMetro || id === "stations" ? "visible" : "none"));
      if (walking) m.setLayoutProperty("walking", "visibility", showMetro && $("walking").checked ? "visible" : "none");
    });
    $("legend").innerHTML = $("map-legend").innerHTML = legendHTML();
    $("compare-labels").hidden=!state.compare;
    $("compare-labels").textContent="Left "+state.left+"  |  Right "+state.right;
    if(state.selected!==null) select(state.selected);
    if(state.tab==="cooling") renderCooling();
    if(state.tab==="exposure") {
      const totals={school:0,health:0,bus_stop:0};
      for(const f of facilities.features) if(f.properties[zoneField()]) totals[f.properties.group]++;
      for(const k of Object.keys(groups)) $("count-"+k).textContent=totals[k];
      const zone = $("zone").value;
      const residents = {
        year: summary.annual_hotspot_population_2020?.[state.year],
        persistent: summary.exposure.persistent_hotspot.population_2020,
        emerging_2025: summary.exposure.emerging_2025_hotspot.population_2020,
      }[zone];
      $("population").hidden = !Number.isFinite(residents);
      $("population").textContent = Number.isFinite(residents)
        ? `${Math.round(residents).toLocaleString()} estimated 2020 residents in this footprint (GHS-POP).` : "";
    }
    document.querySelectorAll("#years button").forEach((b) => b.setAttribute("aria-checked", String(+b.dataset.year === state.year)));
    if (state.tab === "hotspots") renderHotspots();
    if (state.tab === "green") renderGreen();
  }

  // --- Data --------------------------------------------------------------------------------
  function buildCells(raw) {
    const { node_lon: X, node_lat: Y, columns: C, n } = raw;
    const keys = Object.keys(C);
    const features = new Array(n);
    for (let i = 0; i < n; i++) {
      const r = C.row[i], c = C.col[i];
      const props = {};
      for (const k of keys) props[k] = C[k][i];
      features[i] = { type: "Feature", id: i, properties: props, geometry: { type: "Polygon", coordinates: [[
        [X[r][c], Y[r][c]], [X[r][c + 1], Y[r][c + 1]], [X[r + 1][c + 1], Y[r + 1][c + 1]], [X[r + 1][c], Y[r + 1][c]], [X[r][c], Y[r][c]]]] } };
    }
    YEARS.forEach((y) => { ranges[`lst_c_${y}`] = [pct(C[`lst_c_${y}`], 0.02), pct(C[`lst_c_${y}`], 0.98)]; });
    return { type: "FeatureCollection", features };
  }

  function addLayers(m) {
    m.addSource("imagery", { type: "raster", tileSize: 256, maxzoom: 18,
      tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
      attribution: "Imagery © Esri, Maxar, Earthstar Geographics" });
    m.addLayer({ id: "imagery", type: "raster", source: "imagery", paint: { "raster-saturation": -0.6, "raster-brightness-max": 0.75 } });
    m.addSource("cells", { type: "geojson", data: cells });
    m.addLayer({ id: "cells", type: "fill", source: "cells", paint: { "fill-color": "#888", "fill-opacity": 0.8, "fill-antialias": false } });
    m.addLayer({ id: "cell-sel", type: "line", source: "cells", paint: { "line-color": "#f2c200", "line-width": 4 },
      filter: ["==", ["id"], -1] });
    m.addSource("lakes", { type: "geojson", data: "data/lakes.geojson" });
    m.addLayer({ id: "lakes", type: "line", source: "lakes", paint: { "line-color": "#bfe3ff", "line-width": 0.8, "line-opacity": 0.8 } });
    m.addSource("facilities",{type:"geojson",data:facilities});
    m.addLayer({id:"facilities",type:"circle",source:"facilities",layout:{visibility:"none"},
      paint:{"circle-color":["match",["get","group"],"school",groups.school[1],"health",groups.health[1],groups.bus_stop[1]],"circle-radius":4,"circle-stroke-width":1,"circle-stroke-color":"#17212a"}});
    m.addSource("catchments", { type: "geojson", data: "data/catchments.geojson" });
    m.addLayer({ id: "catchments", type: "line", source: "catchments", paint: { "line-color": "#f2c200", "line-width": 1.5, "line-dasharray": [2, 1.5] } });
    if (walking) {
      m.addSource("walking", { type: "geojson", data: walking, attribution: "© OpenStreetMap contributors (ODbL) · Valhalla" });
      m.addLayer({ id: "walking", type: "line", source: "walking",
        paint: { "line-color": ["case", ["==", ["get", "needs_entrance_review"], true], "#ff9f64", "#65e2ba"], "line-width": 2 } });
    }
    m.addSource("stations", { type: "geojson", data: stations });
    m.addLayer({ id: "stations", type: "circle", source: "stations",
      paint: { "circle-radius": ["case", ["in", "yellow", ["get", "line"]], 5, 3],
               "circle-color": ["case", ["in", "yellow", ["get", "line"]], "#f2c200", "#dfe7ec"],
               "circle-stroke-color": "#1d2a34", "circle-stroke-width": 1.5 } });
    m.addLayer({ id: "station-labels", type: "symbol", source: "stations", filter: ["in", "yellow", ["get", "line"]],
      layout: { "text-field": ["get", "name"], "text-size": 11, "text-offset": [0.8, 0], "text-anchor": "left",
                "text-font": ["Noto Sans Regular"] },
      paint: { "text-color": "#f2c200", "text-halo-color": "#1d2a34", "text-halo-width": 1.5 } });
  }

  function makeMap(container) {
    const m = new maplibregl.Map({
      container, attributionControl: { compact: true },
      style: { version: 8, glyphs: "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf", sources: {}, layers: [
        { id: "bg", type: "background", paint: { "background-color": "#0f1a21" } }] },
      bounds: [[77.546, 12.646], [77.854, 12.953]], fitBoundsOptions: { padding: { top: 20, bottom: 90, left: 20, right: 20 } },
      maxBounds: [[77.35, 12.5], [78.05, 13.1]], dragRotate: false, pitchWithRotate: false,
    });
    if(container==="map") m.addControl(new maplibregl.ScaleControl({unit:"metric"}),"bottom-left");
    m.on("load", () => { addLayers(m); areaTools.addLayers(m); repaint(); });
    m.on("click", "cells", (e) => {
      const id = e.features[0].id;
      if (state.tab === "areas") areaTools.pick(cells.features[id].properties);
      else select(id);
    });
    m.on("mouseenter", "cells", () => { m.getCanvas().style.cursor = "pointer"; });
    m.on("mouseleave", "cells", () => { m.getCanvas().style.cursor = ""; });
    return m;
  }

  // --- Inspector -----------------------------------------------------------------------------
  function sparkline(values, opts = {}) {
    const w = 300, h = 110, pad = 26;
    const vals = values.map((v) => (v === null ? NaN : v));
    const ok = vals.filter((v) => !Number.isNaN(v));
    const lo = Math.min(-2, ...ok), hi = Math.max(2, ...ok);
    const x = (i) => pad + (i * (w - 2 * pad)) / (vals.length - 1);
    const y = (v) => h - 22 - ((v - lo) / (hi - lo)) * (h - 40);
    const pts = vals.map((v, i) => (Number.isNaN(v) ? null : `${x(i)},${y(v)}`)).filter(Boolean).join(" ");
    const dots = vals.map((v, i) => Number.isNaN(v) ? "" :
      `<circle cx="${x(i)}" cy="${y(v)}" r="${opts.hot?.[i] ? 4.5 : 3}" fill="${opts.hot?.[i] ? "#c8562f" : "#dfe7ec"}"/>
       <text x="${x(i)}" y="${y(v) - 8}" text-anchor="middle" class="lbl">${signed(v)}</text>`).join("");
    const labels = YEARS.map((yr, i) => `<text x="${x(i)}" y="${h - 4}" text-anchor="middle">${yr}</text>`).join("");
    return `<svg viewBox="0 0 ${w} ${h}"><line x1="${pad}" x2="${w - pad}" y1="${y(0)}" y2="${y(0)}" stroke="#3a4c57" stroke-dasharray="3 3"/>
      <polyline points="${pts}" fill="none" stroke="#f2c200" stroke-width="2"/>${dots}${labels}</svg>`;
  }

  function select(i) {
    state.selected = i;
    maps.forEach((m) => m.getLayer("cell-sel") && m.setFilter("cell-sel", ["==", ["id"], i ?? -1]));
    if (i === null) { $("inspector").hidden = true; return; }
    const p = cells.features[i].properties;
    $("inspector").hidden = false;
    $("insp-title").textContent = `Cell ${p.cell_id}`;
    $("insp-chart").innerHTML = `<p class="note">Temperature vs corridor median (°C); red dots are hotspot years</p>` +
      sparkline(YEARS.map((y) => p[`rel_lst_${y}`]), { hot: YEARS.map((y) => p[`hot_${y}`] === 1) });
    const rows = [
      ...[["lst_c","Surface temp."," °C"],["ndvi","NDVI",""],["ndbi","NDBI",""],["ndwi","NDWI",""]].map(([key,label,unit])=>{
        const value=y=>p[key+"_"+y], digits=key==="lst_c"?1:2;
        if(!state.compare) return [label+" "+state.year,fmt(value(state.year),digits)+unit];
        const l=value(state.left), r=value(state.right);
        return [label+" "+state.left+" → "+state.right,fmt(l,digits)+" → "+fmt(r,digits)+unit+" (Δ "+signed(l==null||r==null?null:r-l,digits)+")"];
      }),
      ["Hotspot years", `${p.hot_years} of 5`],
      ["Nearest Yellow Line station", `${p.nearest_yellow}, ${(p.dist_yellow_m / 1000).toFixed(1)} km`],
      ["Schools / clinics / bus stops", `${p.n_school} / ${p.n_health} / ${p.n_bus_stop}`],
      ["Greening rank", p.priority_rank > 0 ? `${p.priority_rank} of ${summary.priority.eligible_cells}` : "not ranked"],
    ];
    if (p.priority_rank > 0) rows.push(["Estimated cooling if greened", `${fmt(p.indicative_cooling_c, 2)} °C`]);
    if(analysis.scores[p.cell_id]) for(const [k,v] of Object.entries(analysis.scores[p.cell_id])) rows.push([k+" contribution",fmt(v,3)]);
    if (p.population_2020 !== null && p.population_2020 !== undefined) rows.push(["Estimated residents (2020)", fmt(p.population_2020, 0)]);
    if (Number.isFinite(p.bldg_height_m_2023)) rows.push(["Estimated building height (2023)", `${fmt(p.bldg_height_m_2023)} m`]);
    $("insp-facts").innerHTML = rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("");
  }

  // --- Panels ---------------------------------------------------------------------------------
  function renderHotspots() {
    const h = summary.hotspots;
    const facts = [
      [`Hot cells in ${state.year}`, h.hot_cells_by_year[state.year]],
      ["Hot in 3+ of 5 years", h.persistent_cells],
      ["New by 2025", h.emerging_2025_cells],
      ["Share of persistent hotspots in settled cells", `${Math.round(summary.settlement_heat_contrast.share_of_persistent_hotspots_in_settled_cells * 100)}%`],
      ["Settled cells hotter than others (2025)", `${signed(summary.settlement_heat_contrast.mean_rel_lst_settled_minus_other_c["2025"])} °C`],
    ];
    $("hs-facts").innerHTML = facts.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("");
    const b = h.backtest;
    const counts=YEARS.map(y=>h.hot_cells_by_year[y]);
    $("annual-chart").innerHTML=plot(YEARS,counts,Math.max(...counts));
    $("auc-chart").innerHTML=plot(["2020 heat","2015–20 trend"],[fmt(b.auc_rel_lst_2020,2),fmt(b.auc_rel_lst_change_2015_2020,2)],1);
    $("hs-note").textContent = `Could 2020 have warned us? Among cells not hot in 2015 or 2020, 2020 relative surface temperature as the predictor identifies the ${b.new_2025_hotspots} cells that turned hot by 2025 better than chance (AUC ${fmt(b.auc_rel_lst_2020, 2)}); the 2015→2020 trend does not (AUC ${fmt(b.auc_rel_lst_change_2015_2020, 2)}).`;
  }

  function renderGreen() {
    $("shortlist").innerHTML=ranked.slice(0,state.budget).map(({properties:p})=>
      `<tr><td>${p.priority_rank}</td><td><button value="${p.cell_id}">${p.cell_id}</button></td><td>${fmt(p.priority_score,3)}</td><td>${p.n_school+p.n_health+p.n_bus_stop}</td></tr>`).join("");
    $("budget-out").textContent = state.budget;
    let area = 0, cool = 0, n = 0, sch = 0, hl = 0, bus = 0;
    for (const f of cells.features) {
      const p = f.properties;
      if (p.priority_rank >= 1 && p.priority_rank <= state.budget) {
        n++; area += 0.09; cool += p.indicative_cooling_c || 0; sch += p.n_school; hl += p.n_health; bus += p.n_bus_stop;
      }
    }
    const facts = [["Area covered by selected cells", `${fmt(area, 1)} km²`], ["Average estimated cooling", `${fmt(cool / Math.max(n, 1), 2)} °C`],
      ["Schools inside", sch], ["Clinics and hospitals inside", hl], ["Bus stops inside", bus],
      ["Exposure measured by", summary.priority.exposure_basis === "population_2020" ? "residents (GHS-POP 2020)" : "facility counts (OSM)"]];
    $("green-facts").innerHTML = facts.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("");
  }

  function didChart() {
    const order = [["2005_2015", "Before works, 2005→15"], ["2015_2020", "Early works, 2015→20"], ["2020_2025", "Late works, 2020→25"], ["2015_2025", "Whole period, 2015→25"]];
    const w = 310, rowH = 38, h = order.length * rowH + 34, x0 = 140, span = w - x0 - 8;
    const lo = -1, hi = 1.2, X = (v) => x0 + ((v - lo) / (hi - lo)) * span;
    const rows = order.map(([k, lab], i) => {
      const c = summary.metro.contrasts[k], y = 24 + i * rowH;
      const [a, b] = c.ci95_station_cluster_bootstrap;
      return `<text x="0" y="${y + 4}" class="lbl">${lab}</text>
        <line x1="${X(a)}" x2="${X(b)}" y1="${y}" y2="${y}" stroke="#9fb1bc" stroke-width="2"/>
        <circle cx="${X(c.did_rel_lst_c)}" cy="${y}" r="5" fill="${k === "2015_2025" ? "#f2c200" : "#dfe7ec"}"/>
        <text x="${X(c.did_rel_lst_c)}" y="${y - 9}" text-anchor="middle">${signed(c.did_rel_lst_c, 2)}</text>`;
    }).join("");
    $("did-chart").innerHTML = `<svg viewBox="0 0 ${w} ${h}">
      <line x1="${X(0)}" x2="${X(0)}" y1="4" y2="${h - 18}" stroke="#3a4c57"/>
      ${rows}<text x="${X(0)}" y="${h - 16}" text-anchor="middle">0</text>
      <text x="${w - 2}" y="${h - 2}" text-anchor="end">station areas warmer (°C)</text></svg>
      <p class="note">Dot: extra warming near stations (°C). Line: 95% range from resampling stations. A range that crosses 0 means no clear effect.</p>`;
    const g = summary.metro.distance_gradient, gw = 310, gh = 120, bw = (gw - 20) / g.length;
    const gmax = Math.max(...g.map((d) => Math.abs(d.mean_change_rel_lst_2015_2025)), 1);
    $("grad-chart").innerHTML = `<svg viewBox="0 0 ${gw} ${gh}"><line x1="10" x2="${gw - 10}" y1="${gh / 2}" y2="${gh / 2}" stroke="#3a4c57"/>` +
      g.map((d, i) => { const v = d.mean_change_rel_lst_2015_2025, bh = Math.abs(v) / gmax * (gh / 2 - 22);
        const y = v >= 0 ? gh / 2 - bh : gh / 2;
        return `<rect x="${12 + i * bw}" y="${y}" width="${bw - 8}" height="${bh}" fill="${v >= 0 ? "#c8562f" : "#2b7a8c"}"/>
          <text x="${12 + i * bw + (bw - 8) / 2}" y="${v >= 0 ? y - 4 : y + bh + 12}" text-anchor="middle" class="lbl">${signed(v)}</text>
          <text x="${12 + i * bw + (bw - 8) / 2}" y="${gh - 2}" text-anchor="middle">${d.band_m[0] / 1000}–${d.band_m[1] / 1000} km</text>`; }).join("") +
      `</svg><p class="note">Unmatched averages: the near-station areas were already different in 2015, which is why the matched comparison above is the fairer test.</p>`;
    const per = Object.entries(summary.metro.per_station_2015_2025).sort((a, b) => b[1].did_2015_2025 - a[1].did_2015_2025);
    $("station-list").innerHTML = per.map(([name, v]) => `<li data-name="${name}"><span class="name">${name}</span><span class="val">${signed(v.did_2015_2025, 2)} °C</span></li>`).join("");
    $("station-list").querySelectorAll("li").forEach((li) => li.addEventListener("click", () => {
      const s = stations.features.find((f) => f.properties.name === li.dataset.name);
      if (s) maps.forEach((m) => m.flyTo({ center: s.geometry.coordinates, zoom: 14 }));
    }));
  }

  // --- Controls -------------------------------------------------------------------------------
  function setTab(tab) {
    if(tab!=="heat" && state.compare) { $("compare").checked=false; setCompare(false); }
    areaTools.cancelCorner();
    if(tab==="areas") select(null);
    state.tab = tab;
    document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === tab)));
    document.querySelectorAll(".panel").forEach((p) => { p.hidden = p.dataset.panel !== tab; });
    $("years").hidden = state.compare || tab === "metro" || tab === "green";
    repaint();
  }

  function setCompare(on) {
    state.compare = on;
    $("compare-pick").hidden = !on;
    $("map-right").hidden = !on;
    $("swipe").hidden = !on;
    $("years").hidden = on || state.tab === "metro" || state.tab === "green";
    if (on && maps.length === 1) {
      const m2 = makeMap("map-right");
      maps.push(m2);
      let syncing = false;
      const sync = (a, b) => a.on("move", () => { if (syncing) return; syncing = true; b.jumpTo({ center: a.getCenter(), zoom: a.getZoom() }); syncing = false; });
      sync(maps[0], m2); sync(m2, maps[0]);
    }
    if (maps[1] && on) { maps[1].resize(); maps[1].jumpTo({center:maps[0].getCenter(),zoom:maps[0].getZoom()}); }
    repaint();
  }

  function initSwipe() {
    const el = $("swipe"), stage = el.parentElement;
    const move = (clientX) => {
      const r = stage.getBoundingClientRect();
      const f = Math.min(0.95, Math.max(0.05, (clientX - r.left) / r.width));
      el.style.left = `${f * 100}%`;
      $("map-right").style.clipPath = `inset(0 0 0 ${f * 100}%)`;
    };
    let dragging = false;
    el.addEventListener("pointerdown", (e) => { dragging = true; el.setPointerCapture(e.pointerId); });
    el.addEventListener("pointermove", (e) => dragging && move(e.clientX));
    el.addEventListener("pointerup", () => { dragging = false; });
    el.addEventListener("keydown", (e) => {
      const r = stage.getBoundingClientRect(), cur = el.getBoundingClientRect().left + 2;
      if (e.key === "ArrowLeft") move(cur - r.width * 0.05);
      if (e.key === "ArrowRight") move(cur + r.width * 0.05);
    });
  }

  function initControls() {
    $("years").innerHTML = YEARS.map((y) => `<button role="radio" data-year="${y}" aria-checked="${y === state.year}">${y}</button>`).join("");
    $("years").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { state.year = +b.dataset.year; repaint(); } });
    document.addEventListener("keydown", (e) => {
      if (e.target.matches("input, select") || state.compare) return;
      const i = YEARS.indexOf(state.year);
      if (e.key === "ArrowRight" && i < YEARS.length - 1) { state.year = YEARS[i + 1]; repaint(); }
      if (e.key === "ArrowLeft" && i > 0) { state.year = YEARS[i - 1]; repaint(); }
    });
    document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));
    document.querySelectorAll('input[name="metric"]').forEach((r) => r.addEventListener("change", () => { state.metric = r.value; repaint(); }));
    document.querySelectorAll('input[name="hsview"]').forEach((r) => r.addEventListener("change", () => { state.hsview = r.value; repaint(); }));
    $("budget").addEventListener("input", (e) => { state.budget = +e.target.value; repaint(); });
    $("imagery").addEventListener("change", (e) => { state.imagery = e.target.checked; repaint(); });
    $("compare").addEventListener("change", (e) => setCompare(e.target.checked));
    ["left-year", "right-year"].forEach((id, k) => {
      $(id).innerHTML = YEARS.map((y) => `<option value="${y}">${y}</option>`).join("");
      $(id).value = k ? state.right : state.left;
      $(id).addEventListener("change", (e) => { state[k ? "right" : "left"] = +e.target.value; repaint(); });
    });
    $("insp-close").addEventListener("click", () => select(null));
    initSwipe();
  }

  async function main() {
    try {
      const load = (u) => fetch(u).then((r) => { if (!r.ok) throw new Error(`${u}: HTTP ${r.status}`); return r.json(); });
      const [raw, sum, st, extra, routes] = await Promise.all([
        ...["data/cells.json", "data/summary.json", "data/stations.geojson", "data/analysis.json"].map(load),
        load("data/walking_catchments.geojson").catch(() => null),
      ]);
      summary = sum; stations = st; cells = buildCells(raw); analysis=extra; walking = routes; prepareAnalysis();
    } catch (err) {
      $("loading").textContent = `Could not load the data (${err.message}). Serve this folder over HTTP, for example: python -m http.server -d web`;
      return;
    }
    $("caveats").innerHTML = summary.caveats.map((c) => `<li>${c}</li>`).join("");
    $("build-info").textContent = `Built ${summary.generated_utc.slice(0, 10)} from commit ${summary.code_commit || "uncommitted"}; thermal release ${summary.inputs.thermal_release}.`;
    $("walking-control").hidden = $("walking-note").hidden = !walking;
    const post = summary.metro_post_opening;
    if (post?.status === "exploratory") {
      const [lo, hi] = post.ci95_station_bootstrap_c;
      $("post-opening-value").textContent =
        `${signed(post.contrast_c, 2)} °C relative to matched cells (95% range ${signed(lo, 2)} to ${signed(hi, 2)} °C, ${post.matched_treated_cells} station-area cells).`;
      $("post-opening").hidden = false;
    }
    const building = summary.building_association;
    if (building) {
      $("building-result").textContent = `Among ${building.cells.toLocaleString()} cells with height observations, adding building height to the presence and vegetation model changed the 2025 temperature fit by ${signed(building.r2_gain * 100, 2)} percentage points of explained variance.`;
      $("building-association").hidden = false;
    }
    areaTools = createAreaTools(byCell, maps, YEARS, state);
    $("mark-inspected").onclick = () => {
      const p = cells.features[state.selected].properties;
      setTab("areas");
      areaTools.mark(p);
    };
    setupTools();
    initControls();
    didChart();
    const m = makeMap("map");
    maps.push(m);
    restoreView();
    // Hide the cover once the cells are drawn; satellite tiles may keep loading behind it.
    const ready = (e) => { if (e.sourceId === "cells" && m.isSourceLoaded("cells")) { $("loading").hidden = true; m.off("sourcedata", ready); } };
    m.on("sourcedata", ready);
  }

  main();
})();
