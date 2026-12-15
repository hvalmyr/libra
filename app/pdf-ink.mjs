// Signature-bound normalized SVG ink, separate from the source document.
const ns='http://www.w3.org/2000/svg',el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n};
const btn=(text,fn)=>{const b=el('button',text);b.type='button';b.onclick=fn;return b};
export function inkPoint(rect,x,y){
 if(!(rect.width>0&&rect.height>0))return null;
 const n=v=>Math.round(Math.max(0,Math.min(1,v))*100000)/100000;
 return [n((x-rect.left)/rect.width),n((y-rect.top)/rect.height)]
}
export function attachInk({stage,sheet,identity,post,ready,current,status}){
 let enabled=false,drag=null,unsaved=null,busy=false,lastPage=null,frame=0,suppress=false;
 const cache=new Map(),loads=new Map(),epochs=new Map(),roots=new WeakMap();
 const bar=el('div','','ink-toolbar');bar.hidden=true;bar.setAttribute('role','group');bar.setAttribute('aria-label','Рукописные заметки');
 function select(label,values){const e=el('select');e.setAttribute('aria-label',label);for(const [v,name] of values){const o=el('option',name);o.value=String(v);e.append(o)}return e}
 const color=select('Цвет пера',[['#2255bb','Синий'],['#bb3333','Красный'],['#20804c','Зелёный'],['#202020','Чёрный'],['#e5b337','Жёлтый'],['#fafafa','Белый']]);
 const width=select('Толщина пера',[[.0025,'Тонкое'],[.004,'Среднее'],[.007,'Толстое']]);width.value='.004';width.value='0.004';
 const feedback=el('span','','ink-feedback');feedback.setAttribute('role','status');
 const undo=btn('Отменить штрих',removeLast),retry=btn('Повторить сохранение',save),discard=btn('Отбросить штрих',()=>{if(!busy&&confirm('Отбросить несохранённый штрих?')){unsaved=null;repaint();update()}}),finish=btn('Готово',stop);
 bar.append(color,width,undo,retry,discard,finish,feedback);document.body.append(bar);
 function update(message=''){
  retry.hidden=discard.hidden=!unsaved;retry.disabled=discard.disabled=busy;undo.disabled=busy||!!unsaved||!!drag;finish.disabled=busy||!!unsaved||!!drag;
  feedback.textContent=message||(busy?'Сохранение…':unsaved?'Штрих не сохранён':'Перо · Esc — выход');
 }
 function request(page,action,extra={}){return post('/api/pdf-ink',{...identity(),page,action,...extra},false)}
 function overlay(root,page){
  let record=roots.get(root);if(record)return record;
  const svg=document.createElementNS(ns,'svg');svg.classList.add('ink-overlay');svg.setAttribute('aria-hidden','true');svg.setAttribute('preserveAspectRatio','none');
  root.append(svg);record={svg,page};roots.set(root,record);return record
 }
 function paint(root,page){
  const r=root.getBoundingClientRect();if(!(r.width>0&&r.height>0))return;
  const {svg}=overlay(root,page),h=1000*r.height/r.width;svg.setAttribute('viewBox','0 0 1000 '+h);
  const items=[...(cache.get(page)||[])];
  if(unsaved?.page===page&&!items.some(x=>x.id===unsaved.stroke.id))items.push(unsaved.stroke);
  if(drag?.page===page&&drag.root===root)items.push(drag.stroke);
  const frag=document.createDocumentFragment();
  for(const item of items){const line=document.createElementNS(ns,'polyline');line.setAttribute('points',item.points.map(([x,y])=>x*1000+','+y*h).join(' '));line.setAttribute('stroke',item.color);line.setAttribute('stroke-width',String(item.width*1000));line.setAttribute('stroke-linecap','round');line.setAttribute('stroke-linejoin','round');line.setAttribute('fill','none');line.dataset.strokeId=item.id;frag.append(line)}
  svg.replaceChildren(frag)
 }
 function visibleRoots(){return [...sheet.querySelectorAll('.pdf-page')].map(root=>({root,page:Number(root.querySelector('.textLayer')?.dataset.annotationUnit)})).filter(x=>Number.isInteger(x.page)&&x.page>=1)}
 function repaint(){for(const {root,page} of visibleRoots())paint(root,page)}
 function setCache(page,strokes){cache.delete(page);cache.set(page,strokes);while(cache.size>24)cache.delete(cache.keys().next().value)}
 function load(page,force=false){
  if(loads.has(page))return loads.get(page);
  if(cache.has(page)&&!force)return Promise.resolve(cache.get(page));
  const epoch=epochs.get(page)||0;
  const req=request(page,'get').then(r=>{if((epochs.get(page)||0)===epoch){setCache(page,r.strokes);repaint()}return cache.get(page)}).catch(e=>{status('Рукописные заметки: '+e.message);return null}).finally(()=>loads.delete(page));
  loads.set(page,req);return req
 }
 function refresh(){
  if(!ready())return;
  for(const {root,page} of visibleRoots()){
   if(!roots.has(root)){overlay(root,page);paint(root,page);load(page,true)}
  }
 }
 const observer=new MutationObserver(records=>{
  if(!records.some(r=>[...r.addedNodes].some(n=>n.nodeType===1&&(n.matches?.('.pdf-page')||n.querySelector?.('.pdf-page')))))return;
  if(!frame)frame=requestAnimationFrame(()=>{frame=0;refresh()})
 });
 observer.observe(sheet,{childList:true,subtree:true});
 function start(){
  if(!ready()||busy||unsaved)return false;enabled=true;bar.hidden=false;document.body.classList.add('ink-mode');getSelection()?.removeAllRanges();refresh();
  for(const {page} of visibleRoots())load(page,true);update();return true
 }
 function cancel(){if(drag){drag=null;repaint();update()}}
 function stop(){if(busy||unsaved){update('Сначала сохрани или отбрось штрих.');return false}cancel();enabled=false;bar.hidden=true;document.body.classList.remove('ink-mode');return true}
 function mark(page){epochs.set(page,(epochs.get(page)||0)+1)}
 async function save(){
  if(busy||!unsaved)return;busy=true;update();const pending=unsaved;mark(pending.page);
  try{const r=await request(pending.page,'put',pending.stroke);setCache(pending.page,r.strokes);unsaved=null}
  catch(e){status(e.message)}
  finally{busy=false;repaint();update(unsaved?'Не удалось сохранить. Повтори или отбрось штрих.':'Штрих сохранён')}
 }
 async function removeLast(){
  if(busy||unsaved||drag)return;
  const page=lastPage??current();busy=true;update();
  try{const strokes=await load(page,true);if(!strokes?.length)return;mark(page);const r=await request(page,'remove',{id:strokes.at(-1).id});setCache(page,r.strokes);repaint()}
  catch(e){status(e.message)}finally{busy=false;update()}
 }
 function point(ev,root){return inkPoint(root.getBoundingClientRect(),ev.clientX,ev.clientY)}
 function appendPoint(ev){
  const q=point(ev,drag.root);if(!q)return;const points=drag.stroke.points,last=points.at(-1);if(last&&last[0]===q[0]&&last[1]===q[1])return;
  if(points.length>=512)drag.stroke.points=points.filter((_,i)=>i%2===0);
  drag.stroke.points.push(q)
 }
 stage.addEventListener('pointerdown',ev=>{
  if(!enabled)return;ev.preventDefault();ev.stopImmediatePropagation();
  if(ev.button!==0||busy||unsaved||drag)return;
  const root=ev.target.closest('.pdf-page'),page=Number(root?.querySelector('.textLayer')?.dataset.annotationUnit);
  if(!root||!Number.isInteger(page))return;
  if(!cache.has(page)){load(page,true);update('Страница ещё загружается.');return}
  const q=point(ev,root);if(!q)return;
  lastPage=page;drag={root,page,pointer:ev.pointerId,stroke:{id:crypto.randomUUID(),color:color.value,width:Number(width.value),points:[q]}};
  try{stage.setPointerCapture(ev.pointerId)}catch{}paint(root,page);update()
 },true);
 stage.addEventListener('pointermove',ev=>{
  if(!drag||ev.pointerId!==drag.pointer)return;ev.preventDefault();ev.stopImmediatePropagation();
  for(const v of ev.getCoalescedEvents?.()||[])appendPoint(v);appendPoint(ev);paint(drag.root,drag.page)
 },true);
 stage.addEventListener('pointerup',ev=>{
  if(!enabled)return;ev.preventDefault();ev.stopImmediatePropagation();suppress=true;setTimeout(()=>suppress=false,250);
  if(!drag||ev.pointerId!==drag.pointer)return;
  appendPoint(ev);const {root,page,stroke}=drag;drag=null;
  if(!root.isConnected){repaint();update('Страница изменилась. Штрих отменён.');return}
  if(stroke.points.length===1){const [x,y]=stroke.points[0];stroke.points.push([x>=.99999?x-.00001:x+.00001,y])}
  unsaved={page,stroke};repaint();save()
 },true);
 stage.addEventListener('click',ev=>{if(enabled||suppress){ev.preventDefault();ev.stopImmediatePropagation()}},true);
 stage.addEventListener('pointercancel',cancel);window.addEventListener('blur',cancel);
 document.addEventListener('keydown',ev=>{if(enabled&&ev.key==='Escape'){ev.preventDefault();ev.stopImmediatePropagation();stop()}},true);
 window.addEventListener('beforeunload',ev=>{if(drag||unsaved||busy){ev.preventDefault();ev.returnValue=''}});
 return {start,stop,refresh,blocked:()=>!!drag||!!unsaved||busy,get enabled(){return enabled}}
}
