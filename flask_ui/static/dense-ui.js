"use strict";
// Keep the existing comma-separated server contract while editing numeric cells.
const customPoints=document.getElementById('custom-points');
if(customPoints){
  const editors=[...document.querySelectorAll('[data-points-editor]')];
  const mode=document.getElementById('mode'),stages=document.querySelector('[name=stages]');
  const format=document.getElementById('format');
  const state=new Map(editors.map(editor=>[editor,editor.dataset.defaults.split(',').map(Number)]));
  function sync(){
    const enabled=customPoints.checked&&mode.value==='single_season';
    document.getElementById('points-editors').hidden=!customPoints.checked;
    editors.forEach(editor=>{
      const active=enabled&&(editor.dataset.pointsEditor!=='stage'||stages.checked);
      editor.hidden=editor.dataset.pointsEditor==='stage'&&!stages.checked;
      editor.querySelector('input[type=hidden]').value=active?state.get(editor).join(','):'';
      editor.querySelectorAll('input[type=number],button').forEach(el=>el.disabled=!active);
      const values=state.get(editor);
      editor.querySelector('[data-add-position]').disabled=!active||values.length>=43;
      editor.querySelector('[data-remove-position]').disabled=!active||values.length<=1;
    });
  }
  function draw(editor){
    const values=state.get(editor),grid=editor.querySelector('.points-grid');grid.replaceChildren();
    values.forEach((value,index)=>{
      const label=document.createElement('label');label.className='points-cell';
      const caption=document.createElement('span');caption.textContent='P'+(index+1);
      const controls=document.createElement('span');controls.className='points-stepper';
      const minus=document.createElement('button');minus.type='button';minus.textContent='−';minus.setAttribute('aria-label',`Decrease ${editor.dataset.pointsEditor} points for P${index+1}`);
      const input=document.createElement('input');input.type='number';input.min='0';input.step='1';input.required=true;input.value=value;input.setAttribute('aria-label',`${editor.dataset.pointsEditor} points for P${index+1}`);
      const plus=document.createElement('button');plus.type='button';plus.textContent='+';plus.setAttribute('aria-label',`Increase ${editor.dataset.pointsEditor} points for P${index+1}`);
      function update(){if(input.validity.valid){values[index]=Number(input.value);sync();}}
      input.addEventListener('input',update);
      minus.addEventListener('click',()=>{input.value=Math.max(0,(Number(input.value)||0)-1);update();});
      plus.addEventListener('click',()=>{input.value=(Number(input.value)||0)+1;update();});
      controls.append(minus,input,plus);label.append(caption,controls);grid.append(label);
    });
    editor.querySelector('[data-position-count]').textContent=values.length+' / 43 positions';sync();
  }
  editors.forEach(editor=>{
    editor.querySelector('[data-add-position]').addEventListener('click',()=>{const v=state.get(editor);if(v.length<43){v.push(0);draw(editor);}});
    editor.querySelector('[data-remove-position]').addEventListener('click',()=>{const v=state.get(editor);if(v.length>1){v.pop();draw(editor);}});
    draw(editor);
  });
  customPoints.addEventListener('change',sync);mode.addEventListener('change',sync);stages.addEventListener('change',sync);
  format.addEventListener('change',()=>{if(!customPoints.checked){const editor=editors[0];state.get(editor)[0]=format.value==='playoffs'?40:Number(editor.dataset.defaults.split(',')[0]);draw(editor);}});
}
document.querySelectorAll('[data-lookup]').forEach(lookup=>{
  const table=lookup.querySelector('table'),rows=[...table?.tBodies[0]?.rows||[]];
  const headers=table?[...table.tHead.rows[0].cells].map(c=>c.textContent.replace('↕','').trim()):[];
  const shortLabels={'Intermediate':'Inter.', 'Short Intermediate':'Short inter.', 'Short':'Short track', 'Road':'Road', 'Super':'Superspd.', 'Superspeedway':'Superspd.', 'Consistency':'Consist.', 'Aggression':'Aggress.', 'Avg driver rating':'Avg rating', 'Reliability':'Reliab.'};
  if(table)[...table.tHead.rows[0].cells].forEach((cell,i)=>{
    const full=headers[i],button=cell.querySelector('button');
    if(shortLabels[full]&&button){button.firstChild.textContent=shortLabels[full]+' ';button.title=full;button.setAttribute('aria-label',full+' rating');}
  });
  function preview(row){
    rows.forEach(r=>r.classList.toggle('selected',r===row));
    lookup.querySelector('[data-lookup-name]').textContent=row.cells[0].textContent.trim();
    const stats=lookup.querySelector('[data-lookup-stats]');stats.replaceChildren();
    [...row.cells].slice(1).forEach((cell,i)=>{const pair=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=shortLabels[headers[i+1]]||headers[i+1];dt.title=headers[i+1];dt.setAttribute('aria-label',headers[i+1]);dd.textContent=cell.textContent.trim();pair.append(dt,dd);stats.append(pair);});
  }
  rows.forEach(row=>{row.addEventListener('mouseenter',()=>preview(row));row.addEventListener('focusin',()=>preview(row));});
  lookup.querySelector('[data-lookup-search]').addEventListener('input',e=>{const query=e.target.value.toLowerCase();rows.forEach(row=>row.hidden=!row.textContent.toLowerCase().includes(query));const visible=rows.filter(r=>!r.hidden);lookup.querySelector('[data-lookup-count]').textContent=visible.length;if(visible.length)preview(visible[0]);else{lookup.querySelector('[data-lookup-name]').textContent='No matches';lookup.querySelector('[data-lookup-stats]').replaceChildren();}});
  if(rows.length)preview(rows[0]);
});
