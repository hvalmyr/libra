import os
import pathlib
import shutil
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

    @unittest.skipUnless(shutil.which('node'),'node required for calendar rendering checks')
    def test_cycle_week_display_and_month_boundary(self):
        code=r"""const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/views.js','utf8');
const css=fs.readFileSync('app/styles.css','utf8');
const start=source.indexOf('const cycleDayMs='),end=source.indexOf('let cycleMode=',start);
assert(start>=0&&end>start);
vm.runInNewContext(source.slice(start,end)+`
  for(let week=0;week<52;week++){
    const c=cycleInfo(cycleShift('2024-01-01',week*7),'2024-01-01');
    assert.equal(cycleWeekText(c),String(week+1));
  }
  assert.equal(cycleMonthAlternate('2024-01-31'),false);
  assert.equal(cycleMonthAlternate('2024-02-01'),true);
  assert.equal(cycleMonthAlternate('2025-01-01'),false);
  assert(cycleMonthBoundary('2024-02-29')&&cycleMonthBoundary('2024-03-01'));
  assert(!cycleMonthBoundary('2024-03-04'));
  for(let w=0;w<52;w++){const c=cycleInfo(cycleShift('2024-01-01',w*7),'2024-01-01');
    const q=cyclePeriod(c,'2024-01-01','quarter'),y=cyclePeriod(c,'2024-01-01','year'),p=cyclePeriod(c,'2024-01-01','cycle');
    assert.equal(q.start,cycleShift('2024-01-01',Math.floor(w/13)*91));assert.equal(q.weeks,13);assert.equal(y.weeks,52);assert.equal(p.weeks,w%13===12?1:4);
  }
  assert.equal(cycleWeekText(null),'—');
  assert.equal(cycleWeekText(cycleInfo('2024-12-30','2024-01-01')),'1');
`,{assert});
assert(source.includes('cycleWeekText(ci)'));
assert(source.includes("calendarCell(localDay(d),d.getMonth()!==month.getMonth())"));
assert(source.includes("cell.classList.toggle('month-alternate',cycleMonthAlternate(iso))"));
assert.match(css,/\.calendar-day\.outside\{[^}]*background:color-mix/);
assert.match(css,/\.calendar-day\.month-alternate:not\(\[aria-pressed=true\]\)/);
assert.match(css,/\.calendar-day\.cycle-rest-day\{border-color:var\(--green\)\}/);
assert.match(css,/\.cycle-week\.rest\{border-color:var\(--green\)/);
assert.doesNotMatch(css,/\.calendar-day\.cycle-rest-day[^{}]*\{[^}]*background:/);
assert.match(css,/\.cycle-modes\{[^}]*border:0/);
assert.match(css,/\.calendar-day\[aria-pressed=true\]\{[^}]*background:var\(--active\)/);
"""
        subprocess.run(['node','-e',code],cwd=ROOT,check=True)

    @unittest.skipUnless(shutil.which('node'),'node required for smart scheduler')
    def test_smart_scheduler(self):
        code=r"""const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/views.js','utf8');
const a=source.indexOf('function smartSchedule('),b=source.indexOf('function renderReadingPlanner(',a);
assert(a>=0&&b>a);
vm.runInNewContext(source.slice(a,b)+`
const t=(id,minutes,due='',extra={})=>({id,title:id,minutes,due,done:false,repeat:'none',time:'',...extra});
const opts={planId:'p',start:'2027-01-04',end:'2027-01-10',now:'2027-01-04',days:[1,2,3,4,5],budget:60,skipRest:false,includeOverdue:true};
const plans=[{id:'p',due:'2027-01-06',tasks:[t('a',30),t('b',30,'2027-01-01'),t('c',90),t('d',0),t('e',30,'2027-01-05'),t('f',20,'',{done:true}),t('g',10,'2027-01-01',{repeat:'daily',until:'2027-01-05'}),t('fixed-clock',10,'2027-01-01',{time:'09:00'})]},{id:'other',tasks:[t('fixed',50,'2027-01-04'),t('unknown',0,'2027-01-05')]}];
const before=JSON.stringify(plans),r=smartSchedule(plans,opts);
assert.equal(JSON.stringify(plans),before);
assert.equal(r.changes.length,2);assert(r.changes.every(x=>x.day==='2027-01-06'));
assert.equal(r.unplaced.length,2);assert.equal(r.blocked,1);
assert(!smartSchedule(plans,{...opts,includeOverdue:false}).changes.some(x=>x.id==='b'));
const rest=smartSchedule([{id:'p',tasks:[t('a',30)]}],{...opts,start:'2027-03-29',end:'2027-04-04',now:'2027-03-29',skipRest:true,cycle:{enabled:true,start:'2027-01-04'}});
assert.equal(rest.changes.length,0);assert.equal(rest.restExcluded,5);
const repeated=smartSchedule([{id:'p',tasks:[t('a',30),t('b',30)]}],opts);
assert.equal(repeated.changes[0].day,'2027-01-04');assert.equal(repeated.changes[1].day,'2027-01-05');
assert.throws(()=>smartSchedule(plans,{...opts,budget:0}));
assert.throws(()=>smartSchedule(plans,{...opts,start:'2027-02-30'}));
assert.throws(()=>smartSchedule(plans,{...opts,end:'2028-01-04'}));
const book={material:'book',maxPages:100,first:1,last:45,pagesPerHour:30,sessionMinutes:40};
const reading=readingSchedule([{id:'p',tasks:[]},{id:'other',tasks:[t('fixed',30,'2027-01-04')]}],opts,book);
assert.equal(reading.remaining,0);assert.equal(reading.sessions[0].first,1);assert.equal(reading.sessions[0].last,15);assert.equal(reading.sessions.at(-1).last,45);
for(let i=1;i<reading.sessions.length;i++){assert.equal(reading.sessions[i].first,reading.sessions[i-1].last+1);assert(reading.sessions[i].day>=reading.sessions[i-1].day)}
assert.equal(readingSchedule([{id:'p',tasks:[]}],{...opts,end:opts.start},{...book,last:100}).remaining,70);
assert.throws(()=>readingSchedule([{id:'p',tasks:[t('range',10,'',{material:'book',unit:5,endUnit:9})]}],opts,book));
assert.throws(()=>readingSchedule([{id:'p',tasks:[]}],opts,{...book,last:101}));
`,{assert});
"""
        subprocess.run(['node','-e',code],cwd=ROOT,check=True)

    def test_reading_range_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={**os.environ,'XDG_STATE_HOME':tmp,'PYTHONPATH':str(ROOT/'app')}
            code=r"""import server
task={'id':'t','title':'Read','material':'book','due':'2027-01-04','done':False,'unit':12,'endUnit':20}
p={'id':'p','title':'Plan','goal':'','due':'','tasks':[task]}
assert server.clean_preferences({'plans':[p]}, {})['plans'][0]['tasks'][0]['endUnit']==20
for changes in ({'endUnit':11},{'endUnit':True},{'unit':0},{'material':''},{'repeat':'daily'},{'endUnit':100001}):
    try:server.clean_preferences({'plans':[{**p,'tasks':[{**task,**changes}]}]}, {})
    except ValueError:pass
    else:raise AssertionError(changes)
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)


    @unittest.skipUnless(shutil.which('node'),'node required for study statistics')
    def test_study_statistics(self):
        code=r"""const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/views.js','utf8'),a=source.indexOf('function studyStatistics('),b=source.indexOf('let statsPeriod=',a);
vm.runInNewContext(source.slice(a,b)+
  "const p=[{id:'p',title:'Plan',tasks:[{id:'a',due:'2026-12-14',done:true,minutes:30,unit:1,endUnit:10},{id:'b',due:'2026-12-15',done:false,minutes:60},{id:'r',due:'2026-12-13',repeat:'daily',done:true,completedDates:['2026-12-14'],minutes:20},{id:'u',due:'',done:true,minutes:10},{id:'z',due:'2026-12-15',done:true,minutes:0}]}];"+
  "const before=JSON.stringify(p),r=studyStatistics(p,{'2026-12-14':45},'2026-12-14','2026-12-15');"+
  "assert.equal(JSON.stringify(p),before);assert.equal(r.total.planned,4);assert.equal(r.total.done,3);assert.equal(r.total.plannedMinutes,110);assert.equal(r.total.doneMinutes,50);assert.equal(r.total.actual,45);assert.equal(r.total.loggedDays,1);assert.equal(r.total.pages,10);assert.equal(r.total.unknown,1);assert.equal(r.total.undatedDone,1);assert.equal(r.days[1].actual,0);assert.equal(r.plans[0].done,3);assert.throws(()=>studyStatistics(p,{},'2026-02-30','2026-03-01'));",
  {assert});
"""
        subprocess.run(['node','-e',code],cwd=ROOT,check=True)

    def test_study_time_preferences(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={**os.environ,'XDG_STATE_HOME':tmp,'PYTHONPATH':str(ROOT/'app')}
            code=r"""import server,json
assert server.clean_preferences({}, {})['studyMinutes']=={}
log={'2026-12-14':45,'2026-12-15':120}
assert server.clean_preferences({'studyMinutes':log},{})['studyMinutes']==log
for bad in ([],None,{'2026-02-30':5},{'2026-12-15':True},{'2026-12-15':0},{'2026-12-15':1441},{'':10}):
    try:server.clean_preferences({'studyMinutes':bad},{})
    except ValueError:pass
    else:raise AssertionError(bad)
with server.connect() as c:rev=int(c.execute("SELECT value FROM settings WHERE key='revision'").fetchone()[0])
server.store({'revision':rev,'preferences':{'studyMinutes':log}})
with server.connect() as c:assert json.loads(c.execute("SELECT value FROM settings WHERE key='preferences'").fetchone()[0])['studyMinutes']==log
"""
            subprocess.run([sys.executable,'-c',code],env=env,check=True)

    @unittest.skipUnless(shutil.which('node'),'node required for rescheduling')
    def test_replanning(self):
        code=r"""const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/views.js','utf8');
const read=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
vm.runInNewContext(read('function smartSchedule(','function readingSchedule(')+read('function replanSchedule(','function renderReplan(')+`
const t=(id,due,minutes,extra={})=>({id,title:id,due,minutes,done:false,repeat:'none',time:'',...extra});
const opts={planId:'p',start:'2027-01-04',end:'2027-01-08',now:'2027-01-04',days:[1,2,3,4,5],budget:60,skipRest:false};
const r=(id,due,unit,endUnit,extra={})=>t(id,due,30,{unit,endUnit,material:'book',...extra});
const plans=[{id:'p',due:'2027-01-07',tasks:[r('done','2027-01-01',1,10,{done:true}),r('late','2027-01-02',11,20),r('future','2027-01-07',21,30),r('fixed','2027-01-07',31,40,{time:'09:00'}),t('repeat','2027-01-04',30,{repeat:'daily'}),t('outside','2027-01-09',30)]},{id:'other',tasks:[t('fixed-other','2027-01-04',30)]}];
const before=JSON.stringify(plans),out=replanSchedule(plans,opts);
assert.equal(JSON.stringify(plans),before);assert(out.feasible);assert.equal(out.count,2);
assert.equal(out.changes.find(x=>x.id==='late').day,'2027-01-05');assert.equal(out.changes.find(x=>x.id==='future').day,'2027-01-06');
assert(!smartSchedule(plans,{...opts,includeOverdue:true}).changes.some(x=>x.id==='late'));
const fail=replanSchedule(plans,{...opts,end:'2027-01-05'});assert(fail.feasible);assert.equal(fail.count,1);
const noSpace=replanSchedule(plans,{...opts,budget:30});assert(!noSpace.feasible);assert.equal(noSpace.changes.length,0);
const unknown=replanSchedule([{id:'p',tasks:[t('unknown','2027-01-01',0)]}],opts);assert(!unknown.feasible);
const anchor=replanSchedule([{id:'p',tasks:[r('first','2027-01-07',1,10,{time:'09:00'}),r('second','2027-01-02',11,20)]}],opts);
assert(anchor.feasible);assert.equal(anchor.changes[0].day,'2027-01-07');
const bad=replanSchedule([{id:'p',tasks:[r('second','2027-01-02',11,20),r('first','2027-01-03',1,10)]}],opts);assert(!bad.feasible);
const rest=replanSchedule([{id:'p',tasks:[t('late','2027-01-01',30)]}],{...opts,start:'2027-03-29',end:'2027-04-04',now:'2027-03-29',skipRest:true,cycle:{enabled:true,start:'2027-01-04'}});assert(!rest.feasible);
`,{assert});
"""
        subprocess.run(['node','-e',code],cwd=ROOT,check=True)
