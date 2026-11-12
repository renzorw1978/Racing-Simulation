from pathlib import Path
import sys,os
from copy import deepcopy
stage=Path(__file__).resolve().parent;root=stage.parents[2]
os.chdir(root);sys.path.insert(0,str(root))
from test_flask_game import FlaskGameTests
from engine.manager_offseason import prepare_manager_offseason
FlaskGameTests.setUpClass();t=FlaskGameTests();t.setUp()
try:
    world=deepcopy(t.initial)
    prepare_manager_offseason(world,seed=42)
    t.install(world)
    for name,url in [('market','/market'),('drivers','/game/competition?view=drivers')]:
        r=t.client.get(url,follow_redirects=True);assert r.status_code==200
        (stage/(name+'.html')).write_text(r.text.replace('/static/',(root/'flask_ui/static').as_uri()+'/'),encoding='utf-8')
finally:t.doCleanups()
