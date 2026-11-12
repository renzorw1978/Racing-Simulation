from pathlib import Path
root=Path(__file__).resolve().parents[2]
stage=Path(__file__).resolve().parent/'spotlight-labels';stage.mkdir(exist_ok=True)
labels="{'Intermediate':'Inter.', 'Short Intermediate':'Short inter.', 'Short':'Short track', 'Road':'Road', 'Super':'Superspd.', 'Superspeedway':'Superspd.', 'Consistency':'Consist.', 'Aggression':'Aggress.', 'Avg driver rating':'Avg rating', 'Reliability':'Reliab.'}"
market=(root/'flask_ui/static/market.js').read_text(encoding='utf-8')
market=market.replace("const ratingLabel = key => ({Short:'Short track', Road:'Road course', Super:'Superspeedway'}[key] || key);",f'const ratingLabel = key => ({labels}[key] || key);')
market=market.replace("button.type='button'; button.dataset.marketSort=column.key;", "button.type='button'; button.dataset.marketSort=column.key;\n        if(column.key.startsWith('grade:')){th.classList.add('rating-column');button.title=column.key.slice(6);button.setAttribute('aria-label',column.key.slice(6)+' rating');}")
market=market.replace("const el=node('span',ratingLabel(label),'grade');el.append", "const el=node('span',ratingLabel(label),'grade');el.title=label;el.setAttribute('aria-label',label+': '+(row.grades[label]||'—'));el.append")
(stage/'market.js').write_text(market,encoding='utf-8')
dense=(root/'flask_ui/static/dense-ui.js').read_text(encoding='utf-8')
anchor="  function preview(row){"
addition=f'''  const shortLabels={labels};
  if(table)[...table.tHead.rows[0].cells].forEach((cell,i)=>{{
    const full=headers[i],button=cell.querySelector('button');
    if(shortLabels[full]&&button){{button.firstChild.textContent=shortLabels[full]+' ';button.title=full;button.setAttribute('aria-label',full+' rating');}}
  }});
'''
assert anchor in dense;dense=dense.replace(anchor,addition+anchor)
dense=dense.replace('dt.textContent=headers[i+1];','dt.textContent=shortLabels[headers[i+1]]||headers[i+1];dt.title=headers[i+1];dt.setAttribute(\'aria-label\',headers[i+1]);')
(stage/'dense-ui.js').write_text(dense,encoding='utf-8')
css=(root/'flask_ui/static/dense-ui.css').read_text(encoding='utf-8')
css+='''
/* Equal spotlight columns and single-line rating labels. */
.lookup-preview dl{grid-template-columns:repeat(auto-fit,minmax(96px,1fr));gap:12px 0}
.lookup-preview dl>div{padding:0 10px;display:grid;grid-template-rows:16px minmax(22px,auto);align-content:start}
.lookup-preview dt{white-space:nowrap;overflow-wrap:normal;line-height:16px}
.lookup-preview dd{margin:5px 0 0;line-height:22px}
@media(max-width:520px){.lookup-preview dl{grid-template-columns:repeat(3,minmax(0,1fr))}.lookup-preview dl>div{padding:0 5px}.lookup-preview dt{font-size:11px}}
'''
(stage/'dense-ui.css').write_text(css,encoding='utf-8')
css=(root/'flask_ui/static/dashboard.css').read_text(encoding='utf-8')
css+='''
/* Rating titles fit the same single-line slots across the recruitment spotlight. */
.market-page .grades{grid-template-columns:repeat(9,minmax(0,1fr));gap:10px 0}
.market-page .grade{white-space:nowrap;line-height:16px;min-height:46px;padding:0 7px;justify-content:start}
.market-page .grade b{line-height:22px;margin-top:4px}
.market-page th.rating-column,.market-page td.rating-cell{min-width:88px;width:88px;text-align:center}
@media(max-width:1250px){.market-page .grades{grid-template-columns:repeat(5,minmax(0,1fr))}}
@media(max-width:600px){.market-page .grades{grid-template-columns:repeat(3,minmax(0,1fr))}.market-page .grade{padding:0 5px}}
'''
(stage/'dashboard.css').write_text(css,encoding='utf-8')
