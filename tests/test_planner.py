import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
class Planner(unittest.TestCase):
    def test_schedule_validation_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={**os.environ,'XDG_STATE_HOME':tmp,'PYTHONPATH':str(ROOT/'app')}
            code=r"""import server,json
old={'id':'p','title':'Algebra','goal':'Exam','due':'2027-01-30','tasks':[{'id':'t','title':'Read','material':'book','due':'2027-01-04','done':True}]}
clean=server.clean_preferences({'plans':[old]}, {})['plans'][0]
assert clean['tasks'][0]['done'] and clean['tasks'][0]['repeat']=='none'
assert clean['tasks'][0]['completedDates']==[] and clean['tasks'][0]['unit'] is None
t={**old['tasks'][0],'done':False,'repeat':'weekly','until':'2027-01-25','time':'09:30','minutes':60,'unit':0,'lesson':'Courses/Math/lecture.pdf','completedDates':['2027-01-11','2027-01-04','2027-01-04']}
pp={'plans':[{**old,'tasks':[t]}]}
saved=server.clean_preferences(pp,{})['plans'][0]['tasks'][0]
assert saved['completedDates']==['2027-01-04','2027-01-11'] and not saved['done']
assert saved['unit']==0 and saved['minutes']==60 and saved['time']=='09:30'
for changes in ({'repeat':'monthly'},{'due':''},{'until':'2027-01-01'},{'completedDates':['2027-01-05']},{'completedDates':['2027-02-01']},{'time':'25:00'},{'minutes':True},{'unit':-1},{'lesson':'Courses/../secret'}):
    try:server.clean_preferences({'plans':[{**old,'tasks':[{**t,**changes}]}]}, {})
    except ValueError:pass
    else:raise AssertionError(changes)
with server.connect() as c:
    rev=int(c.execute("SELECT value FROM settings WHERE key='revision'").fetchone()[0])
server.store({'revision':rev,'preferences':pp,'statuses':{},'details':{}})
with server.connect() as c:
    prefs=json.loads(c.execute("SELECT value FROM settings WHERE key='preferences'").fetchone()[0])
    assert prefs['plans'][0]['tasks'][0]==saved
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)

    def test_cycle_calendar_preferences(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={**os.environ,'XDG_STATE_HOME':tmp,'PYTHONPATH':str(ROOT/'app')}
            code=r"""import server,json
assert server.clean_preferences({}, {})['cycleCalendar']=={'enabled':False,'start':''}
setting={'enabled':True,'start':'2024-01-01'}
assert server.clean_preferences({'cycleCalendar':setting},{})['cycleCalendar']==setting
assert server.clean_preferences({'cycleCalendar':{**setting,'enabled':False}}, {})['cycleCalendar']=={'enabled':False,'start':'2024-01-01'}
for invalid in (None,[],{'enabled':1,'start':'2024-01-01'},{'enabled':True,'start':''},{'enabled':True,'start':'2024-01-02'},{'enabled':False,'start':'2024-02-30'}):
    try:server.clean_preferences({'cycleCalendar':invalid},{})
    except ValueError:pass
    else:raise AssertionError(invalid)
with server.connect() as c:rev=int(c.execute("SELECT value FROM settings WHERE key='revision'").fetchone()[0])
server.store({'revision':rev,'preferences':{'cycleCalendar':setting}})
with server.connect() as c:
    assert json.loads(c.execute("SELECT value FROM settings WHERE key='preferences'").fetchone()[0])['cycleCalendar']==setting
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)
