/* Pure point-list geometry shared by the map renderer and offline checks. */
(function (root) {
  'use strict';
  function validate(map) {
    if (!map || !Array.isArray(map.racing_line) || map.racing_line.length < 4 ||
        !Array.isArray(map.pit_lane) || map.pit_lane.length < 2) throw Error('Map needs a racing line and pit lane.');
    for (const points of [map.racing_line, map.pit_lane]) {
      for (const point of points) {
        if (!Array.isArray(point) || point.length !== 2 || !point.every(Number.isFinite)) throw Error('Map coordinates must be finite [x, y] pairs.');
      }
      for (let i = 1; i < points.length; i++) {
        if (Math.hypot(points[i][0] - points[i-1][0], points[i][1] - points[i-1][1]) < .001) throw Error('Remove duplicate adjacent map points.');
      }
    }
    const first = map.racing_line[0], last = map.racing_line.at(-1);
    if (Math.hypot(first[0] - last[0], first[1] - last[1]) > .1) throw Error('Close the racing line by repeating its first point at the end.');
    return map;
  }
  function pathData(points, closed = false) {
    return points.map((p, i) => `${i ? 'L' : 'M'}${p[0]} ${p[1]}`).join(' ') + (closed ? ' Z' : '');
  }
  function prepare(points) {
    const ends = [0];
    for (let i = 1; i < points.length; i++) {
      ends.push(ends.at(-1) + Math.hypot(points[i][0]-points[i-1][0], points[i][1]-points[i-1][1]));
    }
    const total = ends.at(-1);
    if (total <= 0) throw Error('Map path has no length.');
    function sample(fraction, wrap = true) {
      const value = wrap ? ((fraction % 1) + 1) % 1 : Math.max(0, Math.min(1, fraction));
      const target = value * total;
      let low = 1, high = ends.length - 1;
      while (low < high) { const mid = (low + high) >> 1; if (ends[mid] < target) low = mid + 1; else high = mid; }
      const i = low, segment = ends[i] - ends[i-1];
      const t = segment ? (target - ends[i-1]) / segment : 0;
      const dx = points[i][0]-points[i-1][0], dy = points[i][1]-points[i-1][1];
      return {x:points[i-1][0]+dx*t, y:points[i-1][1]+dy*t, nx:-dy/segment, ny:dx/segment};
    }
    return {total, sample};
  }
  function offsetPoint(line,progress,lateral) {
    const p=line.sample(progress),a=line.sample(progress-.004),b=line.sample(progress+.004);
    const dx=b.x-a.x,dy=b.y-a.y,size=Math.hypot(dx,dy)||1;
    return {x:p.x-dy/size*lateral,y:p.y+dx/size*lateral,angle:Math.atan2(dy,dx)*180/Math.PI};
  }
  function apronPoint(line,pit,route,progress) {
    const clamp=x=>Math.max(0,Math.min(1,x));
    const smooth=x=>{x=clamp(x);return x*x*(3-2*x);};
    const span=(route.merge_fraction-route.exit_fraction+1)%1;
    let distance=(progress-route.exit_fraction+1)%1;
    if (distance>1-1e-9)distance=0;
    const merge=smooth((distance-(span-.06))/.06);
    const lateral=route.apron_lateral+(route.merge_lateral-route.apron_lateral)*merge;
    const p=offsetPoint(line,progress,lateral),start=pit.sample(1,false);
    const blend=smooth(distance/.06);
    return {x:start.x+(p.x-start.x)*blend,y:start.y+(p.y-start.y)*blend,angle:p.angle};
  }
  const api = {validate, pathData, prepare, offsetPoint, apronPoint};
  root.RaceMapGeometry = api;
  if (typeof module !== 'undefined') module.exports = api;
})(globalThis);
