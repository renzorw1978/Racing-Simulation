/* The server owns race state. The browser interpolates snapshots for smooth motion. */
(() => {
  'use strict';
  const config = JSON.parse(document.getElementById('race-config').textContent);
  const $ = id => document.getElementById(id);
  const NS = 'http://www.w3.org/2000/svg';
  let state = null, running = false, seeking = false, pending = 0, chain = Promise.resolve();
  let dots = new Map(), animation = null, selected = null, lastSerial = 0;
  let tickWall = 0, visualTime = 0;
  let lapCells = new Map();
  let appearance = {length:12,width:6,clearance:1.5,palette:[],cars:{},teams:{}};
  const paceTraces=new Map();
  const telemetryPanel=document.createElement('section');
  telemetryPanel.className='panel live-telemetry';
  telemetryPanel.innerHTML='<div class="panel-heading"><div><div class="eyebrow">LIVE MODEL TELEMETRY</div><h2 id="telemetry-name">Your driver</h2></div><span id="telemetry-section"></span></div><div class="telemetry-grid"><div><span>RUNNING PACE</span><strong id="live-pace">—</strong></div><div><span>CURRENT LINE</span><strong id="live-line">—</strong></div><div><span>DRAFT ASSIST</span><strong id="live-draft">—</strong></div><div><span>LINE ADVANTAGE</span><strong id="live-line-gain">—</strong></div><div><span>GAP IN SAME LINE</span><strong id="live-headway">—</strong></div><div><span>RUN STATUS</span><strong id="live-run">—</strong></div></div><svg viewBox="0 0 600 70" class="pace-trace" role="img" aria-label="Selected driver running pace over the last sixty simulation seconds"><path id="pace-trace-path" fill="none" stroke="#5d86aa" stroke-width="2"/></svg><p class="table-note">Click a car to inspect it. Pace is the current simulated rate, including traffic; completed lap times remain in Live Timing. Draft and line gains are seconds per lap.</p>';
  document.querySelector('.driver-panel').after(telemetryPanel);
  const traceLabels=document.createElement('div');
  traceLabels.className='pace-trace-labels';
  traceLabels.innerHTML='<span id="pace-trace-range">Awaiting pace samples</span><span>Last 60 simulation seconds</span>';
  telemetryPanel.querySelector('svg').after(traceLabels);
  const motionMetrics=document.createElement('div');
  motionMetrics.className='telemetry-grid';motionMetrics.hidden=true;
  motionMetrics.innerHTML='<div><span>PHYSICAL SPEED</span><strong id="motion-speed">—</strong></div><div><span>THROTTLE / BRAKE</span><strong id="motion-inputs">—</strong></div><div><span>CORNER LINE PLAN</span><strong id="motion-line">—</strong></div><div><span>BANKING AT STATION</span><strong id="motion-bank">—</strong></div>';
  telemetryPanel.querySelector('.telemetry-grid').after(motionMetrics);
  const choosePanel=document.createElement('section');
  choosePanel.className='panel restart-choice-panel';choosePanel.hidden=true;
  choosePanel.innerHTML='<div class="panel-heading"><div><div class="eyebrow">CHOOSE RULE</div><h2>Restart lane</h2></div></div><div class="restart-choice-controls"><label>Preference<select id="restart-choice"><option value="auto">Auto: lane versus queue position</option><option value="inside">Inside</option><option value="outside">Outside</option></select></label><p id="restart-choice-status"></p></div>';
  document.querySelector('.driver-panel').after(choosePanel);
  $('restart-choice').addEventListener('change',()=>request('choose',{lane:$('restart-choice').value}));
  const testCautionButton=document.createElement('button');
  testCautionButton.textContent='Test caution';testCautionButton.hidden=true;
  $('next-event').after(testCautionButton);
  testCautionButton.addEventListener('click',()=>{stop();request('test-caution');});
  const trackMaps = new Map();
  let activeMapKey = null, activeGeometry = null;
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const escape = value => String(value).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const clock = seconds => `${Math.floor(seconds / 60).toString().padStart(2,'0')}:${Math.floor(seconds % 60).toString().padStart(2,'0')}`;
  const error = message => { $('error').textContent = message; $('error').hidden = !message; };
  function carColor(car) {
    const key=`${state.series_id || $('series').value}:${car.number}`;
    const valid=value=>typeof value==='string' && /^#[0-9a-f]{6}$/i.test(value);
    let color=appearance.cars?.[key] || appearance.teams?.[car.team];
    if (!valid(color)) {
      const palette=(appearance.palette || []).filter(valid);
      const hash=[...key].reduce((n,ch)=>(n*31+ch.charCodeAt(0))>>>0,7);
      color=palette.length ? palette[hash%palette.length] : car.color;
    }
    return valid(color) ? color : '#8c9baa';
  }
  function options(select, list) {
    select.replaceChildren(...list.map(item => new Option(item.name, item.id)));
  }
  options($('series'), Object.entries(config.choices).map(([id, v]) => ({id, name:v.name})));
  $('series').value = 'cup';
  function setupTrackRange() {
    const charlotte=$('track').value==='charlotte';
    $('laps').max=charlotte ? '400' : '120';
    $('laps').value=charlotte ? '400' : '40';
    document.querySelector('.setup > small').textContent = `All 32 listed ovals have local layouts. Finish placement and pit roads are approximate. A full tank holds ${charlotte ? 55 : 22} green-flag laps on this track. Races pause when you leave this page.`;
  }
  function setupChoices() {
    const choices = config.choices[$('series').value];
    options($('track'), choices.tracks.map(track => ({...track,
      name:track.id==='charlotte' ? `${track.name} · Full-field racing prototype` : track.race_type ? `${track.name} · ${{superspeedway:'Superspeedway',short:'Short track',speedway:'Speedway'}[track.race_type]}` : track.name})));
    options($('driver'), choices.drivers);
    if (choices.tracks.some(t => t.id === 'charlotte')) $('track').value = 'charlotte';
    setupTrackRange();
  }
  $('series').addEventListener('change', setupChoices);
  $('track').addEventListener('change',setupTrackRange);
  setupChoices();
  const cautionLabel=document.createElement('label');
  cautionLabel.textContent='Minimum caution laps (final lap: choose lanes)';
  const cautionInput=document.createElement('input');
  Object.assign(cautionInput,{id:'caution-laps',type:'number',min:'4',max:'10',value:'4',required:true});
  cautionLabel.append(cautionInput);
  $('setup-form').insertBefore(cautionLabel,$('setup-form').querySelector('button'));

  function playback() {
    testCautionButton.hidden=!state?.charlotte_prototype;
    testCautionButton.disabled=!state || state.finished || state.checkered || state.caution || pending>0;
    $('play').textContent = running || seeking ? 'Ⅱ Pause' : '▶ Run race';
    $('play').disabled = Boolean(state?.finished);
    $('next-event').disabled = !state || state.finished || seeking;
    $('show-setup').disabled = pending > 0;
  }
  function stop() { running = false; seeking = false; playback(); }
  function request(action, extra = {}, immediate = false) {
    pending++;
    playback();
    const work = chain.then(async () => {
      try {
        const response = await fetch('/api/single-race', {
          method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':config.csrf},
          body:JSON.stringify({action, race_id:state?.race_id, revision:state?.revision, ...extra})
        });
        const data = await response.json();
        if (!response.ok) {
          if ('state' in data) { state = data.state; if (state) render(true); }
          throw new Error(data.error || 'Race request failed.');
        }
        const old = state;
        state = data.state;
        if (!old || old.race_id !== state.race_id) {
          for (const dot of dots.values()) dot.element.remove();
          dots.clear();paceTraces.clear(); selected = null; $('inspect').hidden = true;
          $('pit-fuel').max=String(state.fuel_capacity);
          $('pit-fuel').value=String(state.fuel_capacity);
        }
        error('');
        render(immediate || action === 'start' || !old || old.race_id !== state.race_id);
        if (action === 'advance' && !seeking) {
          const important = state.events.some(e => e.id > lastSerial &&
            (e.title === 'Caution' || e.title === 'Single-file formation' || e.title === 'Checkered flag' || e.title === 'Fuel warning' ||
             (e.title === 'Retirement' && e.message.includes(player().name))));
          if (important) stop();
        }
        lastSerial = state.events[0]?.id || 0;
        return true;
      } catch (err) {
        stop();
        error(`${err.message} Playback paused. If the connection failed, refresh to load the latest race.`);
        return false;
      } finally { pending--; playback(); }
    });
    chain = work;
    return work;
  }

  $('setup-form').addEventListener('submit', async event => {
    event.preventDefault();
    stop();
    const button = event.submitter;
    button.disabled = true;
    const ok = await request('start', {series:$('series').value, track:$('track').value,
      driver:$('driver').value, laps:Number($('laps').value),
      caution_laps:Number($('caution-laps').value),
      seed:$('seed').value.trim()==='' ? crypto.getRandomValues(new Uint32Array(1))[0]%1000000000 : Number($('seed').value)}, true);
    button.disabled = false;
    if (ok) { $('setup-panel').hidden = true; $('race-workspace').hidden = false; }
  });
  function showSetup() {
    stop();
    $('setup-panel').hidden = !$('setup-panel').hidden;
    if (!$('setup-panel').hidden) $('setup-panel').scrollIntoView({block:'start'});
  }
  $('show-setup').addEventListener('click', showSetup);
  $('another-race').addEventListener('click', () => {
    stop(); $('setup-panel').hidden = false; $('setup-panel').scrollIntoView({block:'start'});
  });
  $('play').addEventListener('click', () => {
    if (running || seeking) stop();
    else { running = true; tickWall = performance.now(); playback(); }
  });
  $('next-event').addEventListener('click', async () => {
    running = false; seeking = true; playback();
    const serial = state.events[0]?.id;
    // Bounded server requests allow cancellation, error recovery and progress updates.
    while (seeking && !state.finished) {
      if (!await request('advance', {seconds:180, until_event:true}, true)) break;
      if (state.events[0]?.id !== serial) break;
      await new Promise(resolve => setTimeout(resolve, 30));
    }
    stop();
  });
  setInterval(() => {
    if (running && !pending && state && !state.finished && !document.hidden) {
      const now = performance.now();
      const seconds = Math.min(180, (now-tickWall)/1000 * Number($('speed').value));
      tickWall = now;
      request('advance', {seconds});
    }
  }, 500);
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); });
  $('mode-controls').addEventListener('click', event => {
    const button = event.target.closest('[data-mode]');
    if (button) request('mode', {mode:button.dataset.mode});
  });
  $('pit-form').addEventListener('submit', event => {
    event.preventDefault();
    request('pit', {tires:$('pit-tires').value, fuel:Number($('pit-fuel').value), adjust:$('pit-adjust').value});
  });
  $('cancel-pit').addEventListener('click', () => request('cancel-pit'));
  const player = () => state.cars.find(c => c.id === state.player_id);

  function inspect(id) {
    selected = id;
    const c = state.cars.find(c => c.id === id);
    $('inspect').hidden = !c;
    if (c) $('inspect').textContent = `P${c.position} · #${c.number} ${c.name} · ${c.team} · ${c.tires.toFixed(0)}% tires · ${c.stops} stops · ${c.retired || (c.finished ? 'Finished' : c.pit_remaining ? 'In pits' : 'Racing')}`;
    renderTelemetry();
  }
  function renderTelemetry() {
    if (!state)return;
    const c=state.cars.find(car=>car.id===(selected || state.player_id)) || player();
    const data=c.telemetry || {};
    motionMetrics.hidden=!state.charlotte_prototype;
    if (state.charlotte_prototype) {
      $('motion-speed').textContent=data.speed_mph==null ? '—' : `${data.speed_mph.toFixed(1)} mph`;
      $('motion-inputs').textContent=`${data.throttle ?? 0}% / ${data.brake ?? 0}%`;
      $('motion-line').textContent=data.line_plan || 'Setting up';
      $('motion-bank').textContent=data.banking==null ? '—' : `${data.banking.toFixed(1)}°`;
    }
    $('telemetry-name').textContent=`#${c.number} ${c.name}`;
    $('telemetry-section').textContent=[data.section,data.groove_profile,state.caution && c.restart_lane ? `${c.restart_lane} · row ${c.restart_row}` : ''].filter(Boolean).join(' · ');
    const stopped=c.retired || c.finished || c.pit_remaining;
    $('live-pace').textContent=stopped ? 'Off track' : data.pace==null ? '—' : `${data.pace.toFixed(2)} s/lap`;
    $('live-line').textContent=[data.lane,data.groove].filter(Boolean).join(' · ') || '—';
    const gain=value=>value==null ? '—' : `${value>=0 ? '+' : ''}${value.toFixed(2)} s/lap`;
    $('live-draft').textContent=`${gain(data.draft_gain)}${data.support ? ` · ${data.support} cars` : ''}`;
    $('live-line-gain').textContent=gain(data.line_gain);
    $('live-draft').previousElementSibling.textContent=state.charlotte_prototype ? 'ARC DISTANCE EFFECT' : 'DRAFT ASSIST';
    $('live-line-gain').previousElementSibling.textContent=state.charlotte_prototype ? 'TARGET SPEED' : 'LINE ADVANTAGE';
    if (state.charlotte_prototype) {
      $('live-draft').textContent=`${data.arc_cost_pct>=0 ? '+' : ''}${(data.arc_cost_pct || 0).toFixed(2)}%`;
      $('live-line-gain').textContent=`${(data.target_speed_mph || 0).toFixed(1)} mph`;
    }
    telemetryPanel.querySelector('.table-note').textContent=state.charlotte_prototype ?
      `Charlotte ${state.field_size}-car prototype: continuous corner paths and carried speed. Arc effect compares forward distance with the reference line; steering also spends distance. Speed and controls are model estimates. Completed lap times remain in Live Timing.` :
      'Click a car to inspect it. Pace is the current simulated rate, including traffic; completed lap times remain in Live Timing. Draft and line gains are seconds per lap.';
    $('live-headway').textContent=data.headway==null ? 'Clear track' : `${data.headway.toFixed(2)} s`;
    $('live-run').textContent=stopped ? 'Off track' : data.traffic_limited ? 'Following traffic' : data.run_trend>.015 ? 'Run building' : data.run_trend<-.015 ? 'Run fading' : 'Holding pace';
    if (state.charlotte_prototype && !stopped && !data.traffic_limited) $('live-run').textContent=data.acceleration>.08 ? 'Accelerating' : data.acceleration<-.08 ? 'Braking / lifting' : 'Holding speed';
    const trace=paceTraces.get(c.id) || [];
    if (trace.length>1) {
      const low=Math.min(...trace.map(p=>p[1])),high=Math.max(...trace.map(p=>p[1]));
      $('pace-trace-range').textContent=`${low.toFixed(2)}–${high.toFixed(2)} s/lap`;
      const end=trace.at(-1)[0],start=Math.min(trace[0][0],end-1);
      $('pace-trace-path').setAttribute('d',trace.map((p,i)=>`${i ? 'L' : 'M'}${((p[0]-start)/(end-start)*580+10).toFixed(1)} ${(60-(p[1]-low)/Math.max(.2,high-low)*50).toFixed(1)}`).join(' '));
    } else { $('pace-trace-path').setAttribute('d','');$('pace-trace-range').textContent='Awaiting pace samples'; }
  }
  $('standings').addEventListener('click', e => {
    const row = e.target.closest('[data-driver]');
    if (row) inspect(row.dataset.driver);
  });
  const path = $('track-path'), pitPath = $('pit-path');
  let length = path.getTotalLength(), pitLength = pitPath.getTotalLength();
  const mapSvg = $('race-map');
  const borderPath = mapSvg.querySelector('path[stroke="#536372"]');
  const centerPath = mapSvg.querySelector('path[stroke="#9cadb644"]');
  const flagMark = mapSvg.querySelector('rect[fill="url(#checker)"]');
  centerPath.style.display = 'none';
  borderPath.setAttribute('stroke','#596167');
  path.setAttribute('stroke','#353e45');
  pitPath.setAttribute('stroke','#58636b');
  // Put pit road alongside and below the racing surface, not on top of it.
  mapSvg.insertBefore(pitPath,borderPath);
  const apronPath=document.createElementNS(NS,'path');
  apronPath.setAttribute('fill','none');apronPath.setAttribute('stroke','#58636b');
  apronPath.setAttribute('stroke-width','7');apronPath.setAttribute('stroke-linejoin','round');
  mapSvg.insertBefore(apronPath,borderPath);
  flagMark.setAttribute('fill','#d6d9dc');
  const original = {line:path.getAttribute('d'), pit:pitPath.getAttribute('d')};
  const mapNote = document.querySelector('.map-footer span:last-child');
  const sourceLink = document.createElement('a');
  sourceLink.href = 'https://www.openstreetmap.org/copyright';
  sourceLink.target = '_blank'; sourceLink.rel = 'noopener noreferrer';
  sourceLink.textContent = '© OpenStreetMap contributors'; sourceLink.hidden = true;
  document.querySelector('.map-footer').append(sourceLink);

  async function loadMaps() {
    try {
      // Loaded dynamically so an already-running server can use updated static
      // assets on refresh, without restarting and discarding the current race.
      await import('/static/track_maps/geometry.js?v=1');
      await import('/static/race_motion.js?v=2');
      const paints=await fetch('/static/car_appearance.json',{cache:'no-store'});
      if (paints.ok) appearance={...appearance,...await paints.json()};
      const response = await fetch('/static/track_maps/manifest.json', {cache:'no-store'});
      if (!response.ok) throw Error('Map manifest could not be loaded.');
      const manifest = await response.json();
      await Promise.all(manifest.map(async entry => {
        try {
          if (!/^[a-z0-9_-]+\.json$/.test(entry.file)) throw Error('Invalid map filename.');
          const r = await fetch(`/static/track_maps/${entry.file}`, {cache:'no-store'});
          if (!r.ok) throw Error('Map file could not be loaded.');
          const map = globalThis.RaceMapGeometry.validate(await r.json());
          if (map.id !== entry.id) throw Error('Map ID must match its manifest entry.');
          trackMaps.set(entry.id, map);
        } catch (err) { console.warn(`Track map ${entry.id}: ${err.message}`); }
      }));
    } catch (err) { console.warn(`Track maps: ${err.message} Using the schematic fallback.`); }
  }

  function selectMap() {
    // Name matching also supports race sessions from before track_id was added.
    const named = [...trackMaps.values()].find(m => m.name === state.track);
    const key = state.track_id || named?.id || state.track;
    if (key === activeMapKey) return;
    activeMapKey = key;
    const map = trackMaps.get(key);
    const G = globalThis.RaceMapGeometry;
    const line = map ? G.pathData(map.racing_line, true) : original.line;
    path.setAttribute('d',line); borderPath.setAttribute('d',line); centerPath.setAttribute('d',line);
    pitPath.setAttribute('d',map ? G.pathData(map.pit_lane) : original.pit);
    path.setAttribute('stroke-width',map ? map.track_width || 30 : 49);
    borderPath.setAttribute('stroke-width',map ? (map.track_width || 30) + 8 : 59);
    pitPath.setAttribute('stroke-width',map ? 7 : 9);
    activeGeometry = map ? {line:G.prepare(map.racing_line), pit:G.prepare(map.pit_lane), map} : null;
    apronPath.setAttribute('d','');
    if (activeGeometry && state.pit_exit_route) {
      const route=state.pit_exit_route,span=(route.merge_fraction-route.exit_fraction+1)%1;
      const points=Array.from({length:81},(_,i)=>{
        const p=G.apronPoint(activeGeometry.line,activeGeometry.pit,route,route.exit_fraction+span*i/80);
        return [p.x,p.y];
      });
      apronPath.setAttribute('d',G.pathData(points));
    }
    length = path.getTotalLength(); pitLength = pitPath.getTotalLength();
    const finish = map ? activeGeometry.line.sample(0) : {x:400,y:335,nx:0,ny:1};
    const width = map ? (map.track_width || 30) + 8 : 58;
    flagMark.setAttribute('x',-1); flagMark.setAttribute('y',-width/2);
    flagMark.setAttribute('width',2); flagMark.setAttribute('height',width);
    flagMark.setAttribute('transform',`translate(${finish.x} ${finish.y}) rotate(${Math.atan2(-finish.nx,finish.ny)*180/Math.PI})`);
    const label = map?.label || [400,190];
    mapSvg.querySelector('.infield-title').setAttribute('x', label[0]);
    mapSvg.querySelector('.infield-title').setAttribute('y', label[1]);
    $('map-message').setAttribute('x', label[0]); $('map-message').setAttribute('y',label[1]+27);
    mapSvg.querySelector('text.map-label').textContent = map ? '' : 'PIT ROAD';
    mapSvg.setAttribute('aria-label',`${state.track} track map and live car positions`);
    mapNote.textContent = map ? `${map.source?.provider==='OpenStreetMap' ? 'OSM track layout' : 'Venue-plan approximation'} · click a car to inspect` : 'Schematic oval · map not added yet';
    sourceLink.hidden = !map?.source?.url;
    if (map?.source?.url) {
      sourceLink.href=map.source.url;
      sourceLink.textContent=map.source.attribution || 'Layout source';
    }
  }

  function mapPoint(c, progress = c.progress, pitFraction = c.pit_fraction, lateral = 0) {
    if (activeGeometry) {
      if (c.green_apron && state.pit_exit_route) {
        return globalThis.RaceMapGeometry.apronPoint(activeGeometry.line,activeGeometry.pit,state.pit_exit_route,progress);
      }
      const p = activeGeometry.line.sample(progress);
      if (pitFraction !== null) {
        if (c.caution_pit || c.green_pit_route) {
          const pit=activeGeometry.pit.sample(pitFraction,false);
          if (c.green_pit_route && pitFraction<.08) {
            const start=globalThis.RaceMapGeometry.offsetPoint(activeGeometry.line,c.pit_entry_progress,c.pit_entry_lateral);
            const u=Math.max(0,Math.min(1,pitFraction/.08)),blend=u*u*(3-2*u);
            pit.x=start.x+(pit.x-start.x)*blend;pit.y=start.y+(pit.y-start.y)*blend;
          }
          return {x:pit.x,y:pit.y,angle:Math.atan2(-pit.nx,pit.ny)*180/Math.PI};
        }
        // The v1 engine holds longitudinal position at the timing line during
        // service. Animate an out-and-back visit to the nearest pit stall;
        // do not imply that real pit-entry/exit timing is already simulated.
        const anchor = activeGeometry.line.sample(Math.ceil(progress));
        const size=state.car_dimensions || appearance;
        const slots=Math.max(1,Math.floor(activeGeometry.pit.total/(size.length+size.clearance)));
        const index=(c.grid-1)%slots,row=Math.floor((c.grid-1)/slots);
        const stall=activeGeometry.pit.sample((index+.5)/slots,false);
        stall.x+=stall.nx*row*(size.width+size.clearance);
        stall.y+=stall.ny*row*(size.width+size.clearance);
        const blend = Math.min(1, pitFraction/.15, (1-pitFraction)/.15);
        return {x:anchor.x+(stall.x-anchor.x)*blend, y:anchor.y+(stall.y-anchor.y)*blend,
          angle:Math.atan2(-stall.nx,stall.ny)*180/Math.PI};
      }
      // Average the tangent over a short arc so lateral movement follows curves
      // smoothly rather than jumping at each vertex of the OSM polyline.
      return globalThis.RaceMapGeometry.offsetPoint(activeGeometry.line,progress,lateral);
    }
    if (pitFraction !== null) return pitPath.getPointAtLength(Math.max(0, Math.min(1, pitFraction)) * pitLength);
    const t = ((progress % 1) + 1) % 1;
    const p = path.getPointAtLength(t * length);
    const before=path.getPointAtLength(((t-.004+1)%1)*length);
    const after=path.getPointAtLength(((t+.004)%1)*length);
    const dx=after.x-before.x, dy=after.y-before.y, size=Math.hypot(dx,dy)||1;
    return {x:p.x-dy/size*lateral, y:p.y+dx/size*lateral,angle:Math.atan2(dy,dx)*180/Math.PI};
  }
  function createDot(car) {
    const group = document.createElementNS(NS, 'g');
    group.classList.add('car-dot');
    const ours = car.id === state.player_id;
    if (ours) group.classList.add('player');
    group.setAttribute('role','button'); group.setAttribute('tabindex','0');
    group.setAttribute('aria-label',`Inspect ${car.name}`);
    const size=state.car_dimensions || appearance;
    const body = document.createElementNS(NS,'rect');
    // Progress is the nose/timing point: the body trails behind the exact
    // coordinate that triggers the lap counter at the painted line.
    body.setAttribute('x',-size.length);body.setAttribute('y',-size.width/2);
    body.setAttribute('width',size.length);body.setAttribute('height',size.width);
    body.setAttribute('rx',.8);
    body.setAttribute('fill',carColor(car));
    body.setAttribute('stroke',ours ? '#fff' : '#15202a');
    body.setAttribute('stroke-width',ours ? 1 : .5);
    const text = document.createElementNS(NS,'text'); text.textContent = car.number;
    text.setAttribute('x',-size.length/2);
    const title = document.createElementNS(NS,'title'); title.textContent = car.name;
    group.append(body,text,title);
    group.addEventListener('click',() => inspect(car.id));
    group.addEventListener('keydown',e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); inspect(car.id); } });
    $('map-cars').append(group);
    return {element:group, progress:car.progress, pitFraction:car.pit_fraction, lateral:car.lateral ?? 0, initialized:false};
  }
  function animateMap(immediate) {
    if (animation) cancelAnimationFrame(animation);
    const ids = new Set(state.cars.map(c => c.id));
    for (const [id, dot] of dots) if (!ids.has(id)) { dot.element.remove(); dots.delete(id); }
    const starts = new Map();
    const endpoints = new Map(state.cars.map(car=>[car.id,car]));
    for (const c of state.cars) {
      if (!dots.has(c.id)) dots.set(c.id,createDot(c));
      const dot = dots.get(c.id);
      starts.set(c.id, {progress:dot.progress, pitFraction:dot.pitFraction,lateral:dot.lateral});
      dot.element.style.opacity = '1';
    }
    const fromTime = visualTime;
    const start = performance.now();
    const duration = immediate || !running || reducedMotion ? 0 :
      Math.max(0,(state.time-fromTime)/Number($('speed').value)*1000);
    function frame(now) {
      const t = duration ? Math.min(1,(now - start) / duration) : 1;
      const previousTime = visualTime;
      visualTime = fromTime + (state.time-fromTime)*t;
      $('race-clock').textContent = clock(visualTime);
      // Update all longitudinal positions first so traffic decisions are not
      // affected by which car happens to be drawn first.
      for (const c of state.cars) {
        const dot = dots.get(c.id), from = starts.get(c.id);
        const sample=globalThis.RaceMotion?.sampleHistory(c.motion_frames,visualTime);
        dot.progress = sample ? sample.progress : from.progress + (c.progress - from.progress) * t;
        dot.sampledLateral=sample?.lateral;
        dot.pitFraction = c.pit_fraction === null ? null :
          (from.pitFraction ?? 0) + (c.pit_fraction - (from.pitFraction ?? 0)) * t;
        const laneExit=c.green_pit_route ? c.pit_lane_exit_progress : c.pit_exit_progress;
        dot.greenApron=c.green_pit_route && c.pit_entry_progress!=null && dot.progress>=laneExit && dot.progress<=c.pit_exit_progress;
        dot.cautionPit=c.pit_entry_progress!=null && dot.progress>=c.pit_entry_progress && dot.progress<laneExit;
        if (dot.cautionPit) {
          const span=laneExit-c.pit_entry_progress;
          const u=Math.max(0,Math.min(1,(dot.progress-c.pit_entry_progress)/span));
          const split=(Math.floor(c.pit_entry_progress)+1-c.pit_entry_progress)/span;
          const f=c.pit_timing_fraction;
          dot.pitFraction=split>0 && split<1 && f>.01 && f<.99 ?
            (u<=split ? u/split*f : f+(u-split)/(1-split)*(1-f)) : u;
        } else if (dot.greenApron || c.caution_pit || (c.pit_entry_progress!=null && dot.progress<c.pit_exit_progress)) {
          dot.pitFraction=null;
        }
      }
      const traffic = state.cars.map(c => {
        const dot=dots.get(c.id), from=starts.get(c.id);
        return {...c,caution_pit:dot.cautionPit,green_apron:dot.greenApron,raceType:state.race_type,progress:dot.progress,pitFraction:dot.pitFraction,lateral:dot.lateral,
          passTarget:dot.passTarget,passSide:dot.passSide,
          velocity:state.time>fromTime ? (c.progress-from.progress)/(state.time-fromTime) : 0};
      });
      const targets = globalThis.RaceMotion?.targets(traffic,visualTime,
        activeGeometry?.map.track_width || 49,length,state.caution);
      const leaderProgress=Math.max(...traffic.filter(c=>!c.retired).map(c=>c.progress));
      const shownLap=Math.min(state.laps,Math.max(1,Math.floor(leaderProgress)+1));
      $('lap-count').textContent=`Lap ${shownLap} / ${state.laps}`;
      if (!state.caution && !state.finished && !state.checkered) {
        $('map-message').textContent=`${state.race_type==='superspeedway' ? 'DRAFTING PACK' : state.race_type==='short' ? 'SHORT TRACK' : 'SPEEDWAY'} · LAP ${shownLap}/${state.laps}`;
      } else if (state.caution) {
        const left=state.caution_end==null ? state.caution_laps_remaining : Math.max(0,Math.ceil(state.caution_end-leaderProgress-1e-9));
        $('map-message').textContent=`YELLOW · ${left} LAPS · ${cautionStatus()}`;
      }
      for (const c of traffic) {
        const dot=dots.get(c.id);
        const offTrack=c.retired || (c.finished && visualTime+1e-7>=(c.lap_started ?? 0));
        dot.element.style.visibility=offTrack ? 'hidden' : 'visible';
        dot.element.setAttribute('tabindex',offTrack ? '-1' : '0');
        dot.passTarget=c.passTarget;dot.passSide=c.passSide;
        const target=targets?.get(c.id) ?? 0;
        if (Number.isFinite(endpoints.get(c.id).lateral)) {
          const endpoint=endpoints.get(c.id).lateral;
          dot.lateral=Number.isFinite(dot.sampledLateral) ? dot.sampledLateral : starts.get(c.id).lateral+(endpoint-starts.get(c.id).lateral)*t;
          dot.initialized=true;
        }
        else if (!dot.initialized) { dot.lateral=target; dot.initialized=true; }
        else if (!c.retired && !c.finished && c.pitFraction===null && !reducedMotion) {
          dot.lateral=globalThis.RaceMotion?.smooth(dot.lateral,target,Math.min(.3,visualTime-previousTime)) ?? 0;
        }
        const p = mapPoint(c,dot.progress,dot.pitFraction,dot.lateral);
        dot.element.setAttribute('transform',`translate(${p.x} ${p.y}) rotate(${p.angle || 0})`);
        const lap = visibleLap(c);
        const cell = lapCells.get(c.id);
        if (cell && cell.textContent !== lap) cell.textContent = lap;
        if (c.id === state.player_id) {
          const text = lap === '—' ? 'Awaiting first lap' : `Last lap ${lap}s`;
          if ($('last-lap').textContent !== text) $('last-lap').textContent = text;
        }
      }
      const ours = dots.get(state.player_id); if (ours) $('map-cars').append(ours.element);
      if (t < 1) animation = requestAnimationFrame(frame);
    }
    animation = requestAnimationFrame(frame);
  }
  function visibleLap(car) {
    const lap = car.lap_started != null && visualTime + 1e-7 < car.lap_started ? car.previous_lap : car.last_lap;
    return lap == null ? '—' : lap.toFixed(2);
  }
  function cautionStatus() {
    return ({collecting:'PITS CLOSED · COLLECTING SINGLE FILE',pit_open:'PITS OPEN · SINGLE FILE',pit_exit:'PITS CLOSED · SINGLE FILE',
      single_file:'SINGLE FILE · CHOOSE NEXT LAP',choose:'CHOOSE LANES',form_up:'FORMING RESTART'})[state.caution_phase] || 'CAUTION';
  }
  function render(immediate = false) {
    const c = player();
    for (const car of state.cars) {
      const trace=paceTraces.get(car.id) || [];
      const pace=car.telemetry?.pace;
      if (pace!=null && !car.pit_remaining && !car.retired && !car.finished && (!trace.length || trace.at(-1)[0]!==state.time)) trace.push([state.time,pace]);
      while(trace.length && trace[0][0]<state.time-60)trace.shift();
      paceTraces.set(car.id,trace);
    }
    renderTelemetry();
    selectMap();
    $('race-workspace').hidden = false;
    $('race-title').textContent = state.track;
    $('map-title').textContent = state.track;
    $('lap-count').textContent = `Lap ${state.lap} / ${state.laps}`;
    $('race-clock').textContent = clock(state.time);
    $('flag').textContent = state.finished ? 'FINAL' : state.checkered ? 'CHECKERED' : state.caution ? 'CAUTION' : 'GREEN';
    $('flag').className = `flag ${state.caution ? 'caution' : state.checkered ? 'finished' : ''}`;
    $('map-message').textContent = state.finished ? 'RACE COMPLETE' : state.caution ? `YELLOW · ${state.caution_laps_remaining} LAPS · ${cautionStatus()}` : `${state.race_type === 'superspeedway' ? 'DRAFTING PACK' : state.race_type === 'short' ? 'SHORT TRACK' : 'SPEEDWAY'} · LAP ${state.lap}/${state.laps}`;
    $('player-name').textContent = `#${c.number} ${c.name}`;
    $('player-position').textContent = c.retired ? 'DNF' : `P${c.position}`;
    $('fuel-value').textContent = `${c.fuel_laps.toFixed(1)} laps`;
    $('fuel-meter').max=state.fuel_capacity;
    $('fuel-meter').value = c.fuel;
    $('tire-value').textContent = `${c.tires.toFixed(0)}%`;
    $('tire-meter').value = c.tires;
    $('handling-value').textContent = c.handling;
    $('last-lap').textContent = visibleLap(c) === '—' ? 'Awaiting first lap' : `Last lap ${visibleLap(c)}s`;
    $('tire-age').textContent = `${c.tire_age} laps`;
    $('stop-count').textContent = `${c.stops} pit stops`;
    const inactive = state.finished || c.finished || Boolean(c.retired);
    choosePanel.hidden=!state.caution;
    $('restart-choice').value=c.restart_preference || 'auto';
    $('restart-choice').disabled=inactive || !state.caution || Boolean(c.restart_lane);
    $('restart-choice-status').textContent=c.restart_lane ? `Locked: ${c.restart_lane}, row ${c.restart_row}. Hold your chosen queue until green.` :
      `Inside: ${state.restart_counts?.inside || 0} chosen · Outside: ${state.restart_counts?.outside || 0} chosen. Set a preference now; it locks when you reach the line on the final caution lap. Staying-out order is frozen; pit stops can change it.`;
    document.querySelectorAll('[data-mode]').forEach(b => {
      b.classList.toggle('active', b.dataset.mode === c.mode);
      b.setAttribute('aria-pressed',String(b.dataset.mode === c.mode)); b.disabled = inactive;
    });
    $('box').disabled = inactive || Boolean(c.pit_remaining) || state.checkered || (state.caution && !['collecting','pit_open'].includes(state.caution_phase));
    $('box').textContent = c.pit_plan ? 'Update pit call' : state.caution ? 'Queue pit stop' : state.charlotte_prototype ? 'Box at pit entry' : 'Box next lap';
    $('cancel-pit').disabled = !c.pit_plan || inactive;
    document.querySelector('#pit-form .control-label span').textContent=state.charlotte_prototype ? 'Enter pit road, service, then accelerate to the backstretch' : 'Service begins at the next start/finish crossing';
    $('pit-status').textContent = c.retired ? c.retired : c.finished ? 'Your driver has finished.' : c.pit_phase ? ({road:'Driving along pit road.',service:'Stopped for service.',exit:'Accelerating on the apron toward the backstretch.'}[c.pit_phase]) : c.caution_pit ? 'Driving through pit road under caution.' : c.pit_remaining ? `Servicing: ${c.pit_remaining.toFixed(1)}s until rejoin.` : state.caution_phase==='collecting' ? `Pit road closed until every running car is single file.${c.pit_plan ? ' Your stop is queued.' : ' You can queue a stop now.'}` : state.caution && state.caution_phase!=='pit_open' ? 'Pit road closed. Preparing the double-file restart.' : c.pit_plan ? `BOX queued · ${c.pit_plan.tires} tires · target ${c.pit_plan.fuel} fuel laps · ${c.pit_plan.adjust} adjustment.` : 'Stay out. No stop queued. Fuel target never removes existing fuel.';
    $('standings').innerHTML = state.cars.map(car => `<tr class="${car.id === c.id ? 'player' : ''}" data-driver="${escape(car.id)}"><td>${car.position}</td><td><div class="driver-cell"><span class="car-number" style="background:${carColor(car)}">${escape(car.number)}</span>${escape(car.name)}${car.pit_remaining ? '<small>PIT</small>' : car.pit_plan ? '<small>BOX</small>' : ''}</div></td><td>${car.retired ? 'DNF' : car.position === 1 ? 'LEADER' : car.laps_down ? `+${car.laps_down}L` : car.gap==null ? '—' : `+${car.gap.toFixed(2)}`}</td><td>${car.retired || car.position===1 || car.interval==null ? '—' : `+${car.interval.toFixed(2)}`}</td><td data-lap-driver="${escape(car.id)}">${visibleLap(car)}</td><td>${car.tires.toFixed(0)}%</td></tr>`).join('');
    document.querySelector('.timing-panel .table-note').textContent=state.gap_note;
    lapCells = new Map([...document.querySelectorAll('[data-lap-driver]')].map(el => [el.dataset.lapDriver,el]));
    $('advice').innerHTML = state.advice.map(a => `<article class="advice ${escape(a.level)}"><h3>${escape(a.title)}</h3><p>${escape(a.text)}</p></article>`).join('');
    $('race-feed').innerHTML = state.events.slice(0,25).map(e => `<div class="feed-item"><time>${clock(e.time)}</time><div><strong>${escape(e.title)}</strong><p>${escape(e.message)}</p></div></div>`).join('');
    $('caution-count').textContent = `${state.cautions} cautions`;
    $('timing-title').textContent = state.finished ? 'Final classification' : state.caution ? 'Frozen caution order' : 'Running order';
    $('recap').hidden = !state.finished;
    if (state.finished) {
      stop();
      $('recap-title').textContent = c.retired ? 'A tough day at the track.' : c.position === 1 ? 'Victory from the pit wall.' : `Home in P${c.position}.`;
      $('recap-text').textContent = `Started P${c.grid}. ${c.retired ? c.retired + '. ' : ''}${c.stops} stops, ${state.cautions} cautions, ${clock(state.time)} race time. ${state.checkered ? 'Winner' : 'Highest classified'}: ${state.cars[0].name}.`;
    }
    if (selected) inspect(selected);
    animateMap(immediate);
    playback();
  }
  chain = loadMaps().then(() => fetch('/api/single-race')).then(r => { if (!r.ok) throw new Error('Unable to load race.'); return r.json(); }).then(data => {
    if (data.state) {
      state = data.state; lastSerial = state.events[0]?.id || 0;
      $('setup-panel').hidden = true; render(true);
    }
  }).catch(e => error(e.message));
})();
