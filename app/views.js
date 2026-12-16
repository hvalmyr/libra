const treeKey='libra-3.2-expanded';
let treeState=Object.create(null);try{const v=JSON.parse(localStorage.getItem(treeKey)||'{}');if(v&&typeof v==='object'&&!Array.isArray(v))for(const [k,x] of Object.entries(v))if(typeof x==='boolean')treeState[k]=x}catch(e){}
function rememberBranch(key,value){treeState[key]=value;try{localStorage.setItem(treeKey,JSON.stringify(treeState))}catch(e){}}
function branch(label,key,count,build,defaultOpen=false,iconName='folder'){
 const d=el('details','branch'),head=el('summary'),body=el('div','branch-body');d.dataset.branchKey=key;head.append(icon(iconName),el('span','branch-label',label));if(count!==null)head.append(el('span','branch-count',String(count)));d.append(head,body);let built=false;
 const populate=()=>{if(!built){built=true;build(body)}};
 d.open=((libraryModes.includes(mode)&&($('q').value.trim()||$('statusFilter').value||favoritesOnly||hasExtraFilters())||mode==='folders'&&$('q').value.trim())?true:(Object.hasOwn(treeState,key)?treeState[key]:defaultOpen));if(d.open)populate();
 d.addEventListener('toggle',()=>{if(d.open)populate()});
 // Only user clicks change saved state; automatic expansion during search is temporary.
 head.addEventListener('click',e=>{if(e.target.closest('.folder-actions'))return;rememberBranch(key,!d.open)});
 return d;
}
function treeNode(){return {dirs:new Map(),rows:[],count:0}}
function makeCatalogTree(rows){const root=treeNode();for(const r of rows){let n=root;n.count++;const parts=r.path.split('/');const groups=parts.slice(['books','courses'].includes(mode)?1:0,-1);for(const g of groups){if(!n.dirs.has(g))n.dirs.set(g,treeNode());n=n.dirs.get(g);n.count++}n.rows.push(r)}return root}
function showCatalogNode(out,n,key,search){for(const [name,child] of [...n.dirs].sort((a,b)=>a[0].localeCompare(b[0],undefined,{numeric:true}))){const path=key+'/'+name;out.append(branch(name,path,child.count,b=>showCatalogNode(b,child,path,search),search))}if(n.rows.length){const leaf=el('div','items'+(view==='grid'?' gridview':''));for(const r of n.rows)leaf.append(catalogRow(r));out.append(leaf)}}
function renderCatalogTree(out,rows){const search=!!$('q').value.trim()||!!$('statusFilter').value||favoritesOnly||hasExtraFilters();showCatalogNode(out,makeCatalogTree(rows),'catalog:'+mode+':'+category+':'+subject,search)}
function renderFileTree(out,path){out.className='tree';out.replaceChildren();const tokens=normalize($('q').value).trim().split(/\s+/).filter(Boolean),search=tokens.length>0,match=r=>tokens.every(t=>normalize(r.name).includes(t));const visible=new Map();function check(p){if(visible.has(p))return visible.get(p);const r=fileByPath.get(p);const v=(!search||!!r&&match(r))||(children.get(p)||[]).some(x=>check(x.path));visible.set(p,v);return v}
 const sorted=p=>[...(children.get(p)||[])].filter(r=>check(r.path)).sort((a,b)=>Number(b.folder)-Number(a.folder)||a.name.localeCompare(b.name,undefined,{numeric:true,sensitivity:'base'}));
 function addLevel(dest,p){const rows=sorted(p);if(!rows.length){dest.append(el('div','empty',search?'Ничего не найдено':'Папка пуста'));return}const leaf=el('div','items'+(view==='grid'?' gridview':''));for(const r of rows){if(r.folder){const rec=catalogByPath.get(r.path);const d=branch(r.name,'folder:'+r.path,r.count,b=>{if(rec)b.append(progressBar(rec));addLevel(b,r.path)},search);const tools=el('span','folder-actions');const action=(label,i,fn)=>{const x=btn(label,e=>{e.preventDefault();e.stopPropagation();fn()},'iconbtn',i);x.title=label;return x};tools.append(action('Перейти в папку','folderopen',()=>enterFolder(r.path)),action('Открыть в файловом менеджере','external',()=>openPath(r.path)));if(rec)tools.append(action('Подробности курса','more',()=>openDetail(rec)));d.firstElementChild.append(tools);dest.append(d)}else leaf.append(fileRow(r))}if(leaf.childElementCount)dest.append(leaf)}
 const all=children.get(path)||[],rows=sorted(path);$('count').textContent=search?`${rows.length} ветвей и файлов · поиск по подпапкам`:`${rows.length} объектов · ${rows.filter(r=>r.folder).length} папок`;addLevel(out,path)
}
function dashSection(out,title,count,build){
 const sec=el('details','dashsection'),h=el('summary','sectionhead'),body=el('div','dashbody'),key='libra-dashboard:'+title;
 let collapsed=false;try{collapsed=localStorage.getItem(key)==='closed'}catch{}sec.open=!collapsed;
 const arrow=el('span','dash-chevron');arrow.append(icon('down'));h.append(arrow,el('h2','',title));if(count!==null)h.append(el('span','meta',String(count)));
 sec.append(h,body);build(body);sec.addEventListener('toggle',()=>{try{localStorage.setItem(key,sec.open?'open':'closed')}catch{}});out.append(sec);return sec
}
function dashboardRow(r,active){const a=el('article','dashrow'),d=detail(r),info=el('div','info'),name=btn(r.title,()=>openMaterial(r),'textbutton name');a.dataset.materialId=r.id;info.append(name,el('div','meta',[r.kind==='Course'?'Курс':'Книга',r.author,d.nextAction].filter(Boolean).join(' · ')));info.append(progressBar(r));if(!active&&d.opened)info.append(el('div','meta',new Date(d.opened).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})));a.append(makeCover(r),info,cardActions(r));return clickableCard(a,()=>openMaterial(r))}
// Limit initial home sections without losing access to any material.
function dashboardPreview(host,rows,make,limit=5){
 let shown=0;const more=btn('Показать ещё',()=>append(), 'textbutton accent dashboard-more');
 function append(){const wasFocused=document.activeElement===more,end=Math.min(rows.length,shown+limit);let first=null;for(;shown<end;shown++){const node=make(rows[shown]);first??=node;host.insertBefore(node,more)}more.textContent='Показать ещё ('+(rows.length-shown)+')';more.setAttribute('aria-label',more.textContent);more.hidden=shown>=rows.length;if(wasFocused)first?.querySelector('button,a,input')?.focus({preventScroll:true})}
 host.append(more);append()
}
function savedReadingSession(){
 try{const x=JSON.parse(localStorage.getItem('libra-reader-session-persistent-v1')||'null');if(!x||!Array.isArray(x.paths)||x.paths.length>4||!x.paths.every(p=>typeof p==='string')||new Set(x.paths).size!==x.paths.length)return [];
 return x.paths.filter(p=>{const r=catalogByPath.get(p),f=fileByPath.get(p);return ((r&&r.kind!=='Course')||(f&&!f.folder))&&(/\.pdf$/i.test(p)||isEbook(p))})}catch{return []}
}
async function resumeReadingSession(){
 await saveQueue;if(saveBlocked){notice('Сначала сохрани несохранённые данные.');return}
 if(savedReadingSession().length)location.href='/workspace?resume=1';else notice('Нет доступных книг для восстановления.')
}
function emptyLibraryGuide(){
 const guide=el('section','empty-library-guide');guide.setAttribute('aria-label','Начало работы с библиотекой');
 guide.append(el('h2','','Добавь первые материалы'),el('p','','Скопируй книги в папку Books, а материалы курсов — в Courses. Затем нажми «Обновить каталог».'),el('p','meta','При необходимости можно также обновить каталог командой library --refresh.'));
 const actions=el('div','feature-toolbar'),refresh=btn(catalogRefreshBusy?'Обновляем каталог…':'Обновить каталог',refreshCatalog,'primary');refresh.dataset.catalogRefresh='';refresh.disabled=catalogRefreshBusy;actions.append(btn('Открыть Books в файловом менеджере',()=>openPath('Books')),refresh,btn('Настройки библиотеки',()=>$('settingsBtn').click(),'textbutton'),btn('Открыть папки',()=>setMode('folders'),'textbutton'));guide.append(actions);return guide
}
function renderDashboard(){$('heading').textContent='Главная';const books=data.filter(r=>r.kind!=='Course').length;$('summary').textContent=`${books} ${plural(books,['книга','книги','книг'])} · ${data.length-books} ${plural(data.length-books,['курс','курса','курсов'])}`;const out=$('items');out.className='dashboard';out.replaceChildren();if(!data.length)out.append(emptyLibraryGuide());const active=data.filter(r=>status(r)===statuses[1]).sort((a,b)=>(detail(a).targetDate||'9999').localeCompare(detail(b).targetDate||'9999')||(detail(b).opened||0)-(detail(a).opened||0));const activeIds=new Set(active.map(r=>r.id)),planned=data.filter(r=>!activeIds.has(r.id)&&status(r)!==statuses[2]&&(detail(r).nextAction||detail(r).targetDate));const excluded=new Set([...active,...planned].map(r=>r.id));dashSection(out,'Продолжить',active.length,s=>{const saved=savedReadingSession();if(saved.length)s.append(btn('Восстановить вкладки ('+saved.length+')',resumeReadingSession,'primary'));const lead=active.find(r=>r.kind!=='Course')||active[0];if(lead){const hero=el('div','dashboard-hero'),row=dashboardRow(lead,true);hero.append(el('p','meta','Текущий материал'),row,btn(lead.kind==='Course'?'Продолжить обучение':'Продолжить чтение',()=>openMaterial(lead),'primary dashboard-continue'));s.append(hero);dashboardPreview(s,active.filter(r=>r!==lead),r=>dashboardRow(r,true),3)}else if(!saved.length){s.append(el('p','empty','Открой книгу в библиотеке, чтобы начать чтение.'),btn('Открыть библиотеку',()=>setMode('all'),'textbutton accent'))}});const due=scheduleEntries(today(),true).filter(x=>x.deadline?!x.p.tasks.length||planPct(x.p)<100:!occurrenceDone(x.t,x.day));dashSection(out,'На сегодня',due.length,s=>{if(!due.length)s.append(el('p','empty','Нет занятий и просроченных задач.'));else dashboardPreview(s,due,scheduleRow);s.append(btn('Открыть календарь',()=>{plannerView='calendar';calendarDay=today();calendarMonth=calendarDay.slice(0,7);setMode('planner')},'textbutton accent'))});const plans=planList().filter(p=>!p.tasks.length||planPct(p)<100);dashSection(out,'Планы обучения',plans.length,s=>{dashboardPreview(s,plans,planCard);s.append(btn(plans.length?'Все планы':'+ Создать план',()=>plans.length?setMode('planner'):editPlan(null),'textbutton accent'))});if(planned.length)dashSection(out,'Запланировано',planned.length,s=>dashboardPreview(s,planned,r=>dashboardRow(r,false)));const learning=studyStatistics(planList(),prefs.studyMinutes||{},cycleShift(today(),-6),today()).total;dashSection(out,'Обучение · 7 дней',learning.done,s=>{s.append(el('p','meta','Выполнено '+learning.done+' из '+learning.planned+' · фактическое время: '+(learning.loggedDays?studyTime(learning.actual):'нет записей')),btn('Статистика обучения',()=>{plannerView='stats';setMode('planner')},'textbutton accent'))});const favorites=data.filter(fav).sort((a,b)=>a.title.localeCompare(b.title,'ru',{numeric:true}));dashSection(out,'Избранное',favorites.length,s=>{if(!favorites.length)s.append(el('p','empty','Добавь книги или курсы в избранное.'));else dashboardPreview(s,favorites,r=>dashboardRow(r,true))});const recent=data.filter(r=>detail(r).opened&&!excluded.has(r.id)).sort((a,b)=>detail(b).opened-detail(a).opened).slice(0,8);if(recent.length){const section=dashSection(out,'Недавно открытые',recent.length,s=>dashboardPreview(s,recent,r=>dashboardRow(r,false),4));const next=[...out.querySelectorAll('.dashsection')].find(x=>x.querySelector('h2')?.textContent==='Планы обучения');if(next)out.insertBefore(section,next)}}
let plannerView='calendar',calendarDay=today(),calendarMonth=calendarDay.slice(0,7);
let readingContext='',pendingReadingPlan='',overdueContext=false;
function canPlanReading(r){return !!r&&r.kind!=='Course'&&(isEbook(r.path)||/\.pdf$/i.test(r.path)&&Number.isInteger(Number(r.pages))&&Number(r.pages)>0&&Number(r.pages)<=100000)}
function startReadingPlan(r){
 if(!canPlanReading(r))return;
 readingContext=r.id;overdueContext=false;plannerView='smart';setMode('planner');
 if(!planList().length)editPlan(null,r.id)
}
function moveOverdueTask(p,t){
 if(t.done||scheduleRepeat(t)||!t.due||t.due>=today())return;
 editTask(p,t);$('taskDate').value=today();syncDateFields();
}
function planOverdue(p){readingContext='';overdueContext=true;selectedPlan=p.id;plannerView='smart';setMode('planner')}

