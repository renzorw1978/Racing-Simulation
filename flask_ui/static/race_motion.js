/* Lateral display motion only. Race distance, timing and results stay in Python. */
(function(root) {
  'use strict';
  const clamp = (x,a,b) => Math.max(a,Math.min(b,x));
  const hash = id => [...String(id)].reduce((n,c) => ((n*31+c.charCodeAt(0))>>>0),7);
  const gap = (from,to) => ((to-from+.5)%1+1)%1-.5;

  function targets(cars, time, width, trackLength, caution=false) {
    const limit = Math.max(1,width/2-7);
    const active = cars.filter(c => !c.retired && !c.finished && c.pitFraction === null);
    const result = new Map();
    for (const c of cars) {
      if (!active.includes(c)) { result.set(c.id,c.lateral ?? 0); continue; }
      const phase = hash(c.id)%1000/1000*Math.PI*2;
      // Slowly changing preferred line; no frame-by-frame random noise.
      let target = limit*(.28*Math.sin(c.progress*Math.PI*2+phase)
                           + .16*Math.sin(time*.075+phase));
      if (c.raceType==='superspeedway' && Number.isInteger(c.draft_lane)) {
        target=limit*(c.draft_lane===0 ? -.75 : .75)+target*.25;
      }
      const neighbors = active.filter(other => other !== c);
      const front = neighbors.map(other => ({car:other, gap:gap(c.progress,other.progress)}))
        .filter(other => other.gap>0 && other.gap<.045)
        .sort((a,b) => a.gap-b.gap)[0];
      if (!caution && front && c.velocity > front.car.velocity+.00004) {
        // Commit to one side until the pass clears; do not flip across the car
        // ahead every time a smoothed lane position crosses the centerline.
        if (c.passTarget !== front.car.id) {
          c.passTarget = front.car.id;
          c.passSide = (front.car.lateral ?? 0)>=0 ? -1 : 1;
        }
        target = c.passSide*limit*.9;
      } else if (!front || front.car.id !== c.passTarget) {
        c.passTarget = null;
      }
      // Give cars running side-by-side separate space, including lapped traffic
      // near the finish-line wrap. Stable IDs resolve an exact visual tie.
      const alongside = neighbors.filter(other => Math.abs(gap(c.progress,other.progress))*trackLength<12);
      if (alongside.length) {
        const group = [c,...alongside].sort((a,b) => hash(a.id)-hash(b.id) || String(a.id).localeCompare(String(b.id)));
        const rank = group.indexOf(c);
        target = -limit + 2*limit*rank/(group.length-1);
      }
      result.set(c.id,clamp(target,-limit,limit));
    }
    return result;
  }

  function smooth(current,target,seconds) {
    // Exponential response has the same trajectory at different frame rates.
    return current+(target-current)*(1-Math.exp(-Math.max(0,seconds)/1.2));
  }
  function sampleHistory(frames,time) {
    if (!Array.isArray(frames) || !frames.length || time<frames[0][0])return null;
    let low=0,high=frames.length-1;
    while(low<high){const mid=Math.ceil((low+high)/2);if(frames[mid][0]<=time)low=mid;else high=mid-1;}
    const a=frames[low],b=frames[Math.min(low+1,frames.length-1)];
    const u=b[0]>a[0] ? clamp((time-a[0])/(b[0]-a[0]),0,1) : 0;
    return {progress:a[1]+(b[1]-a[1])*u,lateral:a[2]+(b[2]-a[2])*u};
  }
  const api={targets,smooth,gap,sampleHistory};
  root.RaceMotion=api;
  if(typeof module!=='undefined')module.exports=api;
})(globalThis);
