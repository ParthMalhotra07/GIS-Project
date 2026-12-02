const test=require("node:test"),assert=require("node:assert/strict");
const {allocate,planStats}=require("../../web/planning.js");
const {areaMeasure}=require("../../web/area-evidence.js");
const rows=[[0,4,2],[1,3,6],[15,2,1],[32,1,0]].map(([col,t,n],i)=>({
  cell_id:"c"+i,row:0,col,priority_rank:i+1,rel_lst_2025:t,area_km2:.09,n_school:n,n_health:0,n_bus_stop:0
}));
test("heat, facilities and geographic coverage solve their stated equal-budget objectives",()=>{
  const ids=(obj,n)=>allocate(rows,n,obj).map(p=>p.cell_id);
  assert.deepEqual(ids("heat",2),["c0","c1"]);
  assert.deepEqual(ids("facilities",1),["c1"]);
  assert.deepEqual(ids("zones",2),["c0","c2"]);
  assert.deepEqual(ids("heat",5),[]);
  assert.deepEqual(planStats(rows.slice(0,2)),[.63,8,1,.18]);
});
test("area evidence uses valid-cell means, tested-cell hotspot shares and inventory totals",()=>{
  const area=[{rel_lst_2020:1,hot_2020:1,gi_z_2020:2,n_health:3},{rel_lst_2020:3,hot_2020:0,gi_z_2020:null,n_health:2}];
  assert.deepEqual(areaMeasure(area,"rel_lst",2020),{value:2,n:2});
  assert.deepEqual(areaMeasure(area,"hot",2020),{value:100,n:1});
  assert.deepEqual(areaMeasure(area,"n_health",2020),{value:5,n:2});
  assert.deepEqual(areaMeasure([],"n_health",2020),{value:null,n:0});
});
