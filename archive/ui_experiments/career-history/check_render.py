from pathlib import Path
from copy import deepcopy
import os,sys
stage=Path(__file__).resolve().parent;root=stage.parents[2]
os.chdir(root);sys.path.insert(0,str(root))
from test_flask_game import FlaskGameTests
FlaskGameTests.setUpClass();t=FlaskGameTests();t.setUp()
try:
    w=deepcopy(t.initial)
    for year in [2024,2025]:
        w.past_world_seasons.append({'year':year,'series':{sid:{'year':year,'champion_name':'Archived Champion','standings':[{'driver_id':f'archived-{i}','name':f'Historic Driver {i}','points':1000-i*10,'starts':30,'wins':3 if i==0 else 0,'top5':5,'top10':10,'avg_finish':15.2,'dnfs':2,'team':'Past Team'} for i in range(25)]} for sid in w.series_states}})
    t.install(w)
    for name,url in [('history','/game/history#world-history'),('profile','/game/driver?series=cup&id=archived-0&view=career')]:
        r=t.client.get(url.split('#')[0]);assert r.status_code==200
        (stage/(name+'.html')).write_text(r.text.replace('/static/',(root/'flask_ui/static').as_uri()+'/'),encoding='utf-8')
finally:t.doCleanups()
