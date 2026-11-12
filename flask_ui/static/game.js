"use strict";
document.querySelectorAll('[data-toast]').forEach(toast => {
    let timer;
    const pause = () => clearTimeout(timer);
    const dismiss = () => {
        pause();
        toast.classList.add('leaving');
        setTimeout(() => toast.remove(), 180);
    };
    const resume = () => {
        pause();
        if (!toast.classList.contains('error') && !toast.matches(':hover') && !toast.contains(document.activeElement)) {
            timer = setTimeout(dismiss, 4500);
        }
    };
    toast.querySelector('.toast-close').addEventListener('click', dismiss);
    toast.addEventListener('mouseenter', pause);
    toast.addEventListener('mouseleave', resume);
    toast.addEventListener('focusin', pause);
    toast.addEventListener('focusout', () => setTimeout(resume, 0));
    resume();
});
document.querySelectorAll('.sortable').forEach(table => {
    table.querySelectorAll('[data-sort-column]').forEach(button => button.addEventListener('click', () => {
        const index=Number(button.dataset.sortColumn), th=button.closest('th');
        const descending=th.getAttribute('aria-sort')==='ascending';
        table.querySelectorAll('th').forEach(h=>h.setAttribute('aria-sort','none'));
        th.setAttribute('aria-sort',descending?'descending':'ascending');
        const rows=Array.from(table.tBodies[0].rows);
        rows.sort((a,b)=>{
            const av=a.cells[index].dataset.sortValue,bv=b.cells[index].dataset.sortValue;
            const number=v=>v.trim()!==''&&Number.isFinite(Number(v));
            const compared=number(av)&&number(bv)?Number(av)-Number(bv):av.localeCompare(bv,undefined,{numeric:true});
            return compared*(descending?-1:1);
        });
        table.tBodies[0].append(...rows);
    }));
});
document.querySelectorAll('.directory-search').forEach(input=>input.addEventListener('input',()=>{
    input.parentElement.querySelectorAll('.directory>a').forEach(link=>link.hidden=!link.textContent.toLowerCase().includes(input.value.toLowerCase()));
}));
document.querySelectorAll('[data-back]').forEach(link=>link.addEventListener('click',event=>{
    if(document.referrer && new URL(document.referrer).origin===location.origin && history.length>1){event.preventDefault();history.back();}
}));
document.querySelectorAll('[data-panel]').forEach(tab=>tab.addEventListener('click',()=>{
    document.querySelectorAll('.tab-panel').forEach(panel=>panel.hidden=panel.id!==tab.dataset.panel);
    document.querySelectorAll('[data-panel]').forEach(t=>t.classList.toggle('active',t===tab));
}));
if(location.hash){const active=document.querySelector(`[data-panel="${CSS.escape(location.hash.slice(1))}"]`);if(active)active.click();}
const setup=document.getElementById('setup-data');
if(setup){
    const data=JSON.parse(setup.textContent),mode=document.getElementById('mode'),series=document.getElementById('setup-series'),team=document.getElementById('setup-team');
    function updateSeries(){
        team.replaceChildren(...data.teams[series.value].map(t=>{const option=document.createElement('option');option.value=t.id;option.textContent=t.name;return option;}));
        document.querySelectorAll('[data-setting]').forEach(input=>{const value=data.profiles[series.value][input.dataset.setting];input.value=input.hasAttribute('data-index')?value[Number(input.dataset.index)]:value;});
        updateMode();
    }
    function updateMode(){
        document.getElementById('single-settings').hidden=mode.value!=='single_season';
        document.getElementById('team-label').hidden=mode.value!=='manager';
        document.getElementById('series-label').hidden=!['manager','single_season'].includes(mode.value);
        document.getElementById('mode-note').textContent={manager:'Manage your team while all four series run together.',expansion:'The first season will be simulated. Then you can create your team in the offseason.',sandbox:'Watch all four series develop without a managed team.',single_season:'Run one championship. Development, finances and offseason markets are disabled.'}[mode.value];
        const format=document.getElementById('format');
        format.disabled=mode.value==='single_season'&&series.value==='arca';
        if(format.disabled)format.value='full_season';
    }
    series.addEventListener('change',updateSeries);mode.addEventListener('change',updateMode);updateSeries();
}
document.querySelectorAll('form[method=post]').forEach(form=>form.addEventListener('submit',event=>{
    if(form.dataset.busy){event.preventDefault();return;}
    form.dataset.busy='true';
    const notice=document.createElement('div');notice.className='busy-note';notice.setAttribute('role','status');
    notice.textContent=form.querySelector('[name=action]')?.value==='new'?'Creating your racing world…':'Updating your career…';document.body.append(notice);
    form.querySelectorAll('button').forEach(button=>{button.disabled=true;});
}));
// Re-enable forms restored from the browser's back/forward cache; the server also checks revisions.
window.addEventListener('pageshow',event=>{if(event.persisted)location.reload();});
