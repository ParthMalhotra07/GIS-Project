// SYNTHETIC scalar image interpreter tests the actual Code Editor functions.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
class Image {
  constructor(v,m) {this.v=v;this.m=m||Object.fromEntries(Object.keys(v).map(k=>[k,true]));}
  select(names) {if(typeof names==='string') names=[names];return new Image(Object.fromEntries(names.map(k=>[k,this.v[k]])),Object.fromEntries(names.map(k=>[k,this.m[k]])));}
  op(x,fn) {let vals=x instanceof Image?Object.values(x.v):[x];let ms=x instanceof Image?Object.values(x.m):[true];return new Image(Object.fromEntries(Object.entries(this.v).map(([k,v],i)=>[k,fn(v,vals[i%vals.length])])),Object.fromEntries(Object.keys(this.v).map((k,i)=>[k,this.m[k]&&ms[i%ms.length]])));}
  bitwiseAnd(x) {return this.op(x,(a,b)=>a&b);}
  eq(x) {return this.op(x,(a,b)=>a===b);}
  gt(x) {return this.op(x,(a,b)=>a>b);}
  and(x) {return this.op(x,(a,b)=>a&&b);}
  multiply(x) {return this.op(x,(a,b)=>a*b);}
  add(x) {return this.op(x,(a,b)=>a+b);}
  mask() {return new Image(this.m);}
  reduce() {return new Image({v:Math.min(...Object.values(this.v))});}
  updateMask(x) {let v=Object.values(x.v);return new Image(this.v,Object.fromEntries(Object.keys(this.v).map((k,i)=>[k,this.m[k]&&!!v[i%v.length]])));}
  addBands(x) {return new Image({...this.v,...x.v},{...this.m,...x.m});}
  copyProperties() {return this;}
  rename(names) {if(typeof names==='string')names=[names];return new Image(Object.fromEntries(names.map((k,i)=>[k,Object.values(this.v)[i]])),Object.fromEntries(names.map((k,i)=>[k,Object.values(this.m)[i]])));}
}
const ctx={ee:{Image:x=>x,Reducer:{min:()=>0}},module:{exports:{}}};vm.createContext(ctx);
vm.runInContext(fs.readFileSync('gee/prep/build_stack.js','utf8'),ctx);
const api=ctx.module.exports;
function observation(qa=0,temp=45000,sat=0) {return new Image(Object.fromEntries([...api.SR.map(b=>[b,10000]),['ST_B10',temp],['QA_PIXEL',qa],['QA_RADSAT',sat]]));}
for(let bit=0;bit<6;bit++) assert(Object.values(api.maskObservation(observation(1<<bit)).m).every(v=>!v));
assert(Object.values(api.maskObservation(observation(128)).m).every(Boolean));
assert(Object.values(api.maskObservation(observation(0,45000,2)).m).every(v=>!v));
const gap=api.scaleObservation(api.maskObservation(observation(0,0)));
assert(gap.m.blue);assert(!gap.m.lst_k);
const scaled=api.scaleObservation(api.maskObservation(observation()));
assert.deepEqual(Object.keys(scaled.v),['blue','green','red','nir','swir1','swir2','lst_k']);
assert(Math.abs(scaled.v.blue-0.075)<1e-10);assert(Math.abs(scaled.v.lst_k-302.8109)<1e-8);
console.log('Synthetic JavaScript mask/scaling checks passed');
// Synthetic collection-chain probe for newly supported year selection.
ctx.CONTRACT={grid:{season:{start_inclusive:'2020-01-01',end_exclusive:'2020-04-01'}}};
ctx.ee.Filter={eq:(field,value)=>({field,value})};
for(const year of [2015,2020]) {
  ctx.YEAR=year;
  const calls={};
  const chain={filterBounds(){return this;},filterDate(start,end){calls.start=start;calls.end=end;return this;},
    filter(value){calls.filter=value;return this;},sort(){return this;}};
  ctx.ee.ImageCollection=id=>{calls.id=id;return chain;};
  api.selectCollection(null);
  assert.equal(calls.id,'LANDSAT/LC08/C02/T1_L2');
  assert.equal(calls.start,year+'-01-01');assert.equal(calls.end,year+'-04-01');
  assert.equal(calls.filter.field,'PROCESSING_LEVEL');assert.equal(calls.filter.value,'L2SP');
}
ctx.YEAR=2025;assert.throws(()=>api.selectCollection(null),/authorized/);
ctx.YEAR=2015;ctx.REGION_MODE='final';assert.throws(()=>api.selectCollection(null),/authorized/);
console.log('Synthetic JavaScript 2015/2020 season and pilot-only checks passed');
