from pathlib import Path
import sys, os

stage=Path(__file__).resolve().parent
root=stage.parents[2]
os.chdir(root);sys.path.insert(0,str(root))
from test_flask_game import FlaskGameTests
from flask_views import lookup_context

FlaskGameTests.setUpClass()
t=FlaskGameTests();t.setUp()
try:
    world=t.install();t.post('simulate')
    def export(name,url):
        response=t.client.get(url)
        assert response.status_code==200,(name,response.status_code)
        text=response.text.replace('/static/',(root/'flask_ui/static').as_uri()+'/')
        (stage/(name+'.html')).write_text(text,encoding='utf-8')
    for name,url in [('drivers','/game/competition?view=drivers'),('teams','/game/competition?view=teams'),('results','/game/competition?view=results'),('career','/game/career'),('home','/game/home')]:export(name,url)
    context=lookup_context(world,world.series_states['cup'],'drivers')
    assert all(key in context['lookup_columns'] for key in ['Consistency','Aggression','Clutch','Potential'])
    assert len(context['lookup_rows'])==len(world.series_states['cup'].drivers)
    world.phase='offseason_complete'
    world.last_world_offseason_summary={'global_signings':[{'Driver':'Example signing','Team':'Example team'}],'series':{'cup':{'progression':[{'Driver':'Example driver','Before':78,'After':80}]}}}
    t.install(world);export('offseason','/game/offseason')
    world.phase='season_complete'
    world.past_world_seasons=[{'year':world.year,'series':{'cup':{'champion_name':'Example champion','standings':[{'Position':1,'Driver':'Example champion','Points':2000}]}}}]
    t.install(world);export('season','/game/season')
    response=t.post('new',slot='custom-points-test',mode='single_season',series='cup',format='chase',finish_points='51,20,0',stage_points='6,2',stages='on')
    assert 'Career created.' in response.text
    from persistence.save_load import _world_from_dict
    import json
    saved=_world_from_dict(json.loads((t.root/'custom-points-test.json').read_text()))
    assert saved.series_states['cup'].finish_points[:4]==[51,20,0,0]
    assert saved.series_states['cup'].stage_points[:3]==[6,2,0]
    print('Routes, rating coverage and custom points persistence verified using temporary saves.')
finally:t.doCleanups()
