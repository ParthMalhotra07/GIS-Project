function createForecast(repaint) {
  const el = id => document.getElementById("forecast-"+id);
  const names = {relative_lst:"2020 relative temperature", logistic:"Logistic regression", boosted_tree:"Boosted trees"};
  const colors = {hit:"#31bd97",falseAlarm:"#efa446",miss:"#dc6eb0",unknown:"#bec5cd"};
  const transparent = "rgba(0,0,0,0)";
  let data, index, pending=false, revealed=false, cell=null;
  let fill=transparent;
  const model = ()=>el("model").value;
  const ranking = ()=>data.models[model()];
  function outcome(i) {
    const top=ranking().ranks[i]<=ranking().metrics.k;
    if(data.labels[i]===null) return "unknown";
    if(data.labels[i]) return top ? "hit" : "miss";
    return top ? "falseAlarm" : "correctNegative";
  }
  function inspect(p) {
    cell=p;
    if(p) document.getElementById("change-link").href="evidence.html#change/"+encodeURIComponent(p.cell_id);
    if(!data || !cell) return;
    const i=index.get(p.cell_id);
    if(i===undefined) {el("cell").textContent=p.cell_id+" is outside the prediction cohort.";return;}
    const lines=[p.cell_id+" · rank "+ranking().ranks[i]+" of "+data.ids.length];
    if(revealed) lines.push("2025: "+({hit:"hit",miss:"miss",falseAlarm:"false alarm",unknown:"unknown",correctNegative:"correct negative"})[outcome(i)]);
    if(model()==="logistic") {
      const e=data.explanations.logistic;
      const effects=data.features.map((f,j)=>{
        const k=f.replace(/^change_/,"");
        let x=p[k+"_2020"];
        if(k!==f) x-=p[k+"_2015"];
        return [f,(x-e.mean[j])/e.scale[j]*e.coef[j]];
      }).sort((a,b)=>Math.abs(b[1])-Math.abs(a[1]));
      lines.push("Largest contributions to log odds: "+effects.slice(0,3).map(([f,v])=>f+" "+v.toFixed(2)).join(", "));
    } else if(model()==="boosted_tree") {
      const top=Object.entries(data.explanations.boosted_tree).sort((a,b)=>b[1]-a[1])[0];
      lines.push("Global validation importance: permuting "+top[0]+" reduced average precision by "+top[1].toFixed(3)+".");
    }
    el("cell").textContent=lines.join(". ");
  }
  function render() {
    if(!data) return;
    const selected=ranking(), metrics=selected.metrics;
    const buckets={};
    data.ids.forEach((id,i)=>{
      const key=revealed ? outcome(i) : selected.ranks[i]<=metrics.k ? "shortlist" : "";
      if(!key || key==="correctNegative" || (revealed && el("filter").value!=="all" && el("filter").value!==key)) return;
      (buckets[key] ||= []).push(id);
    });
    fill=Object.keys(buckets).length ? ["match",["get","cell_id"],...Object.entries(buckets).flatMap(([k,ids])=>[ids,colors[k]||"#f2c200"]),transparent] : transparent;
    el("filter-label").hidden=!revealed;
    el("reveal").textContent=revealed?"Hide outcomes":"Reveal 2025";
    const fixed=v=>v==null?"unavailable":v.toFixed(3);
    el("status").textContent=revealed ?
      'Green: hits · Amber: false alarms · Pink: misses. '+metrics.hits+' hits among '+metrics.k+' shortlisted ('+metrics.unknown_top+' unknown). '+metrics.positives+' observed positives. Precision '+fixed(metrics.precision)+', recall '+fixed(metrics.recall)+', average precision '+fixed(metrics.ap)+', ROC AUC '+fixed(metrics.auc)+'.' :
      data.ids.length+' eligible cells. Development selection: '+names[data.selected]+'.';
    if(cell) inspect(cell);
    repaint();
  }
  async function load() {
    if(pending||data) return;
    pending=true;
    el("status").textContent="Loading the historical backtest…";
    el("retry").hidden=true;
    el("reveal").disabled=true;
    try {
      const response=await fetch("data/hotspot_forecast.json");
      if(!response.ok) throw Error("Forecast unavailable");
      data=await response.json();
      index=new Map(data.ids.map((id,i)=>[id,i]));
      el("model").replaceChildren(...Object.keys(data.models).map(k=>new Option(names[k],k)));
      el("model").value=data.selected;
      el("reveal").disabled=false;
      render();
    } catch {
      data=null;
      el("status").textContent="Could not load the forecast.";
      el("retry").hidden=false;
    } finally { pending=false; }
  }
  el("retry").onclick=load;
  el("model").onchange=el("filter").onchange=render;
  el("reveal").onclick=()=>{revealed=!revealed;render();};
  return {load,inspect,paint:()=>fill};
}
