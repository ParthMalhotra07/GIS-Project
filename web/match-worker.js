/* Input contains only baseline covariates. Distance is between grid square edges. */
function matchNeighborhood(rows, selected, gap) {
  if (!selected.length || selected.length > 400) return {message:"Choose 1–400 edge-connected cells in A."};
  const at = new Map(rows.map(p => [p.row+","+p.col,p]));
  const ids = new Set(selected);
  const source = rows.filter(p => ids.has(p.id));
  const usable = p => p && p.area === 0.09 && p.values.every(Number.isFinite);
  if (source.length !== ids.size || !source.every(usable)) return {message:"Select full grid cells with all three baseline measurements."};
  const first = source[0], queue = [first], visited = new Set([first.id]);
  for (const p of queue) for (const [dr,dc] of [[0,1],[0,-1],[1,0],[-1,0]]) {
    const n = at.get((p.row+dr)+","+(p.col+dc));
    if (n && ids.has(n.id) && !visited.has(n.id)) { visited.add(n.id); queue.push(n); }
  }
  if (visited.size !== ids.size) return {message:"Choose one edge-connected component of Area A."};
  const pool = rows.filter(usable);
  const means = group => [0,1,2].map(i=>group.reduce((s,p)=>s+p.values[i],0)/group.length);
  const mu = means(pool), target = means(source);
  const sd = mu.map((m,i)=>Math.sqrt(pool.reduce((s,p)=>s+(p.values[i]-m)**2,0)/pool.length));
  if (sd.every(v=>v<1e-10)) return {message:"No informative baseline measurements."};
  const forbidden = new Set(selected), reach = Math.ceil(gap/300)+1;
  for (const p of source) for(let r=-reach;r<=reach;r++) for(let c=-reach;c<=reach;c++) {
    if (300*Math.hypot(Math.max(0,Math.abs(r)-1),Math.max(0,Math.abs(c)-1)) < gap) {
      const near = at.get((p.row+r)+","+(p.col+c));
      if(near) forbidden.add(near.id);
    }
  }
  let best;
  for(const anchor of pool) {
    if(forbidden.has(anchor.id)) continue;
    const group=[];
    for(const p of source) {
      const translated=at.get((anchor.row+p.row-first.row)+","+(anchor.col+p.col-first.col));
      if(!usable(translated)||forbidden.has(translated.id)) break;
      group.push(translated);
    }
    if(group.length!==source.length) continue;
    const balance=means(group).map((m,i)=>sd[i]<1e-10?0:(m-target[i])/sd[i]);
    if(balance.some(v=>Math.abs(v)>0.25)) continue;
    const score=Math.hypot(...balance);
    if(!best || score<best.score || (score===best.score && anchor.id<best.anchor)) {
      best={ids:group.map(p=>p.id),balance,score,anchor:anchor.id};
    }
  }
  return best || {message:"No complete footprint meets the distance and baseline balance limits."};
}
if(typeof self!=="undefined") self.onmessage=e=>self.postMessage(matchNeighborhood(e.data.rows,e.data.selected,e.data.gap));
if(typeof module!=="undefined") module.exports=matchNeighborhood;
