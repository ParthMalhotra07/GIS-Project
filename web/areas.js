/* Two disjoint groups on the corridor's 300 m analysis grid. */
function createAreaTools(byCell, maps, years, state) {
  "use strict";
  const el = id => document.getElementById(id);
  const storageKey = "corridor-heat:area-comparison:v1";
  const groups = {A: new Set(), B: new Set()};
  const history = [];
  let corner = null, worker = null, preview = null;
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    for (const key of ["A", "B"]) {
      for (const id of saved?.[key] || []) {
        if (byCell.has(id) && !groups.A.has(id)) groups[key].add(id);
      }
    }
  } catch { /* Private browsing can restrict storage. */ }

  function refreshMaps() {
    for (const map of maps) {
      for (const key of ["A", "B"]) {
        const layer = "marked-" + key;
        if (!map.getLayer(layer)) continue;
        map.setLayoutProperty(layer, "visibility", state.tab === "areas" ? "visible" : "none");
        map.setFilter(layer, ["in", ["get","cell_id"], ["literal", [...groups[key]]]]);
      }
      if (map.getLayer("match-preview")) map.setFilter("match-preview",["in",["get","cell_id"],["literal",preview?.ids || []]]);
      if (map.getLayer("box-start")) map.setFilter("box-start", ["==", ["get","cell_id"], corner?.cell_id || ""]);
    }
  }
  function addLayers(map) {
    map.addLayer({id:"match-preview",type:"line",source:"cells",filter:["==",["get","cell_id"],""],
      paint:{"line-color":"#fff","line-width":3,"line-dasharray":[2,1]}});
    for (const [key,color] of [["A","#32e0ef"],["B","#fa81d5"],["corner","#ffffff"]]) {
      map.addLayer({id:key === "corner" ? "box-start" : "marked-"+key, type:"line", source:"cells",
        filter:["==",["get","cell_id"],""], paint:{"line-color":color,"line-width":2.5}});
    }
  }
  function update() {
    const key = el("area-group").value;
    el("area-hint").textContent = el("area-tool").value === "box"
      ? (corner ? "First corner "+corner.cell_id+" marked. Click the opposite corner." : "Click two opposite grid cells to add a rectangle.")
      : "Click cells to mark or unmark them. Marking a cell in the other group moves it here.";
    el("area-count").textContent = "A (cyan) · "+groups.A.size+" cells     B (pink) · "+groups.B.size+" cells";
    el("area-undo").disabled = !history.length;
    el("area-clear").disabled = !groups[key].size;
    el("area-fit").disabled = el("area-results").disabled = !(groups.A.size || groups.B.size);
    refreshMaps();
  }
  function snapshot() { return {A:[...groups.A], B:[...groups.B]}; }
  function edit(change) {
    history.push(snapshot());
    if (history.length > 20) history.shift();
    change();
    persist();
  }
  function persist() {
    cancelMatch();
    try { localStorage.setItem(storageKey, JSON.stringify(snapshot())); }
    catch { el("area-storage").textContent = "Marks are available for this session."; }
    corner = null;
    update();
  }
  function assign(id) {
    const key = el("area-group").value;
    groups[key === "A" ? "B" : "A"].delete(id);
    groups[key].add(id);
  }
  function pick(p) {
    if (el("area-tool").value === "cell") {
      const group = groups[el("area-group").value];
      edit(() => group.has(p.cell_id) ? group.delete(p.cell_id) : assign(p.cell_id));
    } else if (!corner) {
      corner = p;
      update();
    } else {
      const start = corner;
      edit(() => {
        for (const {properties:c} of byCell.values()) {
          if (c.row >= Math.min(start.row,p.row) && c.row <= Math.max(start.row,p.row) &&
              c.col >= Math.min(start.col,p.col) && c.col <= Math.max(start.col,p.col)) assign(c.cell_id);
        }
      });
    }
  }

  const metrics = [
    ["Surface temperature (°C)", "lst_c"], ["Relative temperature (°C)", "rel_lst"],
    ["Vegetation (NDVI)", "ndvi"], ["Built-up index (NDBI)", "ndbi"], ["Water index (NDWI)", "ndwi"],
    ["Hotspot cells (%)", "hot"], ["Education sites", "n_school"], ["Health sites", "n_health"], ["Bus stops", "n_bus_stop"]
  ];
  function value(key, field, year) {
    const total = field.startsWith("n_");
    let sum = 0, n = 0;
    for (const id of groups[key]) {
      const p = byCell.get(id).properties;
      const v = p[total ? field : field+"_"+year];
      if (Number.isFinite(v)) { sum += v; n++; }
    }
    if (!n) return null;
    return total ? sum : sum / n * (field === "hot" ? 100 : 1);
  }
  function row(label, field, year) {
    const a = value("A",field,year), b = value("B",field,year);
    const format = v => v === null ? "—" : Number(v.toFixed(2)).toLocaleString();
    return '<tr><th scope="row">'+label+'</th>'+[a,b,a===null||b===null?null:a-b].map(v=>'<td>'+format(v)+'</td>').join("")+'</tr>';
  }
  function table(heading, rows) {
    return '<h3>'+heading+'</h3><table><thead><tr><th>Measure</th><th>A</th><th>B</th><th>A − B</th></tr></thead><tbody>'+rows+'</tbody></table>';
  }
  function report() {
    const year = +el("report-year").value;
    el("report-body").innerHTML = '<p>Group A · '+groups.A.size+' cells &nbsp; Group B · '+groups.B.size+' cells</p>'+
      table("Conditions in "+year,metrics.map(([label,field])=>row(label,field,year)).join(""))+
      table("Relative surface temperature history (°C)",years.map(y=>row(y,"rel_lst",y)).join(""))+
      '<p class="note">Each cell with a measurement has equal weight. Hotspot differences are percentage points. Facility totals use the same OSM inventory for every year. A dash indicates no measurements.</p>';
  }
  el("report-year").replaceChildren(...years.map(y=>new Option(y,y)));
  el("report-year").onchange = report;
  el("area-results").onclick = () => {
    el("report-year").value = state.year;
    report();
    el("area-report").showModal();
  };
  el("report-export").onclick = () => {
    const fields = metrics.map(([,f])=>f);
    const rows = [["group","cell_id","year",...fields]];
    for (const [key,ids] of Object.entries(groups)) for (const id of ids) {
      const p = byCell.get(id).properties;
      for (const year of years) rows.push([key,id,year,...fields.map(f=>p[f.startsWith("n_")?f:f+"_"+year])]);
    }
    const url = URL.createObjectURL(new Blob([rows.map(r=>r.join(",")).join("\n")],{type:"text/csv"}));
    const a = Object.assign(document.createElement("a"),{href:url,download:"corridor-marked-cells.csv"});
    a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  el("area-hot").onclick = () => {
    const map = maps[0], canvas = map.getCanvas();
    const matches = [];
    for (const cell of byCell.values()) {
      if (cell.properties["hot_"+state.year] !== 1) continue;
      const ring = cell.geometry.coordinates[0];
      const point = map.project(ring[0].map((v,i)=>(v+ring[2][i])/2));
      if (point.x >= 0 && point.y >= 0 && point.x <= canvas.clientWidth && point.y <= canvas.clientHeight) {
        matches.push(cell.properties.cell_id);
      }
    }
    if (matches.length) edit(()=>matches.forEach(assign));
    else el("area-hint").textContent = "No hotspot cell centres in this view for "+state.year+".";
  };
  el("area-clear").onclick = () => edit(()=>groups[el("area-group").value].clear());
  el("area-undo").onclick = () => {
    const old = history.pop();
    for (const k of ["A","B"]) groups[k] = new Set(old[k]);
    persist();
  };
  el("area-fit").onclick = () => {
    const bounds = new maplibregl.LngLatBounds();
    for (const ids of Object.values(groups)) for (const id of ids)
      for (const point of byCell.get(id).geometry.coordinates[0]) bounds.extend(point);
    maps[0].fitBounds(bounds,{padding:45,maxZoom:15});
  };
  function cancelCorner() { cancelMatch(); corner = null; update(); }
  function cancelMatch() {
    worker?.terminate();
    worker = null;
    preview = null;
    el("match-apply").hidden = true;
    el("match-find").textContent = "Find match for A";
    el("match-status").textContent = "";
    refreshMaps();
  }
  function outcomeOptions() {
    const possible = years.filter(y=>y>+el("match-base").value);
    el("match-end").replaceChildren(...possible.map(y=>new Option(y,y)));
    el("match-end").value = possible[possible.length-1];
    cancelMatch();
  }
  el("match-base").replaceChildren(...years.slice(0,-1).map(y=>new Option(y,y)));
  el("match-base").value = 2015;
  outcomeOptions();
  el("match-base").onchange = outcomeOptions;
  el("match-end").onchange = el("match-gap").onchange = cancelMatch;
  el("match-find").onclick = () => {
    const running = !!worker;
    cancelMatch();
    if (running) return;
    if (!groups.A.size || groups.A.size>400) {
      el("match-status").textContent="Select 1–400 connected cells in A.";
      return;
    }
    const year = el("match-base").value;
    const rows = Array.from(byCell.values(), ({properties:p})=>({
      id:p.cell_id, row:p.row, col:p.col, area:p.area_km2,
      values:["rel_lst","ndvi","ndbi"].map(k=>p[k+"_"+year])
    }));
    const job = new Worker("match-worker.js");
    worker = job;
    el("match-find").textContent = "Cancel search";
    el("match-status").textContent = "Searching complete grid footprints…";
    job.onmessage = ({data}) => {
      if(worker!==job) return;
      cancelMatch();
      if(data.ids) {
        preview = data;
        el("match-apply").hidden = false;
        const lines = data.balance.map((z,i)=>["Relative temperature","NDVI","NDBI"][i]+" · "+z.toFixed(3));
        el("match-status").textContent = [data.ids.length+" cells per group. Dashed white outline previews B.",
          "Baseline mean differences (B − A), in corridor standard deviations. Limit ±0.25.",...lines].join("\n");
        refreshMaps();
      } else el("match-status").textContent = data.message;
    };
    job.onerror = () => {
      if(worker!==job) return;
      cancelMatch();
      el("match-status").textContent = "Search failed. Retry from the locally served dashboard.";
    };
    job.postMessage({rows,selected:[...groups.A],gap:+el("match-gap").value});
  };
  el("match-apply").onclick = () => {
    if(!preview) return;
    const matched = new Set(preview.ids);
    edit(()=>{groups.B=matched;});
    el("report-year").value=el("match-end").value;
    report();
    el("area-report").showModal();
  };
  el("area-tool").onchange = el("area-group").onchange = cancelCorner;
  update();
  return {addLayers,refreshMaps,cancelCorner,pick,mark:p=>edit(()=>assign(p.cell_id))};
}
