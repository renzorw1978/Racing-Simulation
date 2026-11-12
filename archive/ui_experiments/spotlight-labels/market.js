"use strict";
let data = JSON.parse(document.getElementById('initial-data').textContent);
let selected = data.rows.find(r => !r.signed)?.id || data.rows[0]?.id;
let busy = false, sort = 'default', descending = false;
const $ = id => document.getElementById(id);
const money = n => new Intl.NumberFormat('en-US', {style:'currency',currency:'USD',maximumFractionDigits:0}).format(n);
const node = (tag, text, cls) => {const el = document.createElement(tag); el.textContent = text; if(cls) el.className = cls; return el;};
const color = chance => chance < 40 ? '#cd5656' : chance < 65 ? '#bc8c2c' : '#26986b';
const current = () => data.rows.find(r => r.id === selected);
const ratingKeys = [...new Set(data.rows.flatMap(row => Object.keys(row.grades)))];
const preferredRatings = ['Intermediate', 'Short Intermediate', 'Short', 'Road', 'Speedway', 'Super', 'Consistency', 'Aggression', 'Clutch'];
ratingKeys.sort((a, b) => {
    const index = key => preferredRatings.includes(key) ? preferredRatings.indexOf(key) : preferredRatings.length;
    return index(a) - index(b) || a.localeCompare(b);
});
const ratingLabel = key => ({'Intermediate':'Inter.', 'Short Intermediate':'Short inter.', 'Short':'Short track', 'Road':'Road', 'Super':'Superspd.', 'Superspeedway':'Superspd.', 'Consistency':'Consist.', 'Aggression':'Aggress.', 'Avg driver rating':'Avg rating', 'Reliability':'Reliab.'}[key] || key);
const columns = [
    {key:'name', label:'Driver'}, {key:'age', label:'Age'}, {key:'overall', label:'Overall'},
    ...ratingKeys.map(key => ({key:'grade:'+key, label:ratingLabel(key)})),
    {key:'potential', label:'Potential'}, {key:'chance', label:'Signing odds'}, {key:'status', label:'Status / team'}
];
function headers() {
    $('market-headers').replaceChildren(...columns.map(column => {
        const th=node('th',''), button=node('button',column.label+' ↕');
        th.setAttribute('scope','col'); th.setAttribute('aria-sort','none');
        button.type='button'; button.dataset.marketSort=column.key;
        if(column.key.startsWith('grade:')){th.classList.add('rating-column');button.title=column.key.slice(6);button.setAttribute('aria-label',column.key.slice(6)+' rating');}
        button.onclick=()=>{
            descending=sort===column.key?!descending:column.key==='overall'||column.key==='chance'||column.key.startsWith('grade:');
            sort=column.key;table();
        };
        if(column.key==='potential')button.title='Potential is unknown for every driver; sorting does not reveal hidden ratings.';
        th.append(button);return th;
    }),node('th','Offer'));
}
function preview(row) {
    if(!row) return;
    $('preview-name').textContent = row.name;
    $('preview-meta').textContent = `Age ${row.age} · ${row.previous} · Last finish ${row.finish} · ${row.wins} wins`;
    $('preview-stars').textContent = row.stars;
    $('grades').replaceChildren(...ratingKeys.map(label => {const el=node('span',ratingLabel(label),'grade');el.title=label;el.setAttribute('aria-label',label+': '+(row.grades[label]||'—'));el.append(node('b',row.grades[label]||'—'));return el;}));
}
function selectDriver(id) {selected=id;$('pay').value=100;render();}
function contract() {
    const row=current(); if(!row) return;
    if(data.direct) $('pay').value=100;
    $('pay').disabled=Boolean(data.direct);
    const years=$('years').value, percent=$('pay').value;
    $('selected-name').textContent=row.name;
    $('contract-fields').hidden=row.signed;
    document.querySelector('.fine-print').textContent=data.direct?'Remaining free agents sign immediately at their asking price. The total upfront cost is charged when you sign.':'Total upfront contract cost. Your budget is charged only if the driver signs. Offers are decided when you advance the week.';
    let blocked=row.signed || (!data.direct && data.week>data.maxWeeks) || data.seats===0 || busy;
    let note=row.signed ? row.status : (!data.direct && data.week>data.maxWeeks) ? (data.live?'Your signing window is complete. Finish the offseason in the Owner’s Office.':'The practice signing period is complete. Reset to try again.') : data.seats===0 ? 'All your seats are filled.' : '';
    if(!row.signed) {
        const quote=row.quotes[years], offer=quote.offers[percent], normal=quote.offers['100'];
        $('percent').textContent=percent+'% of asking';$('amount').textContent=money(offer.cost);
        $('asking').textContent=`Asking ${money(quote.base)} · ${years} year${years==='1'?'':'s'}`;
        $('chance').textContent=offer.chance+'%';$('chance-fill').style.width=offer.chance+'%';$('chance-fill').style.background=color(offer.chance);
        const delta=offer.chance-normal.chance;
        $('pay-effect').textContent=data.direct?'Available to sign at asking price.':`Pay adjustment: ${delta>=0?'+':''}${delta} percentage points (max ±5).`;
        if(data.budget<offer.cost){blocked=true;note='This offer exceeds your available budget.';}
        if(data.offers.some(o=>o.driver_id===row.id)){blocked=true;note='Offer submitted. Advance the week for a decision.';}
    }
    $('offer-note').textContent=note;$('offer').disabled=blocked;$('offer').textContent=row.signed?'Signed · Offer locked':(data.direct?'Sign driver →':'Submit offer →');
}
function table() {
    const query=$('search').value.toLowerCase().trim(), filter=$('filter').value, years=$('years').value;
    let rows=data.rows.filter(r=>(filter==='all'||(filter==='signed'?r.signed:!r.signed)) && `${r.name} ${r.status} ${r.previous}`.toLowerCase().includes(query));
    const chance=r=>r.signed?-1:r.quotes[years].offers['100'].chance;
    if(sort!=='default') rows.sort((a,b)=>MarketSort.compare(a,b,sort,descending,years));
    document.querySelectorAll('[data-market-sort]').forEach(button=>{
        const active=button.dataset.marketSort===sort;
        button.closest('th').setAttribute('aria-sort',active?(descending?'descending':'ascending'):'none');
        button.textContent=columns.find(c=>c.key===button.dataset.marketSort).label+(active?(descending?' ↓':' ↑'):' ↕');
    });
    $('count').textContent=rows.length;$('empty').hidden=rows.length>0;
    $('drivers').replaceChildren(...rows.map(row=>{
        const tr=node('tr','',row.id===selected?'selected':'');
        tr.onmouseenter=()=>preview(row);tr.onmouseleave=()=>preview(current());
        const name=node('td',''), button=node('button',row.name,'driver-name');
        button.setAttribute('aria-pressed',String(row.id===selected));button.onclick=()=>selectDriver(row.id);
        button.onfocus=()=>preview(row);button.onblur=()=>preview(current());
        name.append(button,node('small',row.series));
        tr.append(name,node('td',row.age),node('td',row.stars,'stars'));
        ratingKeys.forEach(key=>tr.append(node('td',row.grades[key]||'—','rating-cell')));
        tr.append(node('td','?'));
        const odds=node('td','');
        if(row.signed) odds.textContent='—'; else {
            const p=chance(row), wrap=node('div','','odds'), track=node('div','','track'), fill=node('div','');
            fill.style.width=p+'%';fill.style.background=color(p);track.append(fill);wrap.append(track,node('span',p+'%'));odds.append(wrap);
        }
        const action=node('td',''), offer=node('button',row.signed?'Locked':'Offer','offer-row');
        offer.disabled=row.signed||busy||(!data.direct&&data.week>data.maxWeeks)||!data.seats||data.offers.some(o=>o.driver_id===row.id);
        offer.onclick=()=>{selectDriver(row.id);$('years').focus();};action.append(offer);
        tr.append(odds,node('td',row.status,row.signed?'status signed-status':'status'),action);return tr;
    }));
}
function render() {
    $('team').textContent=data.team;$('budget').textContent=money(data.budget);
    $('open-seats').textContent=data.seats;
    if(data.live)document.querySelectorAll('input[name="revision"]').forEach(input=>input.value=data.revision);
    $('week').textContent=data.direct?'Remaining free agents':data.week>data.maxWeeks?'Market complete':`Week ${data.week} of ${data.maxWeeks}`;
    $('seats').textContent=`${data.seats} open seat${data.seats===1?'':'s'} · ${data.offers.length} pending offer${data.offers.length===1?'':'s'}`;
    $('advance').disabled=busy||data.direct||data.week>data.maxWeeks;$('reset').disabled=busy;
    const activity=[...data.offers.map(o=>`${o.driver_name} · ${money(o.cost)} · Awaiting decision`),...data.history.slice().reverse().map(o=>`Week ${o.week} · ${o.driver_name} · ${o.status}`)];
    $('activity').replaceChildren(...(activity.length?activity:['No offers yet. Select a driver to start your recruitment.']).map(t=>node('span',t)));
    preview(current());contract();table();
}
async function act(action, extra={}) {
    if(busy) return; busy=true;render();
    try {
        const response=await fetch(data.actionUrl||'/action',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name=csrf-token]').content},body:JSON.stringify({action,revision:data.revision,...extra})});
        if(!response.headers.get('content-type')?.includes('application/json')) throw new Error('Please refresh the page to reconnect to your practice career.');
        const result=await response.json();if(!response.ok)throw new Error(result.error);
        data=result.data;if(action==='reset'||!data.rows.some(r=>r.id===selected))selected=data.rows.find(r=>!r.signed)?.id||data.rows[0]?.id;
        $('notice').textContent=result.message;
    } catch(error) {$('notice').textContent=error.message;}
    finally {busy=false;render();$('notice').classList.add('visible');clearTimeout(window.noticeTimer);window.noticeTimer=setTimeout(()=>$('notice').classList.remove('visible'),6000);}
}
$('search').oninput=table;$('filter').onchange=table;$('years').onchange=()=>{contract();table();};$('pay').oninput=contract;
$('offer').onclick=()=>act('offer',{driver:selected,years:Number($('years').value),percent:Number($('pay').value)});
$('advance').onclick=()=>act('advance');$('reset').onclick=()=>data.live?location.assign('/game/office'):act('reset');
headers();
render();
