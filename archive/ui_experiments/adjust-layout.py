from pathlib import Path
root=Path(__file__).resolve().parents[2]
stage=Path(__file__).resolve().parent/'layout-adjustments'
stage.mkdir(exist_ok=True)
game=(root/'flask_ui/templates/game.html').read_text(encoding='utf-8')
old='<label>Save name<input name="slot" required maxlength="80" placeholder="my_save" value="my_save"></label><label class="checkbox"><input type="checkbox" name="overwrite"> Replace existing save with this name</label>'
assert old in game
game=game.replace(old,'<div class="save-name-group">'+old+'</div>',1)
game=game.replace('class="action-form">','class="action-form action-{{ kind }}">',1)
(stage/'game.html').write_text(game,encoding='utf-8')
recap=(root/'flask_ui/templates/_offseason_reports.html').read_text(encoding='utf-8').replace('class="recap-grid section-gap"','class="recap-grid offseason-recap section-gap"')
(stage/'_offseason_reports.html').write_text(recap,encoding='utf-8')
css=(root/'flask_ui/static/dense-ui.css').read_text(encoding='utf-8')
css+='''
/* Equal-height offseason reports with independent, keyboard-accessible scrolling. */
.offseason-recap>section{height:290px;display:flex;flex-direction:column;overflow:hidden}
.offseason-recap>section>h3{flex:0 0 auto;min-height:38px;align-items:center;margin:0 0 8px}
.offseason-recap .table-scroll{flex:1;min-height:0;max-height:none;overflow:auto;overscroll-behavior:contain}
.offseason-recap .report-scroll th{position:sticky;top:0;z-index:2;background:var(--raised)}
.offseason-recap .empty-state{flex:1;display:flex;align-items:center;justify-content:center;color:var(--muted)}
.save-name-group{min-width:0;margin:4px 0}
.career-grid .action-form .save-name-group>label{margin:0}
.career-grid .action-form .save-name-group>.checkbox{margin-top:8px;align-items:start;font-size:11px;line-height:1.4;font-weight:400}
.save-name-group input[name=slot]{width:100%}
.save-name-group input[type=checkbox]{flex-shrink:0;margin-top:2px}
.action-form.action-expansion{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px 16px;width:100%;align-items:end}
.action-form.action-expansion>label{min-width:0}
.action-form.action-expansion>p{grid-column:1/-1;order:2;margin:0}
.action-form.action-expansion>button{grid-column:1/-1;order:3;justify-self:end;align-self:end;margin-top:4px}
.action-form.action-car{display:flex;width:100%;align-items:end;justify-content:space-between;gap:12px}
.action-form.action-car>label{max-width:180px;min-width:100px;flex:0 1 180px}
.action-form.action-car>button{margin-left:auto;align-self:end}
@media(max-width:850px){.action-form.action-expansion{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:520px){.action-form.action-expansion{grid-template-columns:1fr}}
'''
(stage/'dense-ui.css').write_text(css,encoding='utf-8')