function localDay(d){return [String(d.getFullYear()).padStart(4,'0'),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')}
function calendarDate(s){return new Date(s+'T12:00:00')}
// Civil-day arithmetic: DST and calendar-year boundaries never change week numbers.
const cycleDayMs=86400000;
function cycleMonday(day){return /^\d{4}-\d{2}-\d{2}$/.test(day)&&Number.isFinite(Date.parse(day))&&new Date(day).toISOString().slice(0,10)===day&&new Date(day).getUTCDay()===1}
function cycleShift(day,days){return new Date(Date.parse(day)+days*cycleDayMs).toISOString().slice(0,10)}
function cycleInfo(day,start){
 if(!cycleMonday(start)||day<start)return null;
 const n=Math.floor((Date.parse(day)-Date.parse(start))/(7*cycleDayMs)),year=Math.floor(n/52)+1,week=n%52+1,quarter=Math.floor((week-1)/13),within=(week-1)%13;
 return {year,week,rest:within===12,cycle:within===12?null:quarter*3+Math.floor(within/4)+1,cycleWeek:within===12?null:within%4+1,monday:cycleShift(start,n*7)};
}
function cycleWeekText(c){return c?String(c.week):'—'}
function cycleMonthAlternate(iso){return Number(iso.slice(5,7))%2===0}
function cycleMonthBoundary(iso){return iso.endsWith('-01')||cycleShift(iso,1).endsWith('-01')}
function cyclePeriod(info,anchor,mode){
 const yearStart=cycleShift(anchor,(info.year-1)*364),quarter=Math.floor((info.week-1)/13);
 const start=mode==='year'?yearStart:mode==='quarter'?cycleShift(yearStart,quarter*91):cycleShift(info.monday,info.rest?0:-(info.cycleWeek-1)*7);
 const weeks=mode==='year'?52:mode==='quarter'?13:info.rest?1:4;
 return {start,weeks,end:cycleShift(start,weeks*7-1),quarter,yearStart};
}
function cycleLabel(c){return c?'Год '+c.year+' · Неделя '+c.week+(c.rest?'':' · Цикл '+c.cycle):'До начала отсчёта'}
let cycleMode='cycle';
function renderCalendarSettings(){
 const host=$('calendarSettings');host.replaceChildren();
 const setting=prefs.cycleCalendar||{enabled:false,start:''};
 host.append(el('h3','','Календарь'));
 const modeSelect=el('select');modeSelect.setAttribute('aria-label','Система календаря');
 for(const [v,t] of [['ordinary','Обычный'],['cycle','52 недели · 12 циклов']]){const o=el('option','',t);o.value=v;modeSelect.append(o)}modeSelect.value=setting.enabled?'cycle':'ordinary';
 const form=el('form','cycle-date-form'),date=el('input');date.type='date';date.required=true;date.step='7';date.min='0001-01-01';date.dataset.monday='true';date.setAttribute('aria-label','Понедельник начала отсчёта');date.value=setting.start||cycleShift(today(),-((new Date(today()).getUTCDay()+6)%7));
 const apply=el('button','primary','Применить');apply.type='submit';form.append(date,apply);form.hidden=!setting.enabled;const feedback=errorLine();
 host.append(field('Система календаря',modeSelect),form,feedback);decorateDate(date);
 function commit(enabled,start){prefs.cycleCalendar={enabled,start};cycleMode='cycle';if(enabled&&calendarDay<start)calendarDay=start;calendarMonth=calendarDay.slice(0,7);save();render()}
 modeSelect.onchange=()=>{form.hidden=modeSelect.value!=='cycle';if(form.hidden){commit(false,prefs.cycleCalendar?.start||'');return}if(cycleMonday(date.value))commit(true,date.value)};
 form.onsubmit=e=>{e.preventDefault();if(!cycleMonday(date.value)){feedback.textContent='Выбери понедельник.';return}feedback.textContent='';commit(true,date.value)};
 date.oninput=()=>feedback.textContent=date.value&&!cycleMonday(date.value)?'Начало должно приходиться на понедельник.':'';
}
function cycleNavigate(day,mode=cycleMode){calendarDay=day;calendarMonth=day.slice(0,7);cycleMode=mode;render()}
function cycleControls(out,info){
 const bar=el('div','cycle-summary'),left=el('div','cycle-summary-left'),modes=el('div','cycle-modes');left.append(el('span','cycle-current','Год '+info.year),btn('Сегодня',()=>cycleNavigate(today(),cycleMode),'textbutton'));bar.append(left);
 modes.setAttribute('role','group');modes.setAttribute('aria-label','Вид календаря');
 for(const [mode,label] of [['cycle','Цикл'],['quarter','Квартал'],['year','Год']]){const b=btn(label,()=>{cycleMode=mode;render()},'cycle-mode');b.dataset.mode=mode;b.setAttribute('aria-pressed',String(cycleMode===mode));modes.append(b)}bar.append(modes);out.append(bar)
}
function cycleWeekProgress(monday){
 let total=0,done=0;
 for(let d=0;d<7;d++)for(const x of scheduleEntries(cycleShift(monday,d))){if(x.deadline)continue;total++;if(occurrenceDone(x.t,x.day))done++}
 return {total,done}
}
function renderCycleYear(out,info,period,setting){
 const map=el('div','cycle-year-map');map.setAttribute('aria-label','Недели года '+info.year);
 for(let q=0;q<4;q++){
  const group=el('div','cycle-quarter'),qStart=cycleShift(period.start,q*91),qButton=btn((q+1)+' кв.',()=>cycleNavigate(qStart,'quarter'),'cycle-quarter-link');qButton.setAttribute('aria-label','Квартал '+(q+1));group.append(qButton);
  for(let c=0;c<4;c++){
   const block=el('div','cycle-year-block'+(c===3?' rest-block':'')),first=q*13+c*4+1,begin=cycleShift(period.start,(first-1)*7);
   if(c<3){const circle=btn(String(q*3+c+1),()=>cycleNavigate(begin,'cycle'),'cycle-number');circle.setAttribute('aria-label','Цикл '+(q*3+c+1));block.append(circle)}
   else block.append(el('span','cycle-number-spacer'));
   const weeks=el('div','cycle-year-weeks');
   for(let w=0;w<(c===3?1:4);w++){
    const week=first+w,monday=cycleShift(begin,w*7),end=cycleShift(monday,6),p=cycleWeekProgress(monday),b=btn(String(week),()=>cycleNavigate(monday,'cycle'),'cycle-week'+(c===3?' rest':''));
    b.dataset.week=String(week);b.title='Неделя '+week+' · '+dueLabel(monday)+' — '+dueLabel(end)+(p.total?' · Выполнено '+p.done+' из '+p.total:' · Нет занятий');b.setAttribute('aria-label',b.title);b.setAttribute('aria-pressed',String(info.week===week));
    if(p.total){const track=el('span','cycle-progress'),fill=el('span','cycle-progress-fill');fill.style.width=(p.done/p.total*100)+'%';track.append(fill);b.append(track)}weeks.append(b)
   }block.append(weeks);group.append(block)
  }map.append(group)
 }out.append(map)
}
function scheduleEntries(day,overdue=false){
 const rows=[];
 for(const p of planList()){
  if(p.due===day||overdue&&p.due&&p.due<day&&(!p.tasks.length||planPct(p)<100))rows.push({p,day:p.due,deadline:true});
  for(const t of p.tasks){
   if(scheduleOccurs(t,day)&&(!scheduleRepeat(t)||!t.done||(t.completedDates||[]).includes(day)))rows.push({p,t,day});
   else if(overdue&&!scheduleRepeat(t)&&!t.done&&t.due&&t.due<day)rows.push({p,t,day:t.due});
  }
 }
 return rows.sort((a,b)=>a.day.localeCompare(b.day)||(a.t?.time||'99:99').localeCompare(b.t?.time||'99:99')||a.p.title.localeCompare(b.p.title));
}
function scheduleRow(x){
 const {p,t,day,deadline}=x,row=el('div','schedule-row');
 if(deadline){row.append(el('span','deadline-mark','◆'));const info=el('div','schedule-info');info.append(btn(p.title,()=>{selectedPlan=p.id;rememberBranch('plan:'+p.id,true);plannerView='plans';setMode('planner')},'textbutton name'),el('div','meta'+(day<today()?' overdue':''),'Срок завершения плана · '+dueLabel(day)));row.append(info);return row}
 const ch=el('input');ch.type='checkbox';ch.checked=occurrenceDone(t,day);ch.disabled=scheduleRepeat(t)&&t.done;ch.setAttribute('aria-label','Выполнить '+t.title+' '+day);ch.onchange=()=>toggleOccurrence(p,t,day,ch.checked);
 const info=el('div','schedule-info');const title=btn(t.title,()=>editTask(p,t),'textbutton name');info.append(title,el('div','meta'+(!ch.checked&&day<today()?' overdue':''),[p.title,t.time,t.minutes?t.minutes+' мин':'',day<today()?'Срок '+dueLabel(day):'',scheduleRepeat(t)?(t.repeat==='daily'?'Ежедневно':'Еженедельно'):''].filter(Boolean).join(' · ')));
 const rec=catalogById.get(t.material);if(rec)info.append(btn(rec.title+(taskLocation(t)?' · '+taskLocation(t):''),()=>openTaskMaterial(t),'task-link'));else if(t.material)info.append(el('div','meta','Материал не найден'));
 if(!ch.checked&&!scheduleRepeat(t)&&day<today()){const actions=el('div','plan-title-row');actions.append(btn('Перенести',()=>moveOverdueTask(p,t),'textbutton'),btn('Автопланирование',()=>planOverdue(p),'textbutton'));info.append(actions)}
 row.classList.toggle('done',ch.checked);row.append(ch,info);return row;
}
function calendarCell(iso,outside=false,rest=false){
 const entries=scheduleEntries(iso),open=entries.filter(x=>x.deadline||!occurrenceDone(x.t,iso)).length,d=calendarDate(iso);
 const cell=btn('',()=>{calendarDay=iso;calendarMonth=iso.slice(0,7);render()},'calendar-day');cell.dataset.day=iso;cell.classList.toggle('outside',outside);cell.classList.toggle('today',iso===today());cell.classList.toggle('cycle-rest-day',rest);cell.setAttribute('aria-pressed',String(iso===calendarDay));cell.setAttribute('aria-label',dueLabel(iso)+', занятий: '+entries.length+', осталось: '+open);
 cell.append(el('span','calendar-number',String(d.getDate())));if(entries.length){const dots=el('span','calendar-dots');for(const x of entries.slice(0,4))dots.append(el('span','calendar-dot'+(x.deadline?' deadline':occurrenceDone(x.t,iso)?' finished':'')));if(entries.length>4)dots.append(el('small','', '+'+(entries.length-4)));cell.append(dots)}return cell
}
function calendarToday(){calendarDay=today();calendarMonth=calendarDay.slice(0,7);render()}
function renderCycleCalendar(out,setting){
 if(calendarDay<setting.start)calendarDay=setting.start;
 const info=cycleInfo(calendarDay,setting.start),period=cyclePeriod(info,setting.start,cycleMode),{start,weeks,end,quarter}=period,head=el('div','calendar-head cycle-head');
 cycleControls(out,info);
 const noun=cycleMode==='year'?'год':cycleMode==='quarter'?'квартал':'цикл';
 const prev=btn('Предыдущий '+noun,()=>cycleNavigate(cycleShift(start,-1)),'iconbtn','left');prev.disabled=start===setting.start;
 const next=btn('Следующий '+noun,()=>cycleNavigate(cycleShift(end,1)),'iconbtn','right');
 const title=el('div','cycle-period');title.append(el('h2','calendar-month',cycleMode==='year'?'Год '+info.year:cycleMode==='quarter'?'Квартал '+(quarter+1)+' из 4':info.rest?'Неделя '+info.week:'Цикл '+info.cycle+' из 12'),el('span','meta',dueLabel(start)+' — '+dueLabel(end)));
 head.append(prev,title,next);out.append(head);
 if(cycleMode==='year'){renderCycleYear(out,info,period,setting);return}
 const quarterly=cycleMode==='quarter',grid=el('div','calendar-grid with-cycles cycle-period-grid'+(quarterly?' quarter-period-grid':''));
 if(quarterly)grid.append(el('div','calendar-weekday',''));
 grid.append(el('div','calendar-weekday','Нед.'));for(const d of ['Пн','Вт','Ср','Чт','Пт','Сб','Вс'])grid.append(el('div','calendar-weekday',d));
 for(let w=0;w<weeks;w++){
  const monday=cycleShift(start,w*7),ci=cycleInfo(monday,setting.start),row=w+2;
  if(quarterly&&w%4===0){
   const marker=ci.rest?el('span','quarter-cycle-marker'):btn(String(ci.cycle),()=>cycleNavigate(monday,'cycle'),'quarter-cycle-marker cycle-number');
   marker.style.gridColumn='1';marker.style.gridRow=row+' / span '+(ci.rest?1:4);if(!ci.rest)marker.setAttribute('aria-label','Цикл '+ci.cycle);grid.append(marker)
  }
  const label=el('div','calendar-cycle-label'+(ci.rest?' rest':''),cycleWeekText(ci));label.title=cycleLabel(ci);label.setAttribute('aria-label',cycleLabel(ci));if(quarterly){label.style.gridColumn='2';label.style.gridRow=String(row)}grid.append(label);
  for(let d=0;d<7;d++){
   const iso=cycleShift(monday,d),cell=calendarCell(iso,false,ci.rest);cell.classList.toggle('month-alternate',cycleMonthAlternate(iso));if(cycleMonthBoundary(iso))cell.querySelector('.calendar-number').textContent=calendarDate(iso).toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
   if(quarterly){cell.style.gridColumn=String(d+3);cell.style.gridRow=String(row);if(w>0&&w%4===0)cell.classList.add('quarter-group-start')}grid.append(cell)
  }
 }out.append(grid)
}
function renderCalendar(out){
 const setting=prefs.cycleCalendar;
 if(setting?.enabled&&cycleMonday(setting.start)){renderCycleCalendar(out,setting);if(cycleMode==='year')return}
 else{
 const month=calendarDate(calendarMonth+'-01'),head=el('div','calendar-head');
 const prev=btn('Предыдущий месяц',()=>shift(-1),'iconbtn','left'),next=btn('Следующий месяц',()=>shift(1),'iconbtn','right');
 function shift(delta){const d=new Date(month.getFullYear(),month.getMonth()+delta,1,12);calendarMonth=localDay(d).slice(0,7);calendarDay=calendarMonth+'-01';render()}
 head.append(prev,el('h2','calendar-month',month.toLocaleDateString('ru-RU',{month:'long',year:'numeric'})),next,btn('Сегодня',calendarToday,'textbutton'));out.append(head);
 const grid=el('div','calendar-grid');for(const day of ['Пн','Вт','Ср','Чт','Пт','Сб','Вс'])grid.append(el('div','calendar-weekday',day));
 const first=new Date(month);first.setDate(1-(first.getDay()+6)%7);
 const last=new Date(month.getFullYear(),month.getMonth()+1,0,12),weeks=Math.ceil(((month.getDay()+6)%7+last.getDate())/7);
 for(let i=0;i<weeks*7;i++){const d=new Date(first);d.setDate(first.getDate()+i);grid.append(calendarCell(localDay(d),d.getMonth()!==month.getMonth()))}
 out.append(grid);
 }
 const dayHead=el('div','schedule-day-head');dayHead.append(el('h2','',calendarDate(calendarDay).toLocaleDateString('ru-RU',{weekday:'long',day:'numeric',month:'long'})));
 const add=btn('+ Занятие',()=>{const p=planList().find(p=>p.id===planSelect.value);if(!p)return;editTask(p,null);$('taskDate').value=calendarDay;syncDateFields()},'primary');
 const planSelect=el('select');planSelect.setAttribute('aria-label','План для нового занятия');for(const p of planList()){const o=el('option','',p.title);o.value=p.id;planSelect.append(o)}if(selectedPlan)planSelect.value=selectedPlan;if(!planSelect.value&&planList().length)planSelect.value=planList()[0].id;
 if(planList().length)dayHead.append(planSelect,add);else dayHead.append(btn('+ План',()=>editPlan(null),'primary'));out.append(dayHead);
 const entries=scheduleEntries(calendarDay);const list=el('div','schedule-agenda');if(!entries.length)list.append(el('p','empty','На этот день ничего не запланировано.'));else entries.forEach(x=>list.append(scheduleRow(x)));out.append(list);
 const active=entries.filter(x=>!x.deadline);const minutes=active.reduce((n,x)=>n+(x.t.minutes||0),0),done=active.filter(x=>occurrenceDone(x.t,x.day)).length;if(active.length)out.append(el('div','meta',done+' из '+active.length+' выполнено'+(minutes?' · '+minutes+' мин запланировано':'')));
 const overdue=scheduleEntries(today(),true).filter(x=>x.day<today()&&(x.deadline||!scheduleRepeat(x.t)&&!x.t.done));if(overdue.length)dashSection(out,'Просрочено',overdue.length,body=>overdue.forEach(x=>body.append(scheduleRow(x))));
 const undated=planList().flatMap(p=>p.tasks.filter(t=>!t.done&&!t.due).map(t=>({p,t,day:today()})));if(undated.length)dashSection(out,'Без даты',undated.length,body=>undated.forEach(x=>body.append(scheduleRow(x))));
}
function smartSchedule(plans, options){
 const {planId,start,end,days,budget,skipRest,includeOverdue,cycle,now}=options;
 const dateOk=d=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
 const step=86400000;
 if(![start,end,now].every(dateOk)||start<now||end<start||(Date.parse(end)-Date.parse(start))/step>=364||!Array.isArray(days)||!days.length||days.some(d=>!Number.isInteger(d)||d<0||d>6)||!Number.isInteger(budget)||budget<1||budget>1440)throw Error('Проверь период, дни и дневной лимит (1–1440 мин, максимум 364 дня).');
 const plan=plans.find(p=>p.id===planId);if(!plan)throw Error('План не найден.');
 const limit=plan.due&&plan.due<end?plan.due:end;
 const repeat=t=>t.repeat==='daily'||t.repeat==='weekly';
 const eligible=t=>!t.done&&!repeat(t)&&!t.time&&(!t.due||includeOverdue&&t.due<now);
 const movable=options.capacityOnly?[]:plan.tasks.filter(eligible), slots=[], changes=[], unplaced=[];
 const occurs=(t,d)=>!!t.due&&t.due<=d&&(!t.until||d<=t.until)&&(!repeat(t)?t.due===d:t.repeat==='daily'||(Date.parse(d)-Date.parse(t.due))/step%7===0);
 let blocked=0,existingOverload=0,restExcluded=0;
 for(let ms=Date.parse(start);ms<=Date.parse(limit);ms+=step){
  const date=new Date(ms),day=date.toISOString().slice(0,10);
  if(!days.includes(date.getUTCDay()))continue;
  if(skipRest&&cycle?.enabled&&dateOk(cycle.start)&&day>=cycle.start&&Math.floor((ms-Date.parse(cycle.start))/(7*step))%13===12){restExcluded++;continue}
  let used=0,unknown=false;
  for(const p of plans)for(const t of p.tasks){
   if(!occurs(t,day)||repeat(t)&&t.done&&!(t.completedDates||[]).includes(day))continue;
   if(!Number.isInteger(t.minutes)||t.minutes<=0){unknown=true;continue}
   used+=t.minutes;
  }
  if(unknown){blocked++;continue}
  if(used>budget)existingOverload++;
  slots.push({day,used,initial:used});
 }
 for(const t of movable){
  if(!Number.isInteger(t.minutes)||t.minutes<=0){unplaced.push({id:t.id,title:t.title,reason:'Не указана длительность'});continue}
  const slot=slots.filter(s=>s.used+t.minutes<=budget).sort((a,b)=>a.used-b.used||a.day.localeCompare(b.day))[0];
  if(!slot){unplaced.push({id:t.id,title:t.title,reason:limit<start?'Срок плана истёк':'Недостаточно свободного времени'});continue}
  slot.used+=t.minutes;changes.push({id:t.id,title:t.title,from:t.due||'',day:slot.day,minutes:t.minutes});
 }
 return {changes,unplaced,slots,blocked,existingOverload,restExcluded,limit};
}

function readingSchedule(plans,options,book){
 const {first,last,pagesPerHour,sessionMinutes,material,maxPages}=book;
 if(![first,last,pagesPerHour,sessionMinutes,maxPages].every(Number.isInteger)||first<1||last<first||last>maxPages||maxPages>100000||pagesPerHour<1||pagesPerHour>600||sessionMinutes<1||sessionMinutes>1440||typeof material!=='string'||!material)throw Error('Проверь диапазон страниц, скорость чтения и длительность занятия.');
 const plan=plans.find(p=>p.id===options.planId);
 if(!plan)throw Error('План не найден.');
 if(plan.tasks.some(t=>t.material===material&&Number.isInteger(t.endUnit)&&Number.isInteger(t.unit)&&t.unit<=last&&t.endUnit>=first))throw Error('В этом плане уже есть занятие с пересекающимся диапазоном страниц.');
 const capacity=smartSchedule(plans,{...options,capacityOnly:true});
 const maxTasks=Math.min(300-plan.tasks.length,3000-plans.reduce((n,p)=>n+p.tasks.length,0));
 let next=first;const sessions=[];
 outer:for(const slot of capacity.slots){
  let free=Math.max(0,options.budget-slot.initial);
  while(next<=last&&sessions.length<maxTasks){
   const count=Math.min(last-next+1,Math.floor(Math.min(free,sessionMinutes)*pagesPerHour/60));
   if(count<1)break;
   const minutes=Math.ceil(count*60/pagesPerHour);
   sessions.push({day:slot.day,first:next,last:next+count-1,minutes});
   free-=minutes;next+=count;
  }
  if(next>last||sessions.length>=maxTasks)break outer;
 }
 return {...capacity,sessions,remaining:Math.max(0,last-next+1),total:last-first+1};
}

// EPUB/FB2 tasks use the existing zero-based chapter location, not PDF page ranges.
function chapterSchedule(plans,options,book){
 const {first,last,chapters,minutes,material}=book;
 if(![first,last,chapters,minutes].every(Number.isInteger)||first<1||last<first||last>chapters||chapters>100001||minutes<1||minutes>1440||typeof material!=='string'||!material)throw Error('Проверь диапазон разделов и длительность.');
 const plan=plans.find(p=>p.id===options.planId);if(!plan)throw Error('План не найден.');
 if(plan.tasks.some(t=>t.material===material&&Number.isInteger(t.unit)&&t.unit>=first-1&&t.unit<=last-1))throw Error('В этом плане уже есть занятие для выбранного раздела.');
 const capacity=smartSchedule(plans,{...options,capacityOnly:true}),maxTasks=Math.min(300-plan.tasks.length,3000-plans.reduce((n,p)=>n+p.tasks.length,0));
 let next=first;const sessions=[];
 for(const slot of capacity.slots){
  let free=Math.max(0,options.budget-slot.initial);
  while(next<=last&&sessions.length<maxTasks&&free>=minutes){sessions.push({day:slot.day,first:next,last:next,minutes});free-=minutes;next++}
  if(next>last||sessions.length>=maxTasks)break
 }
 return {...capacity,sessions,remaining:Math.max(0,last-next+1),total:last-first+1};
}
function renderReadingPlanner(host,common){
 const books=data.filter(canPlanReading).sort((a,b)=>a.title.localeCompare(b.title,'ru'));
 if(!books.length){host.append(el('p','empty','Нет EPUB, FB2 или PDF с известным количеством страниц.'));return}
 const search=el('input');search.type='search';search.placeholder='Название или автор';
 const material=el('select');material.setAttribute('aria-label','Книга');
 const first=el('input'),last=el('input'),speed=el('input'),session=el('input');
 for(const [input,min,max,value] of [[first,1,100000,1],[last,1,100000,1],[speed,1,600,20],[session,1,1440,60]]){input.type='number';input.min=String(min);input.max=String(max);input.step='1';input.value=String(value)}
 const reset=()=>common.preview.replaceChildren();
 const fields=el('div','planner-form'),range=el('div','schedule-fields'),firstField=field('Первая страница PDF',first),lastField=field('Последняя страница PDF',last),speedField=field('Страниц в час',speed),sessionField=field('Макс. минут за занятие',session),feedback=errorLine();
 fields.append(field('Найти книгу',search),field('Книга',material));range.append(firstField,lastField,speedField,sessionField);fields.append(range);host.append(fields,feedback,el('p','meta','Диапазон распределяется последовательно по доступным дням с учётом всех планов. Если весь диапазон не помещается, расписание не применяется.'));
 let generation=0,loaded=null,priorType=null;
 const calculate=btn('Рассчитать чтение',()=>{
  const preview=common.preview;preview.replaceChildren();const r=catalogById.get(material.value);
  if(!loaded||!r||loaded.id!==r.id){preview.append(el('p','meta','Выбери книгу и дождись загрузки разделов.'));return}
  const ebook=loaded.ebook,options=common.options(),book={material:r.id,first:Number(first.value),last:Number(last.value),maxPages:loaded.count,chapters:loaded.count,pagesPerHour:Number(speed.value),sessionMinutes:Number(session.value),minutes:Number(session.value)};
  const snapshot=JSON.stringify([planList(),prefs.cycleCalendar]);let result;
  try{result=ebook?chapterSchedule(planList(),options,book):readingSchedule(planList(),options,book)}catch(e){preview.append(el('p','meta',e.message));return}
  const label=s=>ebook?'Раздел '+s.first+(loaded.titles[s.first-1]?' · '+loaded.titles[s.first-1]:''):'Стр. '+s.first+(s.last!==s.first?'–'+s.last:'');
  const minutes=result.sessions.reduce((n,s)=>n+s.minutes,0),units=ebook?' разделов':' стр.';
  preview.append(el('h2','','Предварительное расписание'),el('p','meta',(result.total-result.remaining)+' из '+result.total+units+' · '+result.sessions.length+' занятий · '+minutes+' мин'));
  if(result.blocked||result.restExcluded||result.existingOverload)preview.append(el('p','meta','Дни с неизвестной длительностью: '+result.blocked+' · дни отдыха: '+result.restExcluded+' · перегруженные дни: '+result.existingOverload));
  for(const s of result.sessions){const row=el('div','schedule-row'),info=el('div','schedule-info');info.append(el('div','task-name',label(s)),el('div','meta',dueLabel(s.day)+' · '+s.minutes+' мин'));row.append(info);preview.append(row)}
  if(result.remaining){preview.append(el('p','meta','Не помещается '+result.remaining+units+'. Измени период, длительность, лимит или диапазон. Задачи не созданы.'));return}
  if(!result.sessions.length)return;
  const apply=btn('Создать '+result.sessions.length+' занятий',async()=>{
   if(!apply.isConnected||saveBlocked||snapshot!==JSON.stringify([planList(),prefs.cycleCalendar])||options.now!==today()){notice('Данные изменились. Рассчитай расписание заново.');return}
   apply.disabled=true;const p=planList().find(x=>x.id===options.planId);
   for(const s of result.sessions)p.tasks.push({id:newId(),title:('Читать: '+r.title+' · '+label(s)).slice(0,300),material:r.id,unit:ebook?s.first-1:s.first,...(ebook?{}:{endUnit:s.last}),lesson:'',due:s.day,done:false,repeat:'none',until:'',time:'',minutes:s.minutes,completedDates:[]});
   await save();if(!saveBlocked){notice('Занятия сохранены.');readingContext='';plannerView='calendar';calendarDay=result.sessions[0].day;calendarMonth=calendarDay.slice(0,7);if(mode==='planner')render()}else preview.append(el('p','meta','Не сохранено на диск. Экспортируй несохранённые данные и перезагрузи страницу.'));
  },'primary');preview.append(apply);
 },'primary');host.append(calculate);
 function resetBook(){
  const run=++generation,r=catalogById.get(material.value),ebook=!!r&&isEbook(r.path);loaded=null;calculate.disabled=true;reset();
  firstField.firstElementChild.textContent=ebook?'Первый раздел (с 1)':'Первая страница PDF';lastField.firstElementChild.textContent=ebook?'Последний раздел':'Последняя страница PDF';sessionField.firstElementChild.textContent=ebook?'Минут на один раздел':'Макс. минут за занятие';speedField.hidden=ebook;
  if(priorType!==ebook){session.value=ebook?'30':'60';priorType=ebook}
  first.value='';last.value='';first.disabled=last.disabled=true;feedback.textContent='';
  if(!r)return;
  function ready(count,start,titles=[]){if(run!==generation||!Number.isInteger(count)||count<1||count>100001)return;loaded={id:r.id,ebook,count,titles};first.max=last.max=String(count);first.value=String(Math.min(count,Math.max(1,start)));last.value=String(count);first.disabled=last.disabled=calculate.disabled=false;feedback.textContent=ebook?'Разделов: '+count+'. Длительность каждого задаётся вручную.':'Начальная страница взята из сохранённой позиции (можно изменить).'}
  if(!ebook){ready(Number(r.pages),Number(r.readerPage??detail(r).page??1)||1);return}
  feedback.textContent='Загружаем разделы…';
  fetch('/ebook/state?path='+encodeURIComponent(r.path)).then(async response=>{if(!response.ok)throw Error('Не удалось получить структуру книги.');return response.json()}).then(info=>{
   if(run!==generation||!host.isConnected)return;if(!Array.isArray(info.chapters)||!info.chapters.length||info.chapters.length>100001)throw Error('Нет доступных разделов.');ready(info.chapters.length,(info.position?.chapter??0)+1,info.chapters.map(c=>String(c.title||'')))
  }).catch(e=>{if(run===generation&&host.isConnected)feedback.textContent=e.message})
 }
 function filterBooks(preferred=''){const prev=material.value,q=normalize(search.value.trim());material.replaceChildren();for(const r of books.filter(r=>normalize([r.title,r.author].join(' ')).includes(q))){const o=el('option','',r.title);o.value=r.id;material.append(o)}if([...material.options].some(o=>o.value===(preferred||prev)))material.value=preferred||prev;if(prev!==material.value||!loaded)resetBook()}
 search.oninput=()=>filterBooks();material.onchange=resetBook;filterBooks(readingContext);
 for(const input of [first,last,speed,session])input.oninput=reset;
}


function renderSmartPlanner(out){
 const plans=planList();
 if(!plans.length){out.append(el('div','empty','Создай план и добавь этапы с длительностью.'),btn('Создать план',()=>editPlan(null,readingContext),'primary'));return}
 const form=el('div','plan-work'),controls=el('div','schedule-fields'),preview=el('div','schedule-agenda'),modeSelect=el('select'),modeHost=el('div');
 for(const [v,label] of [['tasks','Существующие этапы'],['reading','Чтение книг (PDF / EPUB / FB2)']]){const o=el('option','',label);o.value=v;modeSelect.append(o)}
 const select=el('select');select.setAttribute('aria-label','План для автопланирования');
 for(const p of plans){const option=el('option','',p.title);option.value=p.id;select.append(option)}
 select.value=currentPlan()?.id||plans[0].id;
 const start=el('input');start.type='date';start.value=today();start.min=today();
 const end=el('input');end.type='date';end.value=cycleShift(today(),27);
 const budget=el('input');budget.type='number';budget.min='1';budget.max='1440';budget.value='90';
 const weekdays=el('div','plan-title-row'),checks=[];
 for(const [index,name] of ['Пн','Вт','Ср','Чт','Пт','Сб','Вс'].entries()){const c=el('input');c.type='checkbox';c.checked=index<5;checks.push({c,day:(index+1)%7});const label=el('label');label.append(c,document.createTextNode(' '+name));weekdays.append(label)}
 const overdue=el('input');overdue.type='checkbox';overdue.checked=overdueContext;
 const rest=el('input');rest.type='checkbox';rest.checked=!!prefs.cycleCalendar?.enabled;rest.disabled=!prefs.cycleCalendar?.enabled;
 const labelCheck=(c,name)=>{const label=el('label');label.append(c,document.createTextNode(' '+name));return label};
 const reset=()=>preview.replaceChildren();
 function resetEnd(){const p=plans.find(x=>x.id===select.value),fallback=cycleShift(today(),27);end.value=p?.due&&p.due>=today()&&p.due<fallback?p.due:fallback;reset()}
 select.onchange=resetEnd;resetEnd();
 for(const input of [start,end,budget,...checks.map(x=>x.c),overdue,rest]){input.addEventListener('change',reset);input.addEventListener('input',reset)}
 controls.append(field('План',select),field('Начало',start),field('До',end),field('Минут в день',budget));
 const flags=el('div','plan-title-row');const overdueLabel=labelCheck(overdue,'Перенести просроченные этапы');flags.append(overdueLabel,labelCheck(rest,'Не планировать в недели отдыха'));
 const optionsFor=()=>({planId:select.value,start:start.value,end:end.value,now:today(),budget:Number(budget.value),days:checks.filter(x=>x.c.checked).map(x=>x.day),includeOverdue:overdue.checked,skipRest:rest.checked,cycle:prefs.cycleCalendar});
 form.append(el('h2','','Автопланирование'),field('Режим',modeSelect),el('p','meta','Существующие занятия всех планов занимают дневной бюджет. Дни с неизвестной длительностью существующих занятий пропускаются.'),controls,weekdays,flags,modeHost);
 const calculate=btn('Рассчитать расписание',()=>{
  preview.replaceChildren();
  const options=optionsFor();
  const snapshot=JSON.stringify([planList(),prefs.cycleCalendar]);
  let result;try{result=smartSchedule(planList(),options)}catch(e){preview.append(el('p','meta',e.message));return}
  preview.append(el('h2','','Предварительное расписание'),el('p','meta',result.changes.length+' размещено · '+result.unplaced.length+' без даты · срок '+dueLabel(result.limit)));
  if(result.blocked||result.existingOverload||result.restExcluded)preview.append(el('p','meta','Пропущено дней с неизвестной длительностью: '+result.blocked+' · перегруженных дней: '+result.existingOverload+' · дней отдыха: '+result.restExcluded));
  const rows=[...result.changes].sort((a,b)=>a.day.localeCompare(b.day));
  for(const item of rows){const row=el('div','schedule-row'),info=el('div','schedule-info');info.append(el('div','task-name',item.title),el('div','meta',(item.from?dueLabel(item.from)+' → ':'')+dueLabel(item.day)+' · '+item.minutes+' мин'));row.append(info);preview.append(row)}
  for(const item of result.unplaced){const row=el('div','schedule-row'),info=el('div','schedule-info');info.append(el('div','task-name',item.title),el('div','meta',item.reason));row.append(info);preview.append(row)}
  if(!rows.length){preview.append(el('p','empty','Нет изменений для применения.'));return}
  const apply=btn(result.unplaced.length?'Применить только размещённые ('+rows.length+')':'Применить расписание',async()=>{
   if(saveBlocked||snapshot!==JSON.stringify([planList(),prefs.cycleCalendar])||options.now!==today()){notice('Данные изменились или сохранение недоступно. Рассчитай расписание заново.');return}
   apply.disabled=true;
   const p=planList().find(x=>x.id===options.planId);
   for(const change of rows)p.tasks.find(x=>x.id===change.id).due=change.day;
   await save();if(!saveBlocked){notice('Расписание сохранено.');readingContext='';plannerView='calendar';calendarDay=rows[0].day;calendarMonth=calendarDay.slice(0,7);render()}
   else preview.append(el('p','meta','Расписание не сохранено на диск. Экспортируй несохранённые данные и перезагрузи страницу.'));
  },'primary');preview.append(apply);
 },'primary');
 function renderMode(){reset();modeHost.replaceChildren();overdueLabel.hidden=modeSelect.value==='reading';if(modeSelect.value==='reading')renderReadingPlanner(modeHost,{options:optionsFor,preview});else modeHost.append(el('p','meta','Распределяет незавершённые этапы без даты и времени. Порядок и зависимости этапов не учитываются.'),calculate)}
 modeSelect.value=readingContext?'reading':'tasks';modeSelect.onchange=()=>{if(modeSelect.value!=='reading')readingContext='';renderMode()};renderMode();overdueContext=false;form.append(preview);out.append(form);syncDateFields()
}

// Statistics use calendar occurrences, not completion timestamps or inferred duration.
function studyStatistics(plans,log,start,end){
 const step=86400000,valid=d=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
 if(!valid(start)||!valid(end)||end<start||(Date.parse(end)-Date.parse(start))/step>=366)throw Error('Период до 366 дней');
 const days=[],byPlan=new Map(plans.map(p=>[p.id,{id:p.id,title:p.title,planned:0,done:0,plannedMinutes:0,doneMinutes:0,unknown:0}]));
 const total={planned:0,done:0,plannedMinutes:0,doneMinutes:0,actual:0,loggedDays:0,unknown:0,pages:0,undatedDone:0};
 for(const p of plans)for(const t of p.tasks)if(t.done&&!t.due&&t.repeat!=='daily'&&t.repeat!=='weekly')total.undatedDone++;
 // Expand bounded dates once, using civil days; a closed recurrence counts only explicit checkmarks.
 for(let ms=Date.parse(start);ms<=Date.parse(end);ms+=step){
  const day=new Date(ms).toISOString().slice(0,10),actual=Number.isInteger(log[day])&&log[day]>0?log[day]:0;
  const row={day,planned:0,done:0,plannedMinutes:0,doneMinutes:0,actual,unknown:0};
  if(actual){total.actual+=actual;total.loggedDays++}
  for(const p of plans)for(const t of p.tasks){
   const repeat=t.repeat==='daily'||t.repeat==='weekly',marked=repeat&&(t.completedDates||[]).includes(day);
   if(!t.due||t.due>day||t.until&&day>t.until||(!repeat?t.due!==day:t.repeat==='weekly'&&(ms-Date.parse(t.due))/step%7!==0)||repeat&&t.done&&!marked)continue;
   const done=repeat?marked:t.done===true,minutes=Number.isInteger(t.minutes)&&t.minutes>0?t.minutes:0,group=byPlan.get(p.id);
   for(const target of [row,group,total]){target.planned++;target.plannedMinutes+=minutes;if(!minutes)target.unknown++;if(done){target.done++;target.doneMinutes+=minutes}}
   if(done&&!repeat&&Number.isInteger(t.unit)&&Number.isInteger(t.endUnit)&&t.unit>=1&&t.endUnit>=t.unit)total.pages+=t.endUnit-t.unit+1;
  }
  days.push(row)
 }
 return {total,days,plans:[...byPlan.values()]};
}
let statsPeriod='28',statsDay=today();
function studyPeriod(key,now,cycle){
 if((key==='cycle'||key==='cycle-year')&&cycle?.enabled){
  const info=cycleInfo(now,cycle.start);
  if(info){const period=cyclePeriod(info,cycle.start,key==='cycle'?'cycle':'year');return {start:period.start,end:now}}
 }
 const count=['7','28','90','365'].includes(key)?Number(key):28;
 return {start:cycleShift(now,-count+1),end:now}
}
function studyTime(n){return n>=60?Math.floor(n/60)+' ч'+(n%60?' '+n%60+' мин':''):n+' мин'}
function renderStudyStats(out){
 const now=today(),setting=prefs.cycleCalendar,periods=[['7','7 дней'],['28','28 дней'],['90','90 дней'],['365','365 дней']];
 if(setting?.enabled&&cycleInfo(now,setting.start))periods.push(['cycle','Текущий цикл / отдых'],['cycle-year','Текущий 52-недельный год']);
 if(!periods.some(([key])=>key===statsPeriod))statsPeriod='28';
 const {start,end}=studyPeriod(statsPeriod,now,setting),log=prefs.studyMinutes||{},report=studyStatistics(planList(),log,start,end),t=report.total;
 const wrap=el('section','study-stats'),top=el('div','plan-title-row'),period=selectField('Период статистики',periods,statsPeriod);
 period.onchange=()=>{statsPeriod=period.value;render()};
 top.append(el('h2','','Статистика обучения'),period);wrap.append(top,el('p','meta',dueLabel(start)+' — '+dueLabel(end)));
 const metrics=el('div','study-metrics');
 for(const [label,value,detail] of [
  ['Фактическое время',t.loggedDays?studyTime(t.actual):'—',t.loggedDays?'Дней с записью: '+t.loggedDays:'Нет записей времени'],
  ['Выполнено по расписанию',t.done+' / '+t.planned,t.planned?Math.round(t.done/t.planned*100)+'% отмечено':'Нет занятий в периоде'],
  ['Запланированное время',studyTime(t.plannedMinutes),t.unknown?'Без длительности: '+t.unknown+' занятий':'Только известная длительность'],
  ['Объём выполненных этапов',studyTime(t.doneMinutes),'Плановая длительность, не фактическая'],
  ['Страницы в выполненных заданиях',String(t.pages),'Диапазоны из плана чтения PDF'],
  ['Без даты · выполнено',String(t.undatedDone),'За всё время, вне периода']
 ]){const card=el('div','study-metric');card.append(el('div','meta',label),el('strong','study-number',value),el('div','meta',detail));metrics.append(card)}
 wrap.append(metrics);
 const editor=el('section','study-log-editor'),form=el('form','study-log-form'),day=el('input'),minutes=el('input'),msg=errorLine();
 day.type='date';day.required=true;day.max=now;day.value=statsDay<=now?statsDay:now;
 minutes.type='number';minutes.min='1';minutes.max='1440';minutes.step='1';minutes.required=true;minutes.setAttribute('aria-label','Фактические минуты');
 const submit=el('button','primary','Сохранить время');submit.type='submit';
 const remove=btn('Удалить запись',()=>{if(!log[day.value])return;if(!confirm('Удалить запись времени за '+dueLabel(day.value)+'?'))return;statsDay=day.value;delete prefs.studyMinutes[statsDay];save();render()},'textbutton');
 function fill(){statsDay=day.value;minutes.value=log[day.value]||'';remove.disabled=!log[day.value]}
 day.onchange=fill;day.oninput=fill;fill();
 form.append(field('Дата',day),field('Всего минут обучения за день',minutes),submit,remove);
 form.onsubmit=e=>{e.preventDefault();const n=Number(minutes.value);if(!day.value||day.value>now||!Number.isInteger(n)||n<1||n>1440){msg.textContent='Укажи дату не позже сегодня и 1–1440 минут.';return}const next={...log,[day.value]:n};if(!validStudyMinutes(next)){msg.textContent='Некорректная запись или достигнут лимит истории.';return}prefs.studyMinutes=next;statsDay=day.value;save();render()};
 editor.append(el('h3','','Записать время обучения'),el('p','meta','Укажи суммарное фактическое время за день. Сохранение заменяет запись этой даты, а не прибавляет минуты.'),form,msg);wrap.append(editor);
 const chart=el('section','study-chart'),bins=[],stride=report.days.length>100?14:report.days.length>31?7:1;
 for(let i=0;i<report.days.length;i+=stride){const a=report.days.slice(i,i+stride);bins.push({start:a[0].day,end:a.at(-1).day,actual:a.reduce((n,x)=>n+x.actual,0),planned:a.reduce((n,x)=>n+x.plannedMinutes,0),done:a.reduce((n,x)=>n+x.doneMinutes,0)})}
 chart.append(el('h3','','Нагрузка по '+(stride===1?'дням':stride===7?'7 дням':'14 дням')),el('p','meta','Фактическое время — только твои записи. Пустая запись не означает, что ты не учился.'));
 const legend=el('div','study-legend');for(const [kind,label] of [['planned','План'],['done','Отмечено (по плану)'],['actual','Записано фактически']]){const item=el('span');item.append(el('i','study-key '+kind),document.createTextNode(label));legend.append(item)}chart.append(legend);
 const max=Math.max(1,...bins.flatMap(b=>[b.actual,b.planned,b.done])),bars=el('div','study-bars');
 for(const b of bins){const row=el('div','study-bar-row'),label=b.start.slice(5).split('-').reverse().join('.')+(stride>1?'–'+b.end.slice(5).split('-').reverse().join('.'):'');row.append(el('span','study-bar-day',label));
  const graph=el('div','study-bar-stack');for(const kind of ['planned','done','actual']){const track=el('div','study-track'),fill=el('span','study-fill '+kind);fill.style.width=(100*b[kind]/max)+'%';track.append(fill);graph.append(track)}
  const nums=el('span','meta study-bar-values',b.planned+' / '+b.done+' / '+b.actual+' мин');row.setAttribute('aria-label',label+': план '+b.planned+', отмечено '+b.done+', записано '+b.actual+' минут');row.append(graph,nums);bars.append(row)
 }chart.append(bars);wrap.append(chart);
 const breakdown=el('section','study-chart');breakdown.append(el('h3','','По учебным планам'));
 for(const p of report.plans.filter(p=>p.planned).sort((a,b)=>b.doneMinutes-a.doneMinutes||a.title.localeCompare(b.title))){const row=el('div','study-plan-row'),name=el('div');name.append(el('strong','',p.title),el('div','meta',p.done+' из '+p.planned+' · '+studyTime(p.doneMinutes)+' из '+studyTime(p.plannedMinutes)+(p.unknown?' · без времени: '+p.unknown:'')));const bar=el('div','progressline'),fill=el('span');fill.style.width=(100*p.done/p.planned)+'%';bar.append(fill);row.append(name,bar);breakdown.append(row)}
 if(!report.plans.some(p=>p.planned))breakdown.append(el('p','empty','Нет запланированных занятий за этот период.'));
 breakdown.append(el('p','meta','Выполненные занятия относятся к датам расписания, а не к моменту отметки. Закрытие повторяющейся серии не создаёт фиктивную историю; учитываются только отмеченные даты. Изменения расписания меняют отчёт. Фактическое время хранится отдельно, по дням.'));
 wrap.append(breakdown);out.append(wrap);decorateDate(day)
}

const plannerUiKey='libra-planner-ui-v1';
function rememberPlannerUi(){
 try{sessionStorage.setItem(plannerUiKey,JSON.stringify({view:plannerView,day:calendarDay,month:calendarMonth,cycleMode,selectedPlan,statsPeriod,statsDay}))}catch{}
}
function restorePlannerUi(){
 try{
  const x=JSON.parse(sessionStorage.getItem(plannerUiKey)||'null');if(!x)return;
  const validDay=value=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)&&Number.isFinite(Date.parse(value))&&new Date(value).toISOString().slice(0,10)===value;
  if(['calendar','plans','smart','stats'].includes(x.view))plannerView=x.view;
  if(validDay(x.day)){calendarDay=x.day;calendarMonth=x.day.slice(0,7)}
  if(['cycle','quarter','year'].includes(x.cycleMode))cycleMode=x.cycleMode;
  if(typeof x.selectedPlan==='string'&&planList().some(p=>p.id===x.selectedPlan))selectedPlan=x.selectedPlan;
  if(['7','28','90','365','cycle','cycle-year'].includes(x.statsPeriod))statsPeriod=x.statsPeriod;
  if(validDay(x.statsDay))statsDay=x.statsDay;
 }catch{}
}
function renderPlanner(){
 $('heading').textContent='Обучение';$('summary').textContent='Календарь и цели обучения';const out=$('items');out.className='planner';out.replaceChildren();
 const head=el('div','planner-top');for(const [v,label] of [['calendar','Календарь'],['plans','Планы'],['smart','Автопланирование'],['stats','Статистика']]){const b=btn(label,()=>{plannerView=v;render();[...$('items').querySelectorAll('.planner-top .tab')].find(x=>x.dataset.plannerTab===v)?.focus({preventScroll:true})},'tab');b.dataset.plannerTab=v;b.setAttribute('aria-pressed',String(plannerView===v));head.append(b)}head.append(btn('+ Новый план',()=>editPlan(null),'primary'));out.append(head);
 if(plannerView==='calendar'){renderCalendar(out);rememberPlannerUi();return}
 if(plannerView==='smart'){renderSmartPlanner(out);rememberPlannerUi();return}
 if(plannerView==='stats'){renderStudyStats(out);rememberPlannerUi();return}
 if(!planList().length){out.append(el('div','empty','Создай первый план и добавь к нему этапы, книги или курсы.'));rememberPlannerUi();return}if(!currentPlan())selectedPlan=planList()[0].id;const list=el('div','tree');for(const plan of planList())list.append(branch(plan.title,'plan:'+plan.id,plan.tasks.filter(t=>t.done).length+'/'+plan.tasks.length,b=>b.append(makePlanWork(plan)),plan.id===selectedPlan,'check'));out.append(list);rememberPlannerUi()
}

let groups=initial.collections||[],chosenGroup='',chosenTag='',indexRunning=false,indexStop=false;
let discoveryGeneration=0;
function control(label,cls=''){const b=el('button',cls,label);b.type='button';return b}
function field(label,input){const wrap=el('label','');wrap.append(el('span','',label),input);return wrap}
function textInput(label,value='',max=500){const i=el('input');i.type='text';i.value=value||'';i.maxLength=max;i.setAttribute('aria-label',label);return i}
function selectField(label,values,value){const s=el('select');s.setAttribute('aria-label',label);for(const [v,t] of values){const o=el('option','',t);o.value=v;s.append(o)}s.value=value;return s}
function errorLine(){const e=el('p','feature-feedback');e.setAttribute('role','status');return e}
async function featureOpen(rel,unit,annotation,offset,findQuery=''){
 flushDetailSave();await saveQueue;await metadataQueue;if(saveBlocked||metadataDrafts.size){notice('Сначала сохрани или скачай несохранённые данные и разреши черновики метаданных.');return}
 const q=new URLSearchParams({path:rel});if(Number.isInteger(unit))q.set('at',String(unit));if(annotation)q.set('annotation',annotation);if(Number.isFinite(offset))q.set('offset',String(offset));
 location.href=(isEbook(rel)?'/ebook':'/reader')+'?'+q+(findQuery?'#'+new URLSearchParams({find:findQuery.slice(0,300)}):'');
}
let metadataQueue=Promise.resolve(),metadataPending=0;
const metadataDrafts=new Map();
const metadataDraftKey=(id,key)=>JSON.stringify([id,key]);
function updateMetadataRecovery(){
 const count=metadataDrafts.size;$('metadataRecovery').hidden=!count;
 $('metadataRecoveryStatus').textContent=count?'Несохранённые поля метаданных: '+count:'';
 $('metadataDraftOpen').disabled=!count;$('metadataDraftDownload').disabled=!count;$('metadataDraftDiscard').disabled=!count;
}
$('metadataDraftOpen').onclick=async()=>{if(metadataPending)return;document.activeElement?.blur();await metadataQueue;const draft=metadataDrafts.values().next().value,r=draft&&catalogById.get(draft.id);if(!draft)return;if(!r){notice('Материал черновика отсутствует. Скачай черновик.');return}openDetail(r);$('detail').querySelector('[data-metadata-key="'+draft.key+'"]')?.click()};
$('metadataDraftDownload').onclick=()=>{
 const body={version:1,kind:'libra-metadata-drafts',drafts:[...metadataDrafts.values()]},url=URL.createObjectURL(new Blob([JSON.stringify(body,null,2)],{type:'application/json'})),a=el('a');a.href=url;a.download='libra-metadata-drafts.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)
};
$('metadataDraftDiscard').onclick=async()=>{if(metadataPending)return;document.activeElement?.blur();await metadataQueue;if(!metadataDrafts.size||!confirm('Удалить все несохранённые черновики метаданных? Уже сохранённые значения не изменятся.'))return;metadataDrafts.clear();updateMetadataRecovery();if($('detail').open&&selected)openDetail(selected)};

function editMetadata(r){
 const host=$('metadataHost');host.replaceChildren();
 const feedback=errorLine();feedback.setAttribute('aria-live','polite');
 function persist(patch){
  feedback.textContent='Сохранение…';metadataPending++;const job=metadataQueue.then(async()=>{try{const result=await api('/api/metadata',{id:r.id,patch:true,...patch});Object.assign(r,result.record);groups=result.groups;if(patch.cover!==undefined)r.coverRevision=Date.now();render();if(selected===r&&host.contains(feedback)){$('detailMeta').textContent=meta(r)+(r.review?' · Метаданные не подтверждены':'');if(patch.cover!==undefined)cover.replaceChildren(makeCover(r));reset.hidden=!r.customCover;feedback.textContent='Сохранено'}return true}catch(e){feedback.textContent=e.message;notice('Метаданные не сохранены: '+e.message);return false}});
  metadataQueue=job.finally(()=>metadataPending--);return metadataQueue
 }
 function inline(target,key,label,max,multiline=false){
  const draftKey=metadataDraftKey(r.id,key);target.dataset.metadataKey=key;target.classList.add('inline-edit');target.tabIndex=0;target.setAttribute('role','button');target.setAttribute('aria-label','Изменить '+label);target.title='Нажми для редактирования';
  const display=()=>{target.classList.remove('editing');target.style.minHeight='';target.textContent=key==='tags'?(r.tags||[]).join(', ')||'Добавить теги':r[key]||'—';target.classList.toggle('empty-value',key==='tags'?!r.tags?.length:!r[key]);target.classList.toggle('has-metadata-draft',metadataDrafts.has(draftKey));if(metadataDrafts.has(draftKey))target.setAttribute('aria-description','Есть несохранённый черновик');else target.removeAttribute('aria-description')};
  function begin(){
   if(target.querySelector('input,textarea'))return;
   const prior=metadataDrafts.get(draftKey),expected=prior?prior.expected:key==='tags'?[...(r.tags||[])]:String(r[key]||''),old=key==='tags'?expected.join(', '):expected,i=el(multiline?'textarea':'input','inline-metadata-input');i.value=prior?.value??old;i.maxLength=max;i.setAttribute('aria-label',label);if(multiline)i.rows=4;
   const height=target.getBoundingClientRect().height,style=getComputedStyle(target),inner=Math.max(0,height-parseFloat(style.paddingTop)-parseFloat(style.paddingBottom)-parseFloat(style.borderTopWidth)-parseFloat(style.borderBottomWidth));target.style.minHeight=height+'px';i.style.height=inner+'px';target.classList.add('editing');target.replaceChildren(i);target.removeAttribute('role');target.tabIndex=-1;let finished=false;
   function track(){const value=i.value;if(value.trim()===old){metadataDrafts.delete(draftKey);updateMetadataRecovery();return null}const draft={id:r.id,path:r.path,key,value,expected};metadataDrafts.set(draftKey,draft);updateMetadataRecovery();return draft}
   async function finish(cancel=false){if(finished)return;finished=true;const value=i.value.trim();if(cancel||value===old){metadataDrafts.delete(draftKey);updateMetadataRecovery();restore();return}const draft=track();if(key==='title'&&!value){feedback.textContent='Название не может быть пустым';i.setAttribute('aria-invalid','true');finished=false;return}
    i.readOnly=true;
    const ok=await persist({metadata:{[key]:key==='tags'?value.split(',').map(t=>t.trim()).filter(Boolean):value},expected:{[key]:expected}});
    i.readOnly=false;if(ok){if(metadataDrafts.get(draftKey)===draft)metadataDrafts.delete(draftKey);updateMetadataRecovery();restore()}else{finished=false;i.setAttribute('aria-invalid','true');target.classList.add('has-metadata-draft')}
   }
   function restore(){if(!target.contains(i))return;target.setAttribute('role','button');target.tabIndex=0;display()}
   i.onclick=e=>e.stopPropagation();i.oninput=()=>{if(!finished)track()};i.onchange=()=>finish();i.onblur=()=>finish();i.onkeydown=e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();finish(true);target.focus()}else if(e.key==='Enter'&&(!multiline||e.ctrlKey||e.metaKey)){e.preventDefault();e.stopPropagation();finish();target.focus()}};
   i.focus({preventScroll:true});i.select()
  }
  target.onclick=begin;target.onkeydown=e=>{if(e.target===target&&['Enter',' '].includes(e.key)){e.preventDefault();begin()}};display()
 }
 inline($('detailTitle'),'title','Название',500);inline($('detailAuthor'),'author','Автор',500);
 const fields=el('div','inline-metadata-fields');
 for(const [key,label,max] of [['year','Год издания',32],['publisher','Издательство',300],['language','Язык',80],['description','Описание',5000],['tags','Теги',2500]]){
  const row=el('div','inline-metadata-row'),value=el('div','inline-metadata-value');row.append(el('span','meta',label),value);inline(value,key,label,max,key==='description');fields.append(row)
 }
 const cover=$('detailCover'),file=el('input');file.type='file';file.accept='image/jpeg,image/png,image/webp,image/gif';file.hidden=true;cover.tabIndex=0;cover.setAttribute('role','button');cover.setAttribute('aria-label','Изменить обложку');cover.title='Нажми для замены обложки';cover.onclick=()=>file.click();cover.onkeydown=e=>{if(['Enter',' '].includes(e.key)){e.preventDefault();file.click()}};
 const reset=control('Восстановить исходную обложку','textbutton');reset.hidden=!r.customCover;reset.onclick=()=>persist({cover:''});
 file.onchange=async()=>{const f=file.files[0];if(!f)return;try{if(f.size>4*1024*1024)throw Error('Обложка должна быть до 4 МиБ');const url=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(f)});const img=new Image();img.src=url;await img.decode();await persist({cover:url.split(',')[1]})}catch(e){feedback.textContent=e.message}finally{file.value=''}};
 const memberships=el('div','metadata-collections');memberships.append(el('span','meta','Коллекции'));const boxes=[];
 for(const g of groups){const c=el('input');c.type='checkbox';c.checked=(r.collections||[]).includes(g.id);boxes.push([c,g.id]);memberships.append(field(g.name,c));c.onchange=async()=>{const ok=await persist({collections:boxes.filter(([c])=>c.checked).map(([,id])=>id)});if(!ok)for(const [box,id] of boxes)box.checked=(r.collections||[]).includes(id)}}
 if(!groups.length)memberships.append(el('p','meta','Нет коллекций'));
 host.append(fields,file,reset,memberships,feedback)
}

