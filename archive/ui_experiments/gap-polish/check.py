from pathlib import Path
import os,sys,re
from copy import deepcopy
stage=Path(__file__).resolve().parent;root=stage.parents[2]
os.chdir(root);sys.path.insert(0,str(root))
from test_flask_game import FlaskGameTests
FlaskGameTests.setUpClass();t=FlaskGameTests();t.setUp()
try:
    for format in ['chase','playoffs']:
        w=deepcopy(t.initial);s=w.series_states['cup'];s.championship_format=format
        for i,d in enumerate(s.drivers.values()):d.points=1000-i*10
        t.install(w);r=t.client.get('/game/home');assert r.status_code==200
        assert 'class="cut-line"' in r.text
        assert re.search(r'>\s*\+10\s*</td>',r.text)
        (stage/(format+'.html')).write_text(r.text.replace('/static/',(root/'flask_ui/static').as_uri()+'/'),encoding='utf-8')
    print('Chase and playoff cutoff gaps render with explicit positive signs.')
finally:t.doCleanups()
