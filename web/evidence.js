"use strict";
const $ = id => document.getElementById(id);
const release = "lulc_v8/accuracy_reference_v1";
const store = "corridor-review:"+release;
const labels = ["built-up","vegetation","agriculture/barren","water","uninterpretable"];
let queue, manifest, answerKey, task, allTiles=false, generation=0;
let records=[];
try { records=JSON.parse(localStorage.getItem(store)||"[]"); } catch { $("error").textContent="Local reviews could not be read."; }
async function load(path) {
  const response=await fetch("data/"+path);
  if(!response.ok) throw Error("Could not load "+path);
  return response.json();
}
function swipe() {
  const split=$("swipe-patch").value+"%";
  $("patch").style.setProperty("--swipe",split);
  $("after").style.clipPath="inset(0 0 0 "+split+")";
  $("overlay").hidden=!$("show-overlay").checked;
}
function showPatch() {
  const p=manifest.records.find(x=>x.cell===$("example").value);
  const prefix="data/change-patches/"+p.cell+"-";
  $("before").src=prefix+"2020.png"; $("after").src=prefix+"2025.png";
  $("change-method-label").hidden=!p.dynamic_world;
  if(!p.dynamic_world) $("change-method").value="scl";
  const dw=$("change-method").value==="dw" && p.dynamic_world;
  $("overlay").src=prefix+(dw?"dw.png":"overlay.png");
  $("show-overlay").disabled=(dw?dw.loss:p.fraction)===null;
  if($("show-overlay").disabled) $("show-overlay").checked=false;
  $("patch-detail").textContent=p.valid+" / "+p.total+" common clear pixels. "+
    (p.fraction===null?"Coverage below 80% threshold.":(p.fraction*100).toFixed(1)+"% candidate vegetation loss inside the cell.");
  if(dw) $("patch-detail").textContent=dw.valid+" / 900 clear pixels with top class probability ≥0.60 on both dates. "+
    (dw.loss===null?"Coverage below 80% threshold.":(dw.loss*100).toFixed(1)+"% candidate vegetation loss (pink), "+
     (dw.built_gain*100).toFixed(1)+"% built-up gain (gold). Overlapping changes appear gold.");
  swipe();
}
function projected([lon,lat],scale) {
  const phi=lat*Math.PI/180;
  return [(lon+180)/360*scale,(1-Math.asinh(Math.tan(phi))/Math.PI)/2*scale];
}
function drawPhoto() {
  const current=++generation;
  allTiles=false;
  const points=task.corners.map(pt=>projected(pt,256*2**task.zoom));
  const x=(points[0][0]+points[2][0])/2-128, y=(points[0][1]+points[2][1])/2-128;
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","0 0 256 256");
  $("reference-image").replaceChildren(svg);
  const tiles=[];
  for(let row=Math.floor(y/256);row<=Math.floor((y+255.999)/256);row++) {
    for(let col=Math.floor(x/256);col<=Math.floor((x+255.999)/256);col++) {
      const img=document.createElementNS(svg.namespaceURI,"image");
      img.setAttribute("x",col*256-x);img.setAttribute("y",row*256-y);
      img.setAttribute("width",256);img.setAttribute("height",256);
      tiles.push(new Promise(resolve=>{img.onload=()=>resolve(true);img.onerror=()=>resolve(false);}));
      img.setAttribute("href","https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/"+[task.release,task.zoom,row,col].join("/"));
      svg.append(img);
    }
  }
  const outline=document.createElementNS(svg.namespaceURI,"polygon");
  outline.setAttribute("points",points.map(([a,b])=>[a-x,b-y].join(",")).join(" "));
  outline.setAttribute("fill","none");outline.setAttribute("stroke","#ffe031");outline.setAttribute("stroke-width","2");svg.append(outline);
  $("tile-status").textContent="Loading dated reference imagery…";
  Promise.all(tiles).then(results=>{
    if(current!==generation)return;
    allTiles=results.every(Boolean);
    $("tile-status").textContent=allTiles?"Yellow outline · 30 m sample footprint":"Reference image incomplete. Record as uninterpretable or retry.";
  });
}
function mine() {
  return records.filter(r=>r.ref===task.ref && r.year===task.year && r.reviewer===$("reviewer").value.trim());
}
function draftKey() {return store+"/draft/"+task.ref+"/"+task.year+"/"+encodeURIComponent($("reviewer").value.trim());}
function syncForm() {
  const reviews=mine(), locked=reviews.length>0;
  let entry=reviews[0];
  if(!entry) {try{entry=JSON.parse(localStorage.getItem(draftKey()));}catch{}}
  $("label").value=entry?.label||"";$("confidence").value=entry?.confidence||"low";$("reason").value=entry?.reason||"";
  for(const id of ["label","confidence","reason","submit-review"]) $(id).disabled=locked;
  $("reveal").hidden=!locked;
  $("comparison").textContent=locked ? "Frozen response: "+entry.label+(reviews.length>1?" · Multiple submitted revisions retained for adjudication.":"") : "";
  $("progress").textContent=new Set(records.filter(r=>r.reviewer===$("reviewer").value.trim()).map(r=>r.ref+"/"+r.year)).size+" / 600 tasks submitted by this reviewer.";
}
function showTask() {
  task=queue.find(t=>t.ref===$("ref").value && t.year===+$("year").value);
  $("image-meta").textContent=task.capture+" · "+task.sensor+" · Imagery © "+task.provider+" / Esri Wayback · release "+task.release;
  drawPhoto();syncForm();
}
async function mergeRecords(incoming, blind=false) {
  await navigator.locks.request(store, () => {
    const latest=JSON.parse(localStorage.getItem(store)||"[]");
    const revisions=new Map(latest.map(r=>[r.revision,r]));
    for(const r of incoming) {
      const old=revisions.get(r.revision);
      if(old && Object.keys(old).some(k=>old[k]!==r[k])) throw Error("Conflicting revision ID.");
      if(blind && latest.some(v=>v.ref===r.ref && v.year===r.year && v.reviewer===r.reviewer))
        throw Error("This review was already frozen in another tab.");
      if(!old) revisions.set(r.revision,r);
    }
    const merged=[...revisions.values()];
    localStorage.setItem(store,JSON.stringify(merged));
    records=merged;
  });
}
window.addEventListener("storage", e=>{
  if(e.key===store && task){records=JSON.parse(e.newValue||"[]");syncForm();}
});
function validRecord(r) {
  return r && r.release===release && typeof r.revision==="string" && r.revision.length<=100 && r.revision.length>0 &&
    typeof r.reviewer==="string" && r.reviewer.trim()===r.reviewer && r.reviewer.length>0 && r.reviewer.length<=60 &&
    queue.some(t=>t.ref===r.ref && t.year===r.year && t.capture===r.capture && t.cell===r.cell) &&
    labels.includes(r.label) && ["low","medium","high"].includes(r.confidence) &&
    typeof r.reason==="string" && r.reason.trim().length>0 && r.reason.length<=600;
}
$("review-form").onsubmit=async e=>{
  e.preventDefault();
  if(mine().length)return;
  if(!allTiles && $("label").value!=="uninterpretable"){ $("comparison").textContent="Wait for complete imagery or choose uninterpretable.";return; }
  const r={release,ref:task.ref,year:task.year,cell:task.cell,capture:task.capture,reviewer:$("reviewer").value.trim(),
    revision:crypto.randomUUID(),label:$("label").value,confidence:$("confidence").value,reason:$("reason").value.trim()};
  if(!validRecord(r)){ $("comparison").textContent="Enter a reviewer ID and an evidence note.";return; }
  try {const draft=draftKey();await mergeRecords([r],true);localStorage.removeItem(draft);syncForm();}catch(err){$("error").textContent=err.message;}
};
$("reveal").onclick=async()=>{
  const id=task.ref+"/"+task.year;
  try {
    answerKey ||= await load("review-key.json");
    if(task.ref+"/"+task.year===id && mine().length) $("comparison").textContent="Your frozen label: "+mine()[0].label+" · AI-assisted: "+answerKey[id].ai+" · LULC v8: "+answerKey[id].mapped;
  }catch(err){$("error").textContent=err.message;}
};
$("reviewer").oninput=syncForm;
for(const id of ["label","reason","confidence"]) $(id).oninput=()=>{
  if(!mine().length) try{localStorage.setItem(draftKey(),JSON.stringify({label:$("label").value,reason:$("reason").value,confidence:$("confidence").value}));}catch{$("error").textContent="Draft storage is unavailable.";}
};
function download(content,type,ext){
  const url=URL.createObjectURL(new Blob([content],{type}));
  const a=Object.assign(document.createElement("a"),{href:url,download:"corridor-reviews."+ext});a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
$("json-export").onclick=()=>download(JSON.stringify(records,null,2),"application/json","json");
$("csv-export").onclick=()=>{
  const fields=["release","ref","year","cell","capture","reviewer","revision","label","confidence","reason"];
  const quote=v=>'"'+String(v).replace(/^[=+@\-\t\r]/,"'$&").replaceAll('"','""')+'"';
  download([fields.join(","),...records.map(r=>fields.map(f=>quote(r[f])).join(","))].join("\n"),"text/csv","csv");
};
$("import").onchange=async e=>{
  try{
    const incoming=JSON.parse(await e.target.files[0].text());
    if(!Array.isArray(incoming)||!incoming.every(validRecord))throw Error("Invalid review release or record.");
    await mergeRecords(incoming);syncForm();$("import-status").textContent="Imported. "+records.length+" unique submissions.";
  }catch(err){$("import-status").textContent=err.message;}
  e.target.value="";
};
$("next").onclick=()=>{$("ref").selectedIndex=($("ref").selectedIndex+1)%$("ref").length;showTask();};
$("year").onchange=$("ref").onchange=showTask;
$("swipe-patch").oninput=$("show-overlay").onchange=swipe;
$("change-method").onchange=$("example").onchange=showPatch;
async function route(){
  const [view,id]=location.hash.slice(1).split("/");
  const review=view==="review";
  $("change").hidden=review;$("review").hidden=!review;$("error").textContent="";
  try{
    if(review){
      queue ||= await load("review-queue.json");
      $("ref").replaceChildren(...[...new Set(queue.map(t=>t.ref))].map(v=>new Option(v,v)));
      showTask();
    }else{
      manifest ||= await load("change-patches/manifest.json");
      $("example").replaceChildren(...manifest.records.map(r=>new Option(r.kind+" · "+r.cell,r.cell)));
      if(manifest.records.some(r=>r.cell===id))$("example").value=id;
      else if(id)$("error").textContent="No archived patch for "+id+". Showing an available forecast example.";
      const [a,b]=manifest.scenes;
      $("left-date").textContent=a.date;$("right-date").textContent=b.date;
      $("credits").textContent="Contains modified Copernicus Sentinel data · ";
      for(const s of manifest.scenes) $("credits").append(Object.assign(document.createElement("a"),{href:s.url,textContent:s.date})," ");
      showPatch();
    }
  }catch(err){$("error").textContent=err.message;}
}
window.onhashchange=route;route();