function renderDiscovery(){
 const generation=++discoveryGeneration,out=$('items');out.className='discovery';out.replaceChildren();$('summary').textContent='';
 const section=mode,current=()=>generation===discoveryGeneration&&mode===section;
 if(mode==='collections'){renderCollections(out);return}
 if(mode==='notebook'){renderGlobalNotebook(out,current);return}
 renderTextSearch(out,current);
}
function renderCollections(out){
 $('heading').textContent='Коллекции';$('summary').textContent='Собственные подборки и теги';
 const toolbar=el('div','feature-toolbar'),name=textInput('Название коллекции','',120);name.placeholder='Новая коллекция';const create=control('Создать','primary'),feedback=errorLine();toolbar.append(name,create);
 create.onclick=async()=>{if(!name.value.trim())return;create.disabled=true;try{const result=await api('/api/collections',{action:'create',name:name.value});groups=result.groups;chosenGroup=result.id;chosenTag='';if(mode==='collections')render()}catch(e){feedback.textContent=e.message;create.disabled=false}};
 name.onkeydown=e=>{if(e.key==='Enter')create.click()};
 out.append(toolbar,feedback);
 const filters=el('div','feature-filters'),all=control('Все материалы');all.setAttribute('aria-pressed',String(!chosenGroup));all.onclick=()=>{chosenGroup='';render()};filters.append(all);
 for(const g of groups){const b=control(g.name+' · '+g.count);b.setAttribute('aria-pressed',String(chosenGroup===g.id));b.onclick=()=>{chosenGroup=g.id;render()};filters.append(b)}out.append(filters);
 const group=groups.find(g=>g.id===chosenGroup);
 if(group){const tools=el('div','feature-toolbar'),rename=textInput('Название выбранной коллекции',group.name,120),renameBtn=control('Переименовать'),del=control('Удалить коллекцию','textbutton');
 async function mutate(action){renameBtn.disabled=del.disabled=true;try{const result=await api('/api/collections',{id:group.id,action,name:rename.value});groups=result.groups;if(action==='delete'){for(const r of data)r.collections=(r.collections||[]).filter(x=>x!==group.id);chosenGroup=''}if(mode==='collections')render()}catch(e){feedback.textContent=e.message;renameBtn.disabled=del.disabled=false}}
 renameBtn.onclick=()=>mutate('rename');del.onclick=()=>{if(confirm('Удалить коллекцию? Книги останутся без изменений.'))mutate('delete')};tools.append(rename,renameBtn,del);out.append(tools)}
 const pool=data.filter(r=>!chosenGroup||(r.collections||[]).includes(chosenGroup));
 const tags=[...new Set(pool.flatMap(r=>r.tags||[]))].sort((a,b)=>a.localeCompare(b,'ru'));
 if(chosenTag&&!tags.includes(chosenTag))chosenTag='';
 const tagBar=el('div','feature-filters');const tagAll=control('Все теги');tagAll.setAttribute('aria-pressed',String(!chosenTag));tagAll.onclick=()=>{chosenTag='';render()};tagBar.append(tagAll);
 for(const t of tags){const b=control(t);b.setAttribute('aria-pressed',String(chosenTag===t));b.onclick=()=>{chosenTag=t;render()};tagBar.append(b)}if(tags.length)out.append(tagBar);
 const rows=pool.filter(r=>!chosenTag||(r.tags||[]).includes(chosenTag));out.append(el('p','meta',rows.length+' материалов · изменить теги и коллекции можно через подробности книги.'));
 const list=el('div','items'),pager=el('nav','catalog-pager'),prev=control('←'),next=control('→'),position=el('span','meta');let page=0;
 pager.setAttribute('aria-label','Страницы коллекции');position.setAttribute('role','status');prev.setAttribute('aria-label','Предыдущая страница коллекции');next.setAttribute('aria-label','Следующая страница коллекции');
 function drawPage(){const first=page*catalogPageSize;list.replaceChildren(...rows.slice(first,first+catalogPageSize).map(r=>catalogRow(r)));if(!rows.length)list.append(el('p','empty','В этой подборке пока нет материалов.'));
  position.textContent=rows.length?(first+1)+'–'+Math.min(first+catalogPageSize,rows.length)+' из '+rows.length:'0';prev.disabled=page===0;next.disabled=first+catalogPageSize>=rows.length}
 prev.onclick=()=>{if(page>0){page--;drawPage();if(prev.disabled)next.focus({preventScroll:true})}};next.onclick=()=>{if((page+1)*catalogPageSize<rows.length){page++;drawPage();if(next.disabled)prev.focus({preventScroll:true})}};
 pager.append(position,prev,next);pager.hidden=rows.length<=catalogPageSize;out.append(pager,list);drawPage();
}
const notebookUiKey='libra-notebook-ui-v1';
async function renderGlobalNotebook(out,current){
 $('heading').textContent='Блокнот';$('summary').textContent='Цитаты, заметки и закладки всех книг';
 let stored={};try{stored=JSON.parse(sessionStorage.getItem(notebookUiKey)||'{}')||{}}catch{}const q=textInput('Поиск по блокноту',typeof stored.query==='string'?stored.query.slice(0,300):'',300);q.type='search';q.placeholder='Цитата, заметка, книга или автор';const toolbar=el('div','feature-toolbar'),filter=el('div','global-color-filter');filter.setAttribute('aria-label','Фильтр по цвету');let selectedColor='';const exportBtn=control('Экспорт Markdown'),jsonBtn=control('JSON'),bookFilter=selectField('Книга',[['','Все книги']],'');exportBtn.disabled=jsonBtn.disabled=true;const scope=selectField('Объём экспорта',[['filtered','По фильтрам'],['selected','Выбранные записи'],['all','Весь блокнот']],'filtered');toolbar.append(q,filter,bookFilter);const exportDetails=el('details','notebook-export'),exportSummary=el('summary','','Экспорт и выбор записей'),exportTools=el('div','feature-toolbar');exportTools.append(scope,exportBtn,jsonBtn);exportDetails.append(exportSummary,exportTools);
 function downloadNotebook(data,format){
 const safe=v=>String(v??'').replace(/[\\`*_{}\[\]<>#!|]/g,c=>'\\'+c);
 let body;if(format==='json')body=JSON.stringify({version:1,exportedAt:new Date().toISOString(),entries:data},null,2);
 else{const books=new Map();for(const a of data){if(!books.has(a.path))books.set(a.path,[]);books.get(a.path).push(a)}
 body='# Блокнот Либры\n\n';for(const rows of books.values()){body+='## '+safe(rows[0].title)+'\n\n'+safe(rows[0].author)+'\n\n';
 for(const a of rows){const location=isEbook(a.path)?'Раздел '+(a.unit+1)+(a.kind==='mark'?' · '+Math.round((a.offset||0)*100)+'%':''):'Страница '+a.unit+(a.segments?'–'+a.segments.at(-1).unit:'');
 body+='### '+({quote:'Цитата',note:'Заметка',mark:'Закладка'}[a.kind]||a.kind)+' · '+location+'\n\n'+new Date(a.updated).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'})+'\n\n';
 if(a.quote)body+=safe(a.quote).split('\n').map(l=>'> '+l).join('\n')+'\n\n';if(a.note)body+=safe(a.note)+'\n\n';}}
 }
 const url=URL.createObjectURL(new Blob([body],{type:format==='json'?'application/json':'text/markdown;charset=utf-8'}));const link=document.createElement('a');link.href=url;link.download='libra-notebook.'+(format==='json'?'json':'md');document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
 const tabs=el('div','feature-filters'),list=el('div','global-notebook'),feedback=errorLine();out.append(toolbar,tabs,exportDetails,feedback,list);feedback.textContent='Загрузка…';
 const colors={yellow:'#FFD675',coral:'#FF8676',blue:'#86E1FF',mint:'#75F1DA',gray:'#D3D3D3'};
 const labels={yellow:'Жёлтый',coral:'Коралловый',blue:'Голубой',mint:'Мятный',gray:'Серый'};for(const [k,v] of [['','Все'],...Object.entries(labels)]){const b=control(k?'':v,k?'global-color-dot':'global-color-all');b.dataset.color=k;b.title=v;b.setAttribute('aria-label',v);if(k)b.style.setProperty('--swatch',colors[k]);filter.append(b)}
 try{
 const {entries}=await api('/api/notebook',{});if(!current())return;feedback.textContent='';
 const books=new Map();for(const a of entries)books.set(a.path,a.title);for(const [path,title] of [...books].sort((a,b)=>a[1].localeCompare(b[1],'ru'))){const o=el('option','',title);o.value=path;bookFilter.append(o)}
 const selected=new Set(),key=a=>JSON.stringify([a.path,a.kind==='mark'?'mark':a.id,a.kind==='mark'?a.unit:null,a.kind==='mark'?a.offset:null]);
 let tab=['all','quote','note','mark'].includes(stored.tab)?stored.tab:'all',limit=50,editing=false;const keys=[['all','Все'],['quote','Цитаты'],['note','Заметки'],['mark','Закладки']];if(tab!=='mark'&&Object.hasOwn(colors,stored.color))selectedColor=stored.color;if(books.has(stored.book))bookFilter.value=stored.book;
 const selectionBar=el('div','feature-toolbar'),selectPage=control('Выбрать показанные'),clearSelection=control('Снять выбор'),count=el('span','meta');count.setAttribute('role','status');selectionBar.append(selectPage,clearSelection,count);exportDetails.append(selectionBar);exportDetails.addEventListener('toggle',()=>list.classList.toggle('notebook-selecting',exportDetails.open));
 const more=control('Показать ещё','textbutton accent');list.after(more);
 function matching(){const tokens=normalize(q.value.trim()).split(/\s+/).filter(Boolean);return entries.filter(a=>(tab==='all'||tab===a.kind)&&(!selectedColor||a.color===selectedColor)&&(!bookFilter.value||bookFilter.value===a.path)&&tokens.every(t=>normalize([a.title,a.author,a.quote,a.note].join(' ')).includes(t)))}
 function exported(){return scope.value==='all'?entries:scope.value==='selected'?entries.filter(a=>selected.has(key(a))):matching()}
 function updateCount(){const n=exported().length;count.textContent='Выбрано: '+selected.size+' · к экспорту: '+n;exportBtn.disabled=jsonBtn.disabled=!n||editing;clearSelection.disabled=!selected.size;selectPage.disabled=editing||!matching().length}
 exportBtn.onclick=()=>downloadNotebook(exported(),'md');jsonBtn.onclick=()=>downloadNotebook(exported(),'json');scope.onchange=updateCount;
 selectPage.onclick=()=>{for(const a of matching().slice(0,limit))selected.add(key(a));draw()};
 clearSelection.onclick=()=>{selected.clear();draw()};
 function editAnnotation(a,card,trigger){
  if(editing)return;editing=true;const expected={kind:a.kind,color:a.color,note:a.note,updated:a.updated},oldKey=key(a);
  const dialog=el('dialog','global-note-editor');dialog.setAttribute('aria-label','Редактирование записи');const h=el('h2','','Редактирование записи'),quote=el('blockquote','global-note-body',a.quote),input=el('textarea');input.value=a.note;input.maxLength=10000;input.rows=5;input.setAttribute('aria-label','Комментарий к цитате');
  const color=selectField('Цвет',Object.entries(labels),a.color),kind=selectField('Тип',[['quote','Цитата'],['note','Заметка']],a.kind);const status=errorLine(),save=control('Сохранить','primary'),cancel=control('Отмена'),actions=el('div','feature-toolbar');actions.append(save,cancel);dialog.append(h,quote,field('Комментарий',input),field('Цвет',color),field('Тип',kind),status,actions);document.body.append(dialog);
  let busy=false;
  function dismiss(){dialog.close();dialog.remove();editing=false;updateCount();if(trigger.isConnected)trigger.focus({preventScroll:true})}
  cancel.onclick=dismiss;dialog.addEventListener('cancel',e=>{e.preventDefault();if(!busy)dismiss()});
  input.oninput=()=>{if(input.value)kind.value='note'};
  save.onclick=async()=>{if(busy)return;if(kind.value==='quote'&&input.value){status.textContent='Чтобы сохранить цитату без комментария, очистите комментарий.';return}busy=true;save.disabled=cancel.disabled=input.disabled=color.disabled=kind.disabled=true;
   try{const result=await api('/api/annotation',{path:a.path,id:a.id,action:'edit',expected,kind:kind.value,color:color.value,note:input.value});const updated=result.annotations.find(x=>x.id===a.id);if(!updated)throw Error('Запись не найдена');Object.assign(a,updated);if(selected.delete(oldKey))selected.add(key(a));dismiss();if(current()){draw();[...list.querySelectorAll('.global-note')].find(x=>x.dataset.entryKey===key(a))?.querySelector('.global-note-edit')?.focus({preventScroll:true})}}
   catch(e){status.textContent=e.message;busy=false;save.disabled=cancel.disabled=input.disabled=color.disabled=kind.disabled=false}
  };dialog.showModal();input.focus();updateCount()
 }
 function draw(){
  if(!current())return;try{sessionStorage.setItem(notebookUiKey,JSON.stringify({query:q.value.slice(0,300),tab,color:selectedColor,book:bookFilter.value}))}catch{}const focused=document.activeElement,focusTab=focused?.dataset.noteTab;
  filter.querySelectorAll('button').forEach(b=>{b.setAttribute('aria-pressed',String(b.dataset.color===selectedColor));b.disabled=tab==='mark'});
  tabs.replaceChildren();list.replaceChildren();for(const [k,label] of keys){const b=control(label+' · '+entries.filter(a=>k==='all'||a.kind===k).length);b.dataset.noteTab=k;b.setAttribute('aria-pressed',String(tab===k));b.onclick=()=>{tab=k;limit=50;if(k==='mark')selectedColor='';draw()};tabs.append(b)}
  const rows=matching();for(const a of rows.slice(0,limit)){
   const card=el('article','global-note');card.dataset.entryKey=key(a);if(a.color)card.style.borderLeftColor=colors[a.color];
   const header=el('div','global-note-header'),check=el('input');check.type='checkbox';check.checked=selected.has(key(a));check.setAttribute('aria-label','Выбрать запись из '+a.title);check.onchange=()=>{if(check.checked)selected.add(key(a));else selected.delete(key(a));updateCount()};
   const link=control(a.title,'textbutton name');link.onclick=()=>featureOpen(a.path,a.unit,a.kind==='mark'?null:a.id,a.offset);
   header.append(check,link);card.append(header,el('div','meta',[a.author,(isEbook(a.path)?'Раздел '+(a.unit+1):'Страница '+a.unit),new Date(a.updated).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'})].filter(Boolean).join(' · ')));
   if(a.quote){const quote=control(a.quote,'global-quote');quote.onclick=link.onclick;card.append(quote)}if(a.note)card.append(el('p','global-note-body',a.note));
   if(a.kind==='mark'){
    const edit=control(a.note?'Изменить запись':'Добавить запись','textbutton');edit.onclick=()=>{
     if(editing)return;editing=true;const dialog=el('dialog','global-note-editor'),form=el('div','bookmark-note-form'),input=el('textarea');
     dialog.setAttribute('aria-label','Запись к закладке');input.value=a.note||'';input.maxLength=10000;input.rows=5;input.setAttribute('aria-label','Запись к закладке');
     const save=control('Сохранить','primary'),cancel=control('Отмена','textbutton'),message=errorLine();form.append(input,save,cancel,message);dialog.append(el('h2','','Запись к закладке'),form);document.body.append(dialog);
     let busy=false;const close=()=>{dialog.close();dialog.remove();editing=false;updateCount();if(edit.isConnected)edit.focus({preventScroll:true})};
     cancel.onclick=close;dialog.addEventListener('cancel',e=>{e.preventDefault();if(!busy)close()});
     save.onclick=async()=>{if(busy)return;busy=true;save.disabled=cancel.disabled=input.disabled=true;try{const result=await api('/api/bookmark-note',{path:a.path,unit:a.unit,offset:a.offset,note:input.value});a.note=result.bookmarkNotes.find(n=>n.unit===a.unit&&(!isEbook(a.path)||n.offset===a.offset))?.note||'';close();draw()}catch(e){message.textContent=e.message;busy=false;save.disabled=cancel.disabled=input.disabled=false}};
     dialog.showModal();input.focus();updateCount()
    };card.append(edit)
   }else{const edit=control('Изменить запись','textbutton global-note-edit');edit.onclick=()=>editAnnotation(a,card,edit);card.append(edit)}
   list.append(card)
  }
  if(!rows.length){const empty=el('section','catalog-empty');empty.append(el('p','empty',entries.length?'Ничего не найдено. Измени поиск или фильтры.':'Нет записей. Здесь будут твои заметки, цитаты и закладки. Выдели текст в книге, чтобы создать первую запись.'));if(entries.length)empty.append(btn('Сбросить фильтры',()=>{q.value='';selectedColor='';bookFilter.value='';tab='all';limit=50;draw();q.focus()},'textbutton'));else empty.append(btn('Открыть библиотеку',()=>setMode('all'),'textbutton'));list.append(empty)}more.hidden=rows.length<=limit;more.textContent='Показать ещё ('+Math.max(0,rows.length-limit)+')';updateCount();
  if(focusTab)tabs.querySelector('[data-note-tab="'+focusTab+'"]')?.focus({preventScroll:true})
 }
 function reset(){limit=50;draw()}
 q.oninput=reset;bookFilter.onchange=reset;filter.querySelectorAll('button').forEach(b=>b.onclick=()=>{selectedColor=b.dataset.color;reset()});
 more.onclick=()=>{const first=limit;limit+=50;draw();list.children[first]?.querySelector('input,button')?.focus({preventScroll:true})};draw();

 }catch(e){if(current()){feedback.textContent='Не удалось загрузить блокнот: '+e.message;feedback.after(btn('Повторить загрузку',()=>render(),'textbutton'))}}
}
const textSearchStateKey='libra-text-search-session-v1';
function readTextSearchState(){try{const x=JSON.parse(sessionStorage.getItem(textSearchStateKey)||'null');return x&&typeof x.query==='string'&&x.query.length<=300?{query:x.query,submitted:x.submitted===true}:{query:'',submitted:false}}catch{return {query:'',submitted:false}}}
function rememberTextSearch(query,submitted){try{sessionStorage.setItem(textSearchStateKey,JSON.stringify({query:query.slice(0,300),submitted:submitted===true}))}catch{}}
function renderTextSearch(out,current){
 $('heading').textContent='Поиск по тексту';$('summary').textContent='PDF, EPUB и FB2 · локальный индекс';
 const saved=readTextSearchState(),tools=el('div','feature-toolbar'),q=textInput('Поиск по содержимому',saved.query,300);q.type='search';q.placeholder='Слово или фраза во всех книгах';const search=control('Найти','primary');tools.append(q,search);
 const actions=el('div','feature-toolbar'),build=control('Обновить индекс'),stop=control('Остановить'),retry=control('Повторить ошибки');stop.hidden=true;
 const statusLine=el('p','meta'),feedback=errorLine(),results=el('div','items'),issues=el('details','index-issues');issues.append(el('summary','','Пропущенные и ограниченные книги'));const issueList=el('div');issues.append(issueList);actions.append(build,retry,stop,statusLine);out.append(tools,actions,feedback,issues,results);
 async function info(){const s=await api('/api/text-status',{});if(!current())return s;statusLine.textContent=s.done+' / '+s.total+' обработано · '+s.indexed+' с текстом';issueList.replaceChildren();for(const x of s.issues)issueList.append(el('p','meta',x.path+' — '+x.message));issues.hidden=!s.issues.length;retry.hidden=!s.retry.length;build.disabled=indexRunning||!s.pending.length;retry.disabled=indexRunning;stop.hidden=!indexRunning;stop.disabled=indexStop;return s}
 async function index(again=false){if(indexRunning)return;indexRunning=true;indexStop=false;stop.disabled=false;build.disabled=retry.disabled=true;stop.hidden=false;feedback.textContent='';
 try{const s=await info(),ids=again?s.retry:s.pending;for(let i=0;i<ids.length&&!indexStop;i++){if(current())statusLine.textContent='Индексация '+(i+1)+' / '+ids.length;await api('/api/text-index',{id:ids[i]})}if(current())feedback.textContent=indexStop?'Индексация остановлена.':'Индекс обновлён.'}
 catch(e){if(current())feedback.textContent=e.message}
 finally{indexRunning=false;if(current())info().catch(e=>feedback.textContent=e.message);else if(mode==='text-search')render()}}
 build.onclick=()=>index(false);retry.onclick=()=>index(true);stop.onclick=()=>{indexStop=true;stop.disabled=true};
 let request=0;
 async function find(){const run=++request,query=q.value.trim();results.replaceChildren();if(!query){rememberTextSearch(q.value,false);feedback.textContent='Введите запрос.';return}rememberTextSearch(q.value,true);feedback.textContent='Поиск…';try{const r=await api('/api/text-search',{query});if(!current()||run!==request)return;feedback.textContent=r.hits.length?(r.more?'Первые 100 совпадений. Уточни запрос.':r.hits.length+' совпадений'):'Ничего не найдено в текущем индексе.';
 for(const a of r.hits){const card=el('article','search-hit'),b=control(a.title,'textbutton name');b.onclick=()=>featureOpen(a.path,a.unit,null,null,query);card.append(b,el('div','meta',[a.author,isEbook(a.path)?'Раздел '+(a.unit+1):'Страница '+a.unit].filter(Boolean).join(' · ')),el('p','',a.snippet));results.append(card)}}catch(e){if(current()&&run===request)feedback.textContent=e.message}}
 search.onclick=find;q.oninput=()=>{request++;rememberTextSearch(q.value,false);results.replaceChildren();feedback.textContent=q.value.trim()?'Нажмите Enter для поиска.':''};q.onkeydown=e=>{if(e.key==='Enter')find()};info().catch(e=>{if(current())feedback.textContent=e.message});if(saved.submitted&&saved.query.trim())find();
}


let globalSearchGeneration=0;
const globalSearchKey='libra-global-search-session-v1';
let globalSearchContext={submitted:false,selected:'',scroll:0},globalSearchRestore=null,globalSearchLoading=false;
function readGlobalSearch(){try{const x=JSON.parse(sessionStorage.getItem(globalSearchKey)||'null');if(x&&typeof x.query==='string'&&x.query.length<=300&&['all','materials','notes','text'].includes(x.scope))return {...x,selected:typeof x.selected==='string'&&x.selected.length<=5000?x.selected:'',scroll:Number.isFinite(x.scroll)&&x.scroll>=0?x.scroll:0}}catch{}return null}
function rememberGlobalSearch(submitted=globalSearchContext.submitted){globalSearchContext.submitted=submitted;try{sessionStorage.setItem(globalSearchKey,JSON.stringify({query:$('globalSearchQuery').value.slice(0,300),scope:$('globalSearchScope').value,...globalSearchContext}))}catch{}}
function captureGlobalScroll(){if(!globalSearchLoading&&$('globalSearchDialog').open){globalSearchContext.scroll=$('globalSearchResults').scrollTop;rememberGlobalSearch()}}
function openGlobalSearch(){
 const dialog=$('globalSearchDialog'),q=$('globalSearchQuery');
 if(!dialog.open){const saved=readGlobalSearch();dialog.showModal();if(saved){q.value=saved.query;$('globalSearchScope').value=saved.scope;globalSearchContext={submitted:!!saved.submitted,selected:saved.selected,scroll:saved.scroll};if(saved.submitted&&q.value.trim()){globalSearchRestore={...globalSearchContext};$('globalSearchForm').requestSubmit()}}}
 q.focus();q.select()
}
$('globalSearchClose').onclick=()=>{captureGlobalScroll();$('globalSearchDialog').close()};
$('globalSearchDialog').addEventListener('cancel',captureGlobalScroll);
$('globalSearchResults').addEventListener('scroll',captureGlobalScroll,{passive:true});
$('globalSearchDialog').addEventListener('close',()=>{if($('globalSearchDialog').open)return;globalSearchGeneration++;globalSearchLoading=false;globalSearchRestore=null;$('globalSearchStatus').textContent='Введите запрос. Поиск выполняется локально.';$('globalSearchResults').replaceChildren()});
$('globalSearchQuery').addEventListener('input',()=>{globalSearchGeneration++;globalSearchLoading=false;globalSearchRestore=null;globalSearchContext={submitted:false,selected:'',scroll:0};rememberGlobalSearch(false);$('globalSearchResults').replaceChildren();$('globalSearchStatus').textContent='Нажмите Enter для поиска.'});
$('globalSearchScope').addEventListener('change',()=>{if($('globalSearchQuery').value.trim())$('globalSearchForm').requestSubmit()});
$('globalSearchForm').onsubmit=async e=>{
 e.preventDefault();
 const q=$('globalSearchQuery').value.trim(),scope=$('globalSearchScope').value,dialog=$('globalSearchDialog'),out=$('globalSearchResults'),statusLine=$('globalSearchStatus'),run=++globalSearchGeneration;
 const current=()=>dialog.open&&run===globalSearchGeneration;
 const restoring=globalSearchRestore;globalSearchRestore=null;globalSearchLoading=true;globalSearchContext=restoring||{submitted:false,selected:'',scroll:0};out.replaceChildren();out.scrollTop=0;
 if(!q){globalSearchLoading=false;rememberGlobalSearch(false);statusLine.textContent='Введите запрос.';return}
 if(q.length<2&&(scope==='all'||scope==='text')){globalSearchLoading=false;rememberGlobalSearch(false);statusLine.textContent='Для поиска по тексту введите хотя бы два символа.';return}
 rememberGlobalSearch(true);statusLine.textContent='Поиск…';
 let count=0,limited=false,errors=0;
 const slots=new Map();for(const [key,title] of [['materials','Книги и курсы'],['notes','Блокнот'],['text','Текст книг · текущий индекс']])if(scope==='all'||scope===key){const section=el('section','global-search-group');section.append(el('h3','',title),el('p','meta','Поиск…'));slots.set(key,section);out.append(section)}
 function addSection(key,title,items,make,more=false){
  if(!current())return;const section=slots.get(key),heading=el('h3','',title+' · '+items.length+(more?'+':''));section.replaceChildren(heading);
  for(const item of items)section.append(make(item));
  if(!items.length)section.append(el('p','meta','Нет совпадений.'));
  if(more)section.append(el('p','meta','Показана часть результатов. Уточните запрос.'));
  count+=items.length;limited=limited||more
 }
 function result(key,title,sub,excerpt,fn){
  const button=btn(title,()=>{globalSearchContext.selected=key;globalSearchContext.scroll=out.scrollTop;rememberGlobalSearch();dialog.close();fn()},'global-search-hit');button.dataset.searchKey=key;button.classList.toggle('last-search-hit',key===globalSearchContext.selected);if(key===globalSearchContext.selected)button.setAttribute('aria-describedby','globalSearchLastHit');button.replaceChildren(el('strong','',title));
  if(sub)button.append(el('span','meta',sub));
  if(excerpt)button.append(el('span','global-search-excerpt',excerpt));
  return button
 }
 function failure(key,title,error){if(!current())return;errors++;slots.get(key).replaceChildren(el('h3','',title),el('p','meta','Не удалось выполнить поиск: '+error.message))}
 const jobs=[];
 if(scope==='all'||scope==='materials'){
  const tokens=normalize(q).split(/\s+/).filter(Boolean),rows=data.filter(r=>materialMatches(r,tokens)).sort((a,b)=>a.title.localeCompare(b.title,'ru'));
  addSection('materials','Книги и курсы',rows.slice(0,30),r=>result(JSON.stringify(['material',r.id]),r.title,[r.kind==='Course'?'Курс':'Книга',r.author,r.category].filter(Boolean).join(' · '),'',()=>openMaterial(r)),rows.length>30)
 }
 if(scope==='all'||scope==='notes')jobs.push(api('/api/notebook',{}).then(({entries})=>{
  const tokens=normalize(q).split(/\s+/).filter(Boolean),rows=entries.filter(a=>tokens.every(t=>normalize([a.title,a.author,a.quote,a.note].join(' ')).includes(t)));
  addSection('notes','Блокнот',rows.slice(0,30),a=>result(JSON.stringify(['note',a.path,a.kind,a.id??null,a.unit,a.offset??null]),a.title,[{note:'Заметка',quote:'Цитата',mark:'Закладка'}[a.kind],isEbook(a.path)?'Раздел '+(a.unit+1):'Страница '+a.unit].filter(Boolean).join(' · '),[a.quote,a.note].filter(Boolean).join(' — ').slice(0,220),()=>featureOpen(a.path,a.unit,a.kind==='mark'?null:a.id,a.offset)),rows.length>30)
 }).catch(error=>failure('notes','Блокнот',error)));
 if(scope==='all'||scope==='text')jobs.push(api('/api/text-search',{query:q}).then(r=>{
  addSection('text','Текст книг · текущий индекс',r.hits.slice(0,30),a=>result(JSON.stringify(['text',a.path,a.unit]),a.title,[a.author,isEbook(a.path)?'Раздел '+(a.unit+1):'Страница '+a.unit].filter(Boolean).join(' · '),a.snippet,()=>featureOpen(a.path,a.unit,null,null,q)),r.more||r.hits.length>30)
 }).catch(error=>failure('text','Текст книг',error)));
 await Promise.all(jobs);if(!current())return;
 if(restoring){out.scrollTop=restoring.scroll;const hit=[...out.querySelectorAll('[data-search-key]')].find(b=>b.dataset.searchKey===restoring.selected);if(!hit){globalSearchContext.selected=''}else if(document.activeElement===$('globalSearchQuery')){hit.focus({preventScroll:true});const r=hit.getBoundingClientRect(),box=out.getBoundingClientRect();if(r.top<box.top||r.bottom>box.bottom)hit.scrollIntoView({block:'nearest'})}}globalSearchLoading=false;globalSearchContext.scroll=out.scrollTop;rememberGlobalSearch();
 statusLine.textContent=(limited?'Показано '+count:'Найдено '+count)+(errors?' · Не все области доступны':'')+((scope==='all'||scope==='text')?' · Текст: только проиндексированные книги.':'');
};

// Course overview is derived from the existing folder index, progress, plans and notebook.
const courseStorage='libra-last-course-v1';
let activeCourseId='',courseTab='content',courseQuery='',courseGeneration=0;
function restoreCourse(){
 try{const id=localStorage.getItem(courseStorage);if(catalogById.get(id)?.kind==='Course'){activeCourseId=id;return true}}catch{}
 return false
}
function openCourse(r){if(r?.kind!=='Course')return;if(activeCourseId!==r.id){courseTab='content';courseQuery=''}activeCourseId=r.id;try{localStorage.setItem(courseStorage,r.id)}catch{}setMode('course-detail')}
function courseFiles(r){return filesystem.filter(f=>!f.folder&&f.path.startsWith(r.path+'/')).sort((a,b)=>a.path.localeCompare(b.path,'ru',{numeric:true}))}
function courseTasks(r){const rows=[];for(const p of planList())for(const t of p.tasks){const material=catalogById.get(t.material);if(t.material===r.id||material?.path.startsWith(r.path+'/'))rows.push({p,t})}return rows}
function courseTaskFile(r,t){if(t.material===r.id)return t.lesson&&t.lesson.startsWith(r.path+'/')&&!fileByPath.get(t.lesson)?.folder&&fileByPath.has(t.lesson)?t.lesson:null;const material=catalogById.get(t.material);return material?.path.startsWith(r.path+'/')?material.path:null}
function courseAddTask(r,file,planId){
 const p=planList().find(p=>p.id===planId);if(!p||!fileByPath.has(file.path)||file.folder||!file.path.startsWith(r.path+'/'))return;
 editTask(p,null);$('taskName').value=('Изучить: '+file.name).slice(0,300);chooseMaterial(r.id);lessonChoices(file.path)
}
function renderCourse(){
 const out=$('items'),r=catalogById.get(activeCourseId);if(r?.kind!=='Course'){setMode('courses');return}
 const run=++courseGeneration,current=()=>mode==='course-detail'&&activeCourseId===r.id&&run===courseGeneration;
 const files=courseFiles(r),tasks=courseTasks(r),done=tasks.filter(x=>x.t.done).length,byFile=new Map();for(const x of tasks){const path=courseTaskFile(r,x.t);if(path){if(!byFile.has(path))byFile.set(path,[]);byFile.get(path).push(x)}}
 $('heading').textContent=r.title;$('summary').textContent=[r.category,r.subject,files.length+' файлов'].filter(Boolean).join(' · ');
 out.className='course-overview';out.replaceChildren();
 const back=btn('Все курсы',()=>setMode('courses'),'textbutton');out.append(back);
 const hero=el('section','course-hero'),info=el('div','course-hero-info'),actions=el('div','plan-title-row');
 info.append(el('div','meta','Прогресс курса · вручную'),progressBar(r),el('div','meta','Этапы обучения: '+done+' из '+tasks.length+' завершено'));
 if(detail(r).note)info.append(el('p','course-note-preview',detail(r).note));
 const pending=tasks.filter(x=>!x.t.done&&!scheduleRepeat(x.t)&&courseTaskFile(r,x.t)).sort((a,b)=>(a.t.due||'9999-12-31').localeCompare(b.t.due||'9999-12-31'))[0];
 if(pending)actions.append(btn('Продолжить: '+pending.t.title,()=>openTaskMaterial(pending.t),'primary'));
 else if(files.length)actions.append(btn('Открыть первый материал',()=>openPath(files[0].path),'primary'));
 actions.append(btn('Подробности',()=>openDetail(r),'textbutton'),btn('Папка курса',()=>enterFolder(r.path),'textbutton'));
 info.append(actions);hero.append(makeCover(r),info);out.append(hero);
 const tabs=el('div','planner-top');for(const [v,label] of [['content','Содержание'],['plans','Планы и задания'],['notes','Блокнот']]){const b=btn(label,()=>{courseTab=v;render()},'tab');b.setAttribute('aria-pressed',String(courseTab===v));tabs.append(b)}out.append(tabs);
 const body=el('section','course-body');out.append(body);
 if(courseTab==='plans'){
  body.append(el('h2','','Связанные этапы'));
  const unique=[...new Map(tasks.map(x=>[x.p.id,x.p])).values()];
  for(const p of unique){body.append(planCard(p));for(const {t} of tasks.filter(x=>x.p.id===p.id)){const row=el('div','schedule-row'),check=el('input'),info=el('div','schedule-info');check.type='checkbox';check.checked=t.done;check.setAttribute('aria-label',(scheduleRepeat(t)?'Завершить серию ':'Выполнить ')+t.title);check.onchange=()=>setTaskDone(p,t,check.checked);info.append(btn(t.title,()=>editTask(p,t),'textbutton name'),el('p','meta',[t.due?dueLabel(t.due):'Без даты',t.minutes?t.minutes+' мин':'',scheduleRepeat(t)?'Серия · '+(t.completedDates||[]).length+' отмечено':''].filter(Boolean).join(' · ')));if(catalogById.has(t.material))info.append(btn('Открыть материал',()=>openTaskMaterial(t),'task-link'));row.append(check,info);body.append(row)}}
  if(!tasks.length)body.append(el('p','empty','В планах пока нет заданий для этого курса. Добавьте материал из содержания.'));
  body.append(btn('+ Новый план',()=>{editPlan(null);$('planName').value=('Курс: '+r.title).slice(0,200)},'primary'));return
 }
 if(courseTab==='notes'){
  const feedback=el('p','meta','Загрузка записей…');body.append(feedback);
  api('/api/notebook',{}).then(({entries})=>{
   if(!current())return;const notes=entries.filter(a=>a.path.startsWith(r.path+'/'));feedback.textContent=notes.length+' записей в материалах курса';
   for(const a of notes.slice(0,100)){const card=el('article','global-note');card.append(btn(a.title,()=>featureOpen(a.path,a.unit,a.kind==='mark'?null:a.id,a.offset),'textbutton name'),el('p','meta',(isEbook(a.path)?'Раздел '+(a.unit+1):'Страница '+a.unit)));if(a.quote)card.append(el('p','global-note-body',a.quote));if(a.note)card.append(el('p','global-note-body',a.note));body.append(card)}
   if(notes.length>100)body.append(el('p','meta','Первые 100 записей. Остальные доступны в общем блокноте.'));
   body.append(btn('Открыть общий блокнот',()=>setMode('notebook'),'textbutton'))
  }).catch(e=>{if(current())feedback.textContent=e.message});return
 }
 const tools=el('div','feature-toolbar'),q=textInput('Поиск по материалам курса',courseQuery,300);q.type='search';q.placeholder='Название урока или файла';
 const plans=planList(),planSelect=selectField('План для задания',plans.map(p=>[p.id,p.title]),currentPlan()?.id||plans[0]?.id||'');
 tools.append(q);if(plans.length)tools.append(field('Добавлять задания в',planSelect));else tools.append(btn('Создать план',()=>{editPlan(null);$('planName').value=('Курс: '+r.title).slice(0,200)},'textbutton'));
 body.append(tools);const list=el('div','course-materials');body.append(list);
 function draw(){
  list.replaceChildren();let group=null;const needle=normalize(q.value.trim());let count=0;
  for(const file of files){const relative=file.path.slice(r.path.length+1);if(!normalize(relative).includes(needle))continue;count++;
   const folder=parentPath(relative)||'Материалы курса';if(folder!==group){group=folder;list.append(el('h3','course-group',folder))}
   const row=el('article','course-material'),title=el('div','info'),rec=catalogByPath.get(file.path),linked=byFile.get(file.path)||[];
   title.append(btn(rec?.title||file.name,()=>openPath(file.path),'textbutton name'),el('p','meta',[file.name.split('.').pop()?.toUpperCase(),linked.length?'Этапы: '+linked.filter(x=>x.t.done).length+'/'+linked.length:'Нет связанных этапов'].filter(Boolean).join(' · ')));
   if(rec)title.append(progressBar(rec));
   const add=btn('Добавить этап',()=>courseAddTask(r,file,planSelect.value),'textbutton');add.disabled=!plans.length;
   row.append(title,add);list.append(row)
  }
  if(!count)list.append(el('p','empty',files.length?'Нет совпадений.':'В курсе пока нет файлов.'))
 }
 q.oninput=()=>{courseQuery=q.value;draw()};draw()
}
function updateBulkBar(){
 const available=libraryModes.includes(mode);
 $('bulkToggle').hidden=!available;$('bulkToggle').setAttribute('aria-pressed',String(bulkMode));$('bulkToggle').textContent=bulkMode?'Завершить выбор':'Выбрать';
 $('bulkBar').hidden=!available||!bulkMode;if(!available||!bulkMode)return;
 const rows=catalogRows,visible=rows.filter(r=>bulkSelected.has(r.id)).length;
 $('bulkCount').textContent='Выбрано: '+bulkSelected.size+(visible!==bulkSelected.size?' · в текущем фильтре: '+visible:'');
 const tooMany=new Set([...bulkSelected,...rows.map(r=>r.id)]).size>200;$('bulkAll').disabled=rows.length===0||tooMany;$('bulkAll').title=tooMany?'Можно выбрать не более 200 материалов за один раз. Выбери страницу или уточни фильтры.':'';$('bulkAll').setAttribute('aria-label',tooMany?'Выбрать найденные — лимит 200 материалов':'Выбрать найденные');
 const pageRows=rows.slice((catalogPage-1)*catalogPageSize,catalogPage*catalogPageSize);$('bulkPage').hidden=rows.length<=catalogPageSize;$('bulkPage').disabled=!pageRows.length||new Set([...bulkSelected,...pageRows.map(r=>r.id)]).size>200;$('bulkClear').disabled=!bulkSelected.size;$('bulkEdit').disabled=!bulkSelected.size||bulkBusy;
 for(const check of $('items').querySelectorAll('[data-bulk-id]'))check.checked=bulkSelected.has(check.dataset.bulkId);
}
$('bulkToggle').onclick=()=>{bulkMode=!bulkMode;bulkSelected.clear();render()};
$('bulkAll').onclick=()=>{const ids=new Set([...bulkSelected,...catalogRows.map(r=>r.id)]);if(ids.size>200)return;for(const id of ids)bulkSelected.add(id);updateBulkBar()};
$('bulkPage').onclick=()=>{const ids=new Set([...bulkSelected,...catalogRows.slice((catalogPage-1)*catalogPageSize,catalogPage*catalogPageSize).map(r=>r.id)]);if(ids.size>200)return;for(const id of ids)bulkSelected.add(id);updateBulkBar()};
$('bulkClear').onclick=()=>{bulkSelected.clear();updateBulkBar()};
$('bulkEdit').onclick=async()=>{
 if(bulkBusy||!bulkSelected.size)return;
 bulkBusy=true;updateBulkBar();await metadataQueue;
 const rows=[...bulkSelected].map(id=>catalogById.get(id)).filter(Boolean);
 if(!rows.length){bulkBusy=false;updateBulkBar();return}
 const dialog=el('dialog','bulk-editor');dialog.setAttribute('aria-label','Массовое редактирование метаданных');
 const form=el('form','bulk-form'),heading=el('h2','','Изменить '+rows.length+' материалов'),preview=el('details','bulk-preview'),summary=el('summary','','Выбранные материалы ('+rows.length+')'),list=el('ul');
 for(const r of rows)list.append(el('li','',r.title+' · '+r.path));preview.append(summary,list);form.append(heading,preview,el('p','meta','Изменятся только отмеченные поля. Теги и коллекции добавляются к существующим.'));
 const fields=new Map();
 for(const [key,label,max] of [['author','Автор',500],['year','Год издания',32],['publisher','Издательство',300],['language','Язык',80]]){
  const check=el('input'),input=textInput(label,'',max);check.type='checkbox';check.setAttribute('aria-label','Изменить '+label);input.disabled=true;
  const values=new Set(rows.map(r=>r[key]||''));if(values.size===1)input.value=values.values().next().value;
  check.onchange=()=>{input.disabled=!check.checked;if(check.checked)input.focus()};
  const line=el('div','bulk-field');line.append(field(label,check),input);form.append(line);fields.set(key,{check,input});
 }
 const tags=textInput('Добавить теги','',2500);form.append(field('Добавить теги через запятую',tags));
 const members=[];if(groups.length){const fs=el('fieldset');fs.append(el('legend','','Добавить в коллекции'));for(const g of groups){const check=el('input');check.type='checkbox';members.push([g.id,check]);fs.append(field(g.name,check))}form.append(fs)}
 const feedback=errorLine();feedback.setAttribute('role','status');
 const apply=control('Применить','primary'),cancel=control('Отмена'),actions=el('div','feature-toolbar');apply.type='submit';actions.append(apply,cancel);form.append(feedback,actions);dialog.append(form);document.body.append(dialog);let saving=false;
 function close(){dialog.close();dialog.remove();bulkBusy=false;updateBulkBar();$('bulkEdit').focus({preventScroll:true})}
 cancel.onclick=close;dialog.addEventListener('cancel',e=>{e.preventDefault();if(!saving)close()});
 form.onsubmit=async e=>{
  e.preventDefault();if(saving)return;
  const metadata={};for(const [key,{check,input}] of fields)if(check.checked)metadata[key]=input.value.trim();
  const addTags=tags.value.split(',').map(t=>t.trim()).filter(Boolean),addCollections=members.filter(([,c])=>c.checked).map(([id])=>id);
  if(!Object.keys(metadata).length&&!addTags.length&&!addCollections.length){feedback.textContent='Выберите хотя бы одно изменение.';return}
  const items=rows.map(r=>({id:r.id,expected:Object.fromEntries(Object.keys(metadata).map(k=>[k,r[k]||'']))}));
  saving=true;const controls=[...form.querySelectorAll('button,input')].filter(n=>!n.disabled);for(const n of controls)n.disabled=true;
  try{
   const result=await api('/api/metadata-bulk',{items,metadata,addTags,addCollections});
   for(const rec of result.records){const r=catalogById.get(rec.id);if(r)Object.assign(r,rec)}groups=result.groups;
   bulkSelected.clear();bulkMode=false;close();render();notice('Метаданные сохранены: '+result.records.length);$('bulkToggle').focus({preventScroll:true})
  }catch(e){feedback.textContent=e.message;saving=false;for(const n of controls)n.disabled=false}
 };
 dialog.showModal();
};
const incoming=new URLSearchParams(location.search),courseLink=incoming.get('course'),linkedCourse=catalogById.get(courseLink),planLink=incoming.get('planReading'),linkedBook=catalogByPath.get(planLink);
restorePlannerUi();syncDateFields();
if(courseLink!==null||planLink!==null){const url=new URL(location.href);url.searchParams.delete('course');url.searchParams.delete('planReading');history.replaceState(null,'',url.pathname+url.search+url.hash)}
if(planLink!==null){if(canPlanReading(linkedBook))startReadingPlan(linkedBook);else{setMode('all');notice('Материал отсутствует в каталоге или неизвестно количество страниц PDF.')}}
else if(linkedCourse?.kind==='Course')openCourse(linkedCourse);else{setMode(restoreSection());restoreCatalogUi()}catalogUiReady=true;rememberCatalogUi();
