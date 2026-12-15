// Estimate foreground reading-mode time; no idle/mouse heuristic or AI.
// The sampler never bridges a long scheduling gap (suspend, frozen tab, etc.).
export class ReadingClock{
 constructor(send){this.send=send;this.last=null;this.pending=null}
 sample(active,wall,mono,measure=null){
  const prev=this.last;this.last={active,wall,mono,measure};
  if(prev?.active){
   const elapsed=mono-prev.mono,delta=wall-prev.wall;
   if(elapsed>0&&elapsed<=2500&&delta>0&&Math.abs(delta-elapsed)<=250){
    if(this.pending&&this.pending.end_ms!==prev.wall)this.flush();
    if(!this.pending)this.pending={start_ms:prev.wall,end_ms:wall};
    else this.pending.end_ms=wall;
    if(measure&&prev.measure){
     const delta=measure.fraction-prev.measure.fraction;
     this.pending.pace_fraction??=0;this.pending.pace_moves??=0;
     if(active&&delta>0&&delta<=measure.maxStep&&this.pending.pace_fraction+delta<=1){this.pending.pace_fraction+=delta;this.pending.pace_moves++}
    }
    if(this.pending.end_ms-this.pending.start_ms>=10000)this.flush()
   }else this.flush()
  }
  if(!active)this.flush()
 }
 flush(){if(this.pending){const p=this.pending;this.pending=null;this.send(p)}}
}
export function attachReadingStats({post,identity,reading,measure=()=>null}){
 const requests=new Set();let suspended=false,failed=0,lastState='';
 const clock=new ReadingClock(interval=>{
  const id=identity();if(!id?.signature)return;
  const request=post('/api/reading-stats',{...id,action:'record',...interval},true).catch(()=>{failed++});
  requests.add(request);request.finally(()=>requests.delete(request))
 });
 function tick(forcePause=false){
  const active=forcePause!==true&&!suspended&&document.hasFocus()&&document.visibilityState==='visible'&&!document.querySelector('dialog[open]')&&reading()&&!!identity()?.signature;
  clock.sample(active,Date.now(),performance.now(),active?measure():null);
  const state=active?'reading':'paused';if(state!==lastState){lastState=state;document.body.dataset.readingTime=state}
 }
 // React immediately to menu transitions rather than counting until the next tick.
 const observer=new MutationObserver(tick);
 observer.observe(document.body,{attributes:true,attributeFilter:['class']});
 for(const node of document.querySelectorAll('#popup,#outline,#panel,.annotation-menu'))observer.observe(node,{attributes:true,attributeFilter:['hidden']});
 const dialogs=new MutationObserver(()=>tick());dialogs.observe(document.body,{attributes:true,subtree:true,attributeFilter:['open']});
 window.addEventListener('libra-reading-jump',()=>{tick(true);clock.last=null});
 window.addEventListener('libra-workspace-visibility',()=>tick());
 window.addEventListener('focus',()=>tick());
 window.addEventListener('blur',()=>tick(true));
 document.addEventListener('visibilitychange',tick);
 window.addEventListener('pagehide',()=>{suspended=true;tick()});
 window.addEventListener('pageshow',()=>{suspended=false;tick()});
 document.addEventListener('freeze',()=>{suspended=true;tick()});
 document.addEventListener('resume',()=>{suspended=false;tick()});
 setInterval(tick,1000);tick();
 return {async summary(){tick();clock.flush();await Promise.all([...requests]);const data=await post('/api/reading-stats',{...identity(),action:'summary'},false);return {...data,failed}},tick}
}
function node(tag,text='',cls=''){const e=document.createElement(tag);e.className=cls;e.textContent=text;return e}
export function readingDuration(ms){
 const seconds=Math.floor(Math.max(0,ms)/1000),minutes=Math.floor(seconds/60);
 return minutes>=60?Math.floor(minutes/60)+' ч'+(minutes%60?' '+minutes%60+' мин':''):minutes?minutes+' мин':seconds+' с'
}
export function remainingEstimate(pace,remaining){
 if(!pace||!Number.isFinite(remaining)||remaining<0||remaining>1||pace.ms<300000||pace.moves<3||pace.fraction<.005)return null;
 const ms=pace.ms/pace.fraction*remaining;return Number.isFinite(ms)&&ms<=365*86400000?ms:null
}
export async function showReadingStats(parent,tracker,position,remaining=null){
 const host=node('section','','reading-stats'),message=node('p','Загрузка статистики…','reading-stats-muted');parent.append(host);host.append(message);
 let data;
 try{data=await tracker.summary()}catch(e){if(host.isConnected)message.textContent='Не удалось загрузить: '+e.message;return}
 if(!host.isConnected)return;
 host.replaceChildren();
 const metrics=node('div','','reading-stats-metrics');
 for(const [label,value] of [['Позиция в книге',position],['Сегодня',readingDuration(data.today_ms)],['Всего в этой книге',data.has_history?readingDuration(data.total_ms):'—']]){
  const item=node('div','','reading-stats-metric');item.append(node('span',label,'reading-stats-muted'),node('strong',value));metrics.append(item)
 }
 if(remaining){for(const [label,fraction] of [['До конца раздела',remaining.chapter],['До конца книги',remaining.book]]){if(fraction==null)continue;const ms=remainingEstimate(data.pace,fraction),item=node('div','','reading-stats-metric');item.append(node('span',label,'reading-stats-muted'),node('strong',ms===null?'Мало данных':'≈ '+readingDuration(Math.round(ms/60000)*60000)));metrics.append(item)}host.append(node('p','Прогноз по измеренному продвижению в режиме чтения. Перечитывание и сложность текста могут менять темп; переходы по оглавлению не учитываются.','reading-stats-muted'))}
 host.append(metrics);
 const controls=node('div','','reading-stats-period');const title=node('h3','Время по дням');controls.append(title);const selector=node('div','','choice');controls.append(selector);host.append(controls);
 const graph=node('div','','reading-stats-days'),caption=node('p','','reading-stats-muted');host.append(caption,graph);
 function draw(n){
  const days=data.days.slice(-n),max=Math.max(1,...days.map(d=>d.ms));graph.replaceChildren();
  const sum=days.reduce((a,d)=>a+d.ms,0);caption.textContent=readingDuration(sum)+' · '+days.filter(d=>d.ms>0).length+' дней с чтением';
  for(const d of days){
   const row=node('div','','reading-stats-day'),date=d.day.slice(5).split('-').reverse().join('.');
   const track=node('div','','reading-stats-track'),fill=node('span');fill.style.width=(100*d.ms/max)+'%';track.append(fill);
   row.append(node('span',date),track,node('span',d.ms?readingDuration(d.ms):'—','reading-stats-value'));graph.append(row)
  }
  selector.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.days)===n)))
 }
 for(const n of [7,28]){const b=node('button',n+' дн.');b.type='button';b.dataset.days=String(n);b.onclick=()=>draw(n);selector.append(b)}draw(7);
 if(!data.has_history)host.append(node('p','История начнёт появляться после чтения. Старые позиции не превращаются в часы.','reading-stats-muted'));
 if(data.failed)host.append(node('p','Не удалось сохранить некоторые интервалы в этой вкладке. Время может быть неполным.','reading-stats-muted'));
 host.append(node('p','Учёт на паузе, пока открыто меню. Время считается только в видимом активном окне с текстом книги. Это оценка времени чтения, а не проверка внимания.','reading-stats-muted'))
}
