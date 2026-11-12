const assert=require('node:assert/strict');
const {targets,smooth,gap,sampleHistory}=require('./flask_ui/static/race_motion.js');
const car=(id,progress,velocity=.03)=>({id,progress,velocity,pitFraction:null,lateral:0,retired:false,finished:false});

// A closing car moves around the car ahead, instead of keeping a grid lane.
const fast=car('fast',.2,.04),slow=car('slow',.23,.03);
const passing=targets([fast,slow],10,26,1400);
assert(passing.get('fast')<0);
assert.equal(fast.passTarget,'slow');
assert.equal(fast.passSide,-1);
slow.lateral=-1;
targets([fast,slow],11,26,1400);
assert.equal(fast.passSide,-1,'Passing side must not flip mid-maneuver');

// Overlapping cars are separated even when one is just across start/finish.
const a=car('a',.999),b=car('b',1.001);
const overlap=targets([a,b],10,26,1400);
assert(overlap.get('a')!==overlap.get('b'));
assert(Math.abs(gap(.999,1.001)-.002)<1e-9);

// Open-track lines evolve with position and time without leaving the surface.
const solo=car('solo',.2);
assert.notEqual(targets([solo],0,26,1400).get('solo'),targets([solo],15,26,1400).get('solo'));
for(let i=0;i<100;i++){
  solo.progress=i/13;
  assert(Math.abs(targets([solo],i,26,1400).get('solo'))<=6);
}

// The smoothing curve is continuous, monotonic and independent of frame rate.
let thirty=0,sixty=0;
for(let i=0;i<30;i++)thirty=smooth(thirty,6,1/30);
for(let i=0;i<60;i++)sixty=smooth(sixty,6,1/60);
assert(Math.abs(thirty-sixty)<1e-10);
assert(thirty>0&&thirty<6);
assert.equal(smooth(2,6,0),2);
const parked=car('parked',.2);parked.retired=true;parked.lateral=3;
assert.equal(targets([parked],100,26,1400).get('parked'),3);
// Fast playback retains an intervening apex instead of blending wall-to-wall.
const history=[[0,.99,12],[.25,1.01,-8],[.5,1.03,12]];
assert.equal(sampleHistory(history,-1),null);
assert.equal(sampleHistory([],0),null);
assert.equal(sampleHistory(history,.25).lateral,-8);
assert.equal(sampleHistory(history,.375).lateral,2);
assert(Math.abs(sampleHistory(history,.375).progress-1.02)<1e-10);
assert.equal(sampleHistory(history,10).progress,1.03);
console.log('Fluid race motion: passing intent, finish-line traffic, bounds and frame-rate independence passed.');

// A moving pit exit must join both ends without a position jump, including
// routes on later laps. Dense samples also catch accidental modulo wrap.
const pitGeometry=require('./flask_ui/static/track_maps/geometry.js');
const pitMap=require('./flask_ui/static/track_maps/charlotte.json');
const pitLine=pitGeometry.prepare(pitMap.racing_line),pitRoad=pitGeometry.prepare(pitMap.pit_lane);
const pitRoute={exit_fraction:.15,merge_fraction:.47,apron_lateral:-26,merge_lateral:-15.5};
const pitStart=pitGeometry.apronPoint(pitLine,pitRoad,pitRoute,10.15);
const pitEnd=pitGeometry.apronPoint(pitLine,pitRoad,pitRoute,10.47);
const roadEnd=pitRoad.sample(1,false),mergeEnd=pitGeometry.offsetPoint(pitLine,10.47,-15.5);
assert(Math.hypot(pitStart.x-roadEnd.x,pitStart.y-roadEnd.y)<1e-8);
assert(Math.hypot(pitEnd.x-mergeEnd.x,pitEnd.y-mergeEnd.y)<1e-8);
let pitPrevious=pitStart;
for(let i=1;i<=1000;i++){
  const p=pitGeometry.apronPoint(pitLine,pitRoad,pitRoute,10.15+.32*i/1000);
  assert(Math.hypot(p.x-pitPrevious.x,p.y-pitPrevious.y)<3);
  pitPrevious=p;
}
console.log('Pit apron: continuous pit-road join, backstretch merge and later-lap wrap passed.');
