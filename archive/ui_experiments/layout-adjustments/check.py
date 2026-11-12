from pathlib import Path
import os,sys
stage=Path(__file__).resolve().parent
root=stage.parents[2];os.chdir(root);sys.path.insert(0,str(root))
from test_flask_game import FlaskGameTests
FlaskGameTests.setUpClass();t=FlaskGameTests();t.setUp()
try:
    w=t.install()
    def export(name,url):
        r=t.client.get(url);assert r.status_code==200
        (stage/(name+'.html')).write_text(r.text.replace('/static/',(root/'flask_ui/static').as_uri()+'/'),encoding='utf-8')
    export('career','/game/career')
    w.phase='offseason_complete';w.last_world_offseason_summary={'global_signings':[{'Driver':f'Driver {i}','Team':'Example team'} for i in range(30)]}
    t.install(w);export('recap','/game/offseason');export('cars','/game/office')
    w.phase='offseason_decisions';w.player_team_id=None;t.install(w);export('expansion','/game/office')
finally:t.doCleanups()
