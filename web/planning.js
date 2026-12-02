"use strict";
const planningFields = ["heat burden (positive °C·km²)", "mapped facilities", "3 km grid zones", "eligible area (km²)"];
function facilityCount(p) { return p.n_school + p.n_health + p.n_bus_stop; }
function heatBurden(p) { return Math.max(0,p.rel_lst_2025 ?? 0)*p.area_km2; }
function zoneId(p) { return Math.floor(p.row/10)+"/"+Math.floor(p.col/10); }
function planStats(rows) {
  return [rows.reduce((s,p)=>s+heatBurden(p),0), rows.reduce((s,p)=>s+facilityCount(p),0),
    new Set(rows.map(zoneId)).size,rows.reduce((s,p)=>s+p.area_km2,0)];
}
function allocate(rows, budget, objective) {
  const eligible=rows.filter(p=>p.priority_rank>0 && Number.isFinite(p.rel_lst_2025));
  if(!Number.isInteger(budget)||budget<1||budget>eligible.length) return [];
  eligible.sort((a,b)=>(objective==="facilities"?facilityCount(b)-facilityCount(a):0) ||
    heatBurden(b)-heatBurden(a) || a.cell_id.localeCompare(b.cell_id));
  if(objective!=="zones") return eligible.slice(0,budget);
  const zones=new Set(), chosen=[], remaining=[];
  for(const p of eligible) {
    if(zones.has(zoneId(p))) remaining.push(p);
    else {zones.add(zoneId(p)); chosen.push(p);}
  }
  return chosen.concat(remaining).slice(0,budget);
}
function createPlanner(byCell, groupA, redraw) {
  const el=id=>document.getElementById("plan-"+id);
  const rows=Array.from(byCell.values(),f=>f.properties);
  const manual=new Set();
  let scenario=[], report=null, paint="rgba(0,0,0,0)";
  const eligible=p=>p.priority_rank>0 && Number.isFinite(p.rel_lst_2025);
  function render() {
    const budget=el("budget").valueAsNumber, objective=el("objective").value;
    scenario=allocate(rows,budget,objective);
    const user=[...manual].map(id=>byCell.get(id).properties);
    const system=new Set(scenario.map(p=>p.cell_id));
    const overlap=user.filter(p=>system.has(p.cell_id)).length;
    const union=system.size+manual.size-overlap;
    const fair=manual.size===budget && scenario.length===budget;
    const a=planStats(user), b=planStats(scenario);
    report={objective,budget,manual:user.map(p=>p.cell_id),optimized:[...system],a,b,overlap,union,fair};
    const ids=[...new Set([...manual,...system])];
    const colors={both:[],manual:[],optimized:[]};
    for(const id of ids) colors[manual.has(id)?system.has(id)?"both":"manual":"optimized"].push(id);
    const pairs=[];
    for(const [k,color] of [["both","#ffe060"],["manual","#ea89cb"],["optimized","#62dbc0"]]) {
      if(colors[k].length)pairs.push(colors[k],color);
    }
    const eligibleFill=["case",[">",["get","priority_rank"],0],"rgba(110,205,169,0.28)","rgba(0,0,0,0)"];
    paint=pairs.length?["match",["get","cell_id"],...pairs,eligibleFill]:eligibleFill;
    el("status").textContent=(!scenario.length?"Enter a feasible whole-cell budget. ":
      !fair?"Mark exactly "+budget+" eligible cells for an equal-budget comparison. ":"Equal-budget comparison. ")+
      "Manual "+manual.size+" · optimized "+system.size+".";
    el("results").innerHTML='<thead><tr><th>Measure</th><th>Manual</th><th>Optimized</th></tr></thead><tbody>'+
      planningFields.map((label,i)=>'<tr><th>'+label+'</th><td>'+a[i].toFixed(i===0||i===3?2:0)+'</td><td>'+b[i].toFixed(i===0||i===3?2:0)+'</td></tr>').join("")+'</tbody>';
    el("overlap").textContent=fair?"Overlap: "+overlap+" cells · intersection / union "+(100*overlap/union).toFixed(1)+"%.":"";
    el("export").disabled=!scenario.length;
    redraw();
  }
  function pick(p) {
    el("notice").textContent="";
    if(manual.has(p.cell_id))manual.delete(p.cell_id);
    else if(eligible(p))manual.add(p.cell_id);
    else el("notice").textContent=p.cell_id+" is outside the eligible greening pool.";
    render();
  }
  el("from-a").onclick=()=>{
    const ids=groupA();
    const invalid=ids.filter(id=>!eligible(byCell.get(id).properties));
    if(invalid.length || !ids.length){el("notice").textContent=invalid.length?invalid.length+" ineligible A cells. Adjust A or mark cells here.":"Group A is empty.";return;}
    manual.clear();ids.forEach(id=>manual.add(id));el("budget").value=ids.length;el("notice").textContent="";render();
  };
  el("clear").onclick=()=>{manual.clear();el("notice").textContent="";render();};
  el("objective").onchange=el("budget").onchange=render;
  el("export").onclick=()=>{
    const lines=["scenario,objective,budget,rank,cell_id,facilities,area_km2,positive_heat_c_km2"];
    for(const k of ["manual","optimized"])report[k].forEach((id,i)=>{
      const p=byCell.get(id).properties;
      lines.push([k,report.objective,report.budget,k==="optimized"?i+1:"",id,facilityCount(p),p.area_km2,heatBurden(p)].join(","));
    });
    const url=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/csv"}));
    Object.assign(document.createElement("a"),{href:url,download:"greening-scenarios.csv"}).click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  return {render,pick,paint:()=>paint,snapshot:()=>report};
}
function createScaleView(state, redraw, ids) {
  const get=id=>document.getElementById("scale-"+id);
  let release,cellIndex,pending=false,fill="rgba(0,0,0,0)",previous="",inspected=null;
  function render() {
    if(!release)return;
    const size=get("size").value, layer=get("layer").value, year=state.year;
    const key=[size,layer,year].join("/");
    if(previous===key)return;
    previous=key;
    inspect(inspected);
    const s=release.scales[size], y=s.years[year], top=new Set(s.shortlist);
    const colors={marked:[],missing:[]};
    s.crosswalk.forEach((parent,i)=>{
      if(layer==="hot"?y.flags[parent]===1:top.has(parent))colors.marked.push(release.cell_ids[i]);
      else if(layer==="hot"&&y.flags[parent]===-1) colors.missing.push(release.cell_ids[i]);
    });
    const pairs=[];
    if(colors.marked.length)pairs.push(colors.marked,layer==="hot"?"#dd693c":"#5eb478");
    if(colors.missing.length)pairs.push(colors.missing,"#a1abb1");
    fill=pairs.length?["match",["get","cell_id"],...pairs,"rgba(0,0,0,0)"]:"rgba(0,0,0,0)";
    const pct=v=>v===null?"unavailable":(100*v).toFixed(1)+"%";
    get("result").textContent=layer==="hot"?
      year+" · Hot area "+y.hot_area.toFixed(2)+" km². Area overlap with 300 m hotspots "+pct(y.overlap)+
      " on common tested support. Excluded from comparison "+y.excluded_area.toFixed(2)+" km². Gray marks untested parents.":
      "Selected "+s.shortlist.length+" units covering "+s.selected_area.toFixed(2)+" km² (300 m target "+
      release.reference_area_km2.toFixed(2)+" km²). Shortlist overlap "+pct(s.shortlist_overlap)+
      ". Spearman rank correlation on mutually eligible child cells "+s.rank_correlation.toFixed(2)+".";
  }
  async function load(){
    if(release||pending)return;
    pending=true;get("result").textContent="Loading recomputed scale results…";get("retry").hidden=true;
    try{
      const r=await fetch("data/scale_sensitivity.json");if(!r.ok)throw Error();
      const data=await r.json();
      if(data.cell_ids.length!==ids.size||!data.cell_ids.every(id=>ids.has(id)))throw Error();
      release=data;cellIndex=new Map(data.cell_ids.map((id,i)=>[id,i]));render();redraw();
    }catch{get("result").textContent="Scale data unavailable or incompatible with this grid.";get("retry").hidden=false;}
    finally{pending=false;}
  }
  function inspect(cellId){
    inspected=cellId;
    if(!cellId||!release)return;
    const size=get("size").value, s=release.scales[size], parent=s.crosswalk[cellIndex.get(cellId)];
    const flag=s.years[state.year].flags[parent], rank=s.priority_rank[parent];
    get("unit").textContent=cellId+" belongs to "+size+" m unit "+s.parent_ids[parent]+
      ". "+state.year+": "+(flag===1?"hotspot":flag===0?"tested outside a hotspot":"untested")+
      ". Greening rank: "+(rank>0?rank:"ineligible")+".";
  }
  get("size").onchange=get("layer").onchange=()=>{render();redraw();};
  get("retry").onclick=load;
  return {load,inspect,paint:()=>{render();return fill;}};
}
if(typeof module!=="undefined")module.exports={allocate,planStats};
