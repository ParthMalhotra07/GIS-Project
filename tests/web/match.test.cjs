const test = require("node:test");
const assert = require("node:assert/strict");
const match = require("../../web/match-worker.js");
const cells = require("../../web/data/cells.json").columns;
const rows = cells.cell_id.map((id,i)=>({id,row:cells.row[i],col:cells.col[i],area:cells.area_km2[i],
  values:["rel_lst","ndvi","ndbi"].map(k=>cells[k+"_2015"][i])}));

test("real neighborhood has a complete translated footprint, buffer and baseline balance",()=>{
  const a=rows.filter(p=>p.row===40 && (p.col===40 || p.col===41));
  assert.equal(a.length,2);
  const result=match(rows,a.map(p=>p.id),900);
  assert.equal(result.ids?.length,2,result.message);
  const b=result.ids.map(id=>rows.find(p=>p.id===id));
  assert.equal(b[1].row,b[0].row);
  assert.equal(b[1].col-b[0].col,1);
  for(const u of a) for(const v of b) assert.ok(300*Math.hypot(Math.max(0,Math.abs(u.row-v.row)-1),Math.max(0,Math.abs(u.col-v.col)-1))>=900);
  assert.ok(result.balance.every(v=>Math.abs(v)<=0.25));
  assert.deepEqual(match(rows.map(p=>({...p,outcome:999})),a.map(p=>p.id),900),result);
});
test("disconnected, incomplete and constant inputs are rejected",()=>{
  const grid=[0,1,2,3].map(col=>({id:"c"+col,row:0,col,area:0.09,values:[2,3,4]}));
  assert.match(match(grid,["c0","c3"],300).message,/connected/);
  assert.match(match(grid,["c0"],300).message,/informative/);
  grid[0].area=0.08;
  assert.match(match(grid,["c0"],300).message,/full grid/);
  grid[0].area=.09; grid[0].values[0]=null;
  assert.match(match(grid,["c0"],300).message,/baseline/);
});
