"use strict";
function observation(p, field, year) {
  if(field==="hot"&&!Number.isFinite(p["gi_z_"+year]))return null;
  const v=p[field.startsWith("n_")?field:field+"_"+year];
  return Number.isFinite(v)?v:null;
}
function areaMeasure(properties,field,year) {
  let sum=0,n=0;
  for(const p of properties) {
    const v=observation(p,field,year);
    if(v!==null){sum+=v;n++;}
  }
  return {n,value:n?(field.startsWith("n_")?sum:sum/n*(field==="hot"?100:1)):null};
}
function setupEvidence(snapshot,byCell,years,state,release,plan) {
  const get=id=>document.getElementById("ask-"+id);
  const fields={heat:["rel_lst","mean relative surface temperature","°C"],hot:["hot","hotspot share","%"],
    school:["n_school","mapped education sites","sites"],health:["n_health","mapped health sites","sites"],bus:["n_bus_stop","mapped bus stops","sites"]};
  let csv=[];
  function answer() {
    const question=get("question").value, year=+get("year").value;
    const groups=snapshot(), names=["A","B"];
    get("export").disabled=true;csv=[];
    get("sources").textContent="";
    if(question==="allocation"){
      const s=plan();
      if(!s?.fair){get("result").textContent="Create an equal-budget comparison in Allocation to answer this question.";return;}
      get("result").textContent="At "+s.budget+" cells under the "+s.objective+" objective, manual and optimized selections share "+
        s.overlap+" cells. The manual selection covers "+s.a[1]+" mapped facilities and the optimized selection covers "+s.b[1]+
        ". Positive heat burdens are "+s.a[0].toFixed(2)+" and "+s.b[0].toFixed(2)+" °C·km² respectively.";
      csv=[["release","scenario","objective","budget","cell_id","facilities","positive_heat_c_km2"]];
      for(const k of ["manual","optimized"])for(const id of s[k]){
        const p=byCell.get(id).properties;
        csv.push([release,k,s.objective,s.budget,id,facilityCount(p),heatBurden(p)]);
      }
    }else{
      if(!groups.A.length||!groups.B.length){get("result").textContent="Mark cells in both A and B under Compare areas.";return;}
      const history=question==="history", [field,label,unit]=fields[history?"heat":question];
      const selectedYears=history?years:[year];
      const props=names.map(k=>groups[k].map(id=>byCell.get(id).properties));
      const lines=[];
      csv=[["release","group","year","cell_id","measure","value"]];
      for(const y of selectedYears){
        const [a,b]=props.map(ps=>areaMeasure(ps,field,y));
        const fmt=v=>v===null?"unavailable":v.toFixed(field.startsWith("n_")?0:2);
        const relation=a.value===null||b.value===null?"Comparison unavailable":Math.abs(a.value-b.value)<1e-10?"Tie":a.value>b.value?"A is higher":"B is higher";
        lines.push(y+" · "+relation+". A "+fmt(a.value)+" "+unit+" ("+a.n+"/"+groups.A.length+" cells), B "+fmt(b.value)+" "+unit+" ("+b.n+"/"+groups.B.length+" cells).");
        for(const [i,k] of names.entries())for(const p of props[i])csv.push([release,k,y,p.cell_id,field,observation(p,field,y)??""]);
      }
      get("result").textContent=label+"\n"+lines.join("\n");
    }
    get("sources").textContent="Evidence snapshot · "+release+". Download the contributing rows to reproduce this answer.";
    get("export").disabled=false;
  }
  get("year").replaceChildren(...years.map(y=>new Option(y,y)));
  get("year").value=state.year;
  get("run").onclick=answer;
  get("year").onchange=get("question").onchange=()=>{
    csv=[];get("export").disabled=true;get("result").textContent="";get("sources").textContent="";
    get("year").disabled=["allocation","history"].includes(get("question").value);
  };
  get("export").onclick=()=>{
    const url=URL.createObjectURL(new Blob([csv.map(r=>r.join(",")).join("\n")],{type:"text/csv"}));
    Object.assign(document.createElement("a"),{href:url,download:"corridor-evidence.csv"}).click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
}
if(typeof module!=="undefined")module.exports={areaMeasure,observation};
