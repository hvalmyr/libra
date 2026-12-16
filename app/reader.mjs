import {annotations} from '/annotations.mjs';
import {attachInk} from '/pdf-ink.mjs';
import {previewDialog,attachLoupe,attachRegions,inWorkspace,workspaceVisible,workspaceNavigate,workspacePlan,workspaceMenu,connectWorkspace,readerPanelFocus,clearSearchHit,initialSearchQuery,revealSearchHit} from '/reader-extras.mjs';
import {attachJumpHistory} from '/reader-history.mjs';
import {attachReadingStats,showReadingStats} from '/reading-stats.mjs';
let pdfjs,info,doc,current=1,zoom='page',mode='single',generation=0,ready=false,queue=Promise.resolve(),pending=0,saveError=false,tab='toc',searchRun=0,bookmarkBusy=false;
const $=id=>document.getElementById(id), path=new URL(location.href).searchParams.get('path'), qs='?path='+encodeURIComponent(path||''), stage=$('stage'),sheet=$('sheet');
const panelFocus=readerPanelFocus(stage);
const statusText=s=>{$('saved').textContent=/^(Сохранено|Сохранение…)$/.test(s)?'':s};
let slots=[],jobs=new Map(),painted=new Set(),dimensions=new Map(),scrollTimer,scrollFrame=0,settleTimer,ignoreScroll=false,scrollDirty=false,requested=1,rendering=false;
function buttons(on){ready=on;for(const id of ['prev','next','page','zoom','mode','start','find','bookmark','zoomMinus','zoomFit','zoomPlus'])$(id).disabled=!on;$('statusToggle').disabled=!on||!info?.tracked;if(on){$('prev').disabled=current<=1;$('next').disabled=current>=doc.numPages;showStatus();showBookmark()}}
async function post(route,body,keepalive=true){const r=await fetch(route,{method:'POST',headers:{'Content-Type':'application/json','X-Library-Token':info.token},body:JSON.stringify(body),keepalive});const o=await r.json();if(!r.ok)throw Error(o.error||'Ошибка сервера');return o}
function showStatus(){const key=Object.keys(statusNames).find(k=>statusNames[k]===info.status)||'unread',b=$('statusToggle'),label='Статус: '+statusNames[key];if(b.dataset.current!==key){b.dataset.current=key;b.innerHTML=icon(statusIcons[key]);b.title=label;b.setAttribute('aria-label',label)}b.disabled=!ready||!info.tracked;const s=info.status;$('start').hidden=!info.tracked;$('start').textContent=s==='Завершено'?'Завершено':s==='В процессе'?'Завершить':'Начать чтение';$('start').disabled=!ready||s==='Завершено';if(panel==='status')$('popup').querySelectorAll('[data-status]').forEach(x=>x.setAttribute('aria-checked',String(x.dataset.status===key)))}
function persist(action='position'){
 if(!doc||!info)return Promise.resolve();
 const payload={path,page:current,pages:doc.numPages,zoom,action};scrollDirty=false;pending++;
 queue=queue.then(async()=>{try{statusText('Сохранение…');const r=await post('/api/reader-position',payload);info.status=r.status;saveError=false;statusText('Сохранено');showStatus()}catch(e){saveError=true;statusText('Не сохранено: '+e.message)}finally{pending--}});return queue
}
const readingAction=()=>info.status==='В процессе'?'read':'position';
function updatePage(n){current=n;syncMenuSlider(n,doc.numPages,1);$('menuPosition').textContent=n+' из '+doc.numPages+' стр.';$('page').value=n;$('total').textContent='/ '+doc.numPages;const pct=Math.round(n/doc.numPages*100);$('fill').style.width=(n/doc.numPages*100)+'%';$('percent').textContent=pct+'%';$('position').textContent=`${n}${mode==='spread'&&n<doc.numPages?'–'+(n+1):''} из ${doc.numPages}`;$('progress').setAttribute('aria-valuemax',doc.numPages);$('progress').setAttribute('aria-valuenow',n);updateChapter(n);$('prev').disabled=!ready||n<=1;$('next').disabled=!ready||n>=doc.numPages;showBookmark()}
function changeTheme(t){if(!['white','light','dark','black'].includes(t))t='light';document.documentElement.dataset.theme=t;$('theme').textContent=t==='dark'?'☾':'☀';try{localStorage.setItem('libra-reader-theme',t)}catch{}}
function cancelJob(job){job.cancelled=true;try{job.render?.cancel()}catch{}try{job.text?.cancel()}catch{}}
function resetRender(keep=false){clearSearchHit();generation++;for(const j of jobs.values())cancelJob(j);jobs.clear();painted.clear();slots=[];clearTimeout(scrollTimer);clearTimeout(settleTimer);cancelAnimationFrame(scrollFrame);scrollFrame=0;ignoreScroll=false;if(!keep)sheet.replaceChildren();return generation}
function clamp(n){return Math.max(1,Math.min(doc.numPages,Math.round(Number(n)||1)))}
function syncZoom(){
 const select=$('zoom');select.querySelector('[data-custom]')?.remove();
 if(![...select.options].some(o=>o.value===zoom)){const option=document.createElement('option');option.dataset.custom='1';option.value=zoom;option.textContent=zoom+'%';select.append(option)}
 select.value=zoom;$('zoomFit').textContent=zoom==='page'?'Вся':zoom==='width'?'Шир.':zoom+'%';
 $('zoomFit').title='Вся страница (0) · текущий масштаб: '+$('zoomFit').textContent;
}
function changeZoom(value){if(!doc||!ready)return;zoom=value;syncZoom();closePopup();render(current,'position',false,true)}
let zoomAdjusting=false;
async function adjustZoom(delta){
 if(!ready||!doc||zoomAdjusting)return;zoomAdjusting=true;
 try{let value=Number(zoom);if(!Number.isFinite(value)){const p=await doc.getPage(current);value=viewportFor(p).scale*100}
 changeZoom(String(Math.max(10,Math.min(500,Math.round(value)+delta))))}
 catch(e){statusText(e.message)}finally{zoomAdjusting=false}
}
$('zoomMinus').onclick=()=>adjustZoom(-10);$('zoomPlus').onclick=()=>adjustZoom(10);$('zoomFit').onclick=()=>changeZoom('page');
document.addEventListener('keydown',e=>{if(!ready||e.ctrlKey||e.altKey||e.metaKey||/INPUT|SELECT|TEXTAREA|BUTTON/.test(e.target.tagName)||getSelection()?.toString()||!['+','=','-','0'].includes(e.key))return;e.preventDefault();e.stopImmediatePropagation();if(e.key==='0')changeZoom('page');else adjustZoom(e.key==='-'?-10:10)},true);
function viewportFor(page){const unit=page.getViewport({scale:1}),cs=getComputedStyle(stage),w=Math.max(100,stage.clientWidth-parseFloat(cs.paddingLeft)-parseFloat(cs.paddingRight)-8),h=Math.max(100,stage.clientHeight-parseFloat(cs.paddingTop)-parseFloat(cs.paddingBottom)-8);const available=mode==='spread'?(w-24)/2:w;let scale=zoom==='width'?available/unit.width:zoom==='page'?Math.min(available/unit.width,h/unit.height):Number(zoom)/100;scale=Math.min(5,Math.max(.1,scale));return {scale,viewport:page.getViewport({scale})}}
function placeholder(n){const p=document.createElement('span');p.className='placeholder';p.textContent='Страница '+n;return p}
function visiblePage(){if(!slots.length)return current;const line=stage.getBoundingClientRect().top+stage.clientHeight*.40;let lo=0,hi=slots.length-1;while(lo<hi){const mid=(lo+hi)>>1;if(slots[mid].getBoundingClientRect().bottom+8<line)lo=mid+1;else hi=mid}return lo+1}
function resizeSlot(slot,w,h,n){const delta=h-slot.offsetHeight,anchor=visiblePage();slot.style.width=w+'px';slot.style.height=h+'px';if(n<anchor&&Math.abs(delta)>1)stage.scrollTop+=delta}
let ocrLanguage='rus+eng',ocrBusy=false;
try{ocrLanguage=localStorage.getItem('libra-ocr-language')||ocrLanguage}catch{}
function ocrLayer(layer,result){
 if(!result?.words?.length)return false;
 layer.classList.add('ocr-layer');layer.replaceChildren();
 const width=parseFloat(layer.parentElement.style.width),height=parseFloat(layer.parentElement.style.height),ctx=document.createElement('canvas').getContext('2d');
 for(const [i,w] of result.words.entries()){
   const span=document.createElement('span'),size=Math.max(1,w.h*height);
   span.textContent=w.text+(i===result.words.length-1?'':' ');
   span.style.left=(100*w.x)+'%';span.style.top=(100*w.y)+'%';span.style.fontSize=size+'px';
   ctx.font=size+'px sans-serif';span.style.transform='scaleX('+((w.w*width)/Math.max(1,ctx.measureText(w.text).width))+')';layer.append(span);
 }
 return true;
}
async function recognizeCurrent(){
 if(!ready||ocrBusy)return;const n=current,layer=sheet.querySelector('.textLayer[data-annotation-unit="'+n+'"]');
 if(!layer){statusText('Страница ещё загружается');return}
 if(layer.textContent.trim()){statusText('Текстовый слой уже доступен');return}
 ocrBusy=true;closePopup();statusText('Распознавание страницы '+n+'…');
 try{const r=await post('/api/ocr-page',{path,page:n,action:'recognize',language:ocrLanguage});
 const visible=sheet.querySelector('.textLayer[data-annotation-unit="'+n+'"]');
 if(visible&&!visible.textContent.trim())ocrLayer(visible,r.result);
 annotationUI.refresh();statusText(r.result?.words?.length?'Текст распознан':'Текст не найден');if(current===n&&r.result?.words?.length)$('message').textContent='';
 }catch(e){statusText(e.message)}finally{ocrBusy=false}
}
function pdfLocation(){
 if(!ready||rendering||!doc)return null;
 const root=sheet.querySelector('.textLayer[data-annotation-unit="'+current+'"]')?.parentElement;
 if(!root)return null;
 const r=root.getBoundingClientRect(),s=stage.getBoundingClientRect();
 return {page:current,y:(s.top-r.top)/Math.max(1,r.height),x:(s.left-r.left)/Math.max(1,r.width)}
}
const jumpHistory=attachJumpHistory({
 capture:pdfLocation,equal:(a,b)=>a.page===b.page&&Math.abs(a.y-b.y)<.002&&Math.abs(a.x-b.x)<.002,
 restore:async p=>{
  await render(p.page,'position');
  const seq=generation,root=await pdfPageElement(p.page);
  if(!root||seq!==generation||current!==p.page)return false;
  const r=root.getBoundingClientRect(),s=stage.getBoundingClientRect();
  stage.scrollTop+=r.top-s.top+p.y*r.height;stage.scrollLeft+=r.left-s.left+p.x*r.width;
  return true
 },error:e=>statusText(e.message)
});
async function jumpPage(n,action=readingAction()){
 if(!doc||!ready||rendering)return false;
 n=clamp(n);
 return jumpHistory.jump(async()=>{
  await render(n,action);
  const seq=generation,root=await pdfPageElement(n);
  return !!root&&seq===generation&&current===n
 })
}
async function showSearchPage(n,query){
 const seq=generation,end=Date.now()+5000;
 while(Date.now()<end&&seq===generation&&current===n){
  const layer=sheet.querySelector('.textLayer[data-annotation-unit="'+n+'"]');
  if(layer&&painted.has(n)){
   if(revealSearchHit(layer,query,stage))return true;
   break
  }
  await new Promise(r=>setTimeout(r,60))
 }
 if(seq===generation&&current===n)statusText('Страница открыта; совпадение в отображаемом тексте не найдено.');
 return false
}
async function pdfPageElement(n){
 const end=Date.now()+5000;
 while(Date.now()<end){const layer=sheet.querySelector('.textLayer[data-annotation-unit="'+n+'"]');if(layer)return layer.parentElement;await new Promise(r=>setTimeout(r,60))}
 return null
}
async function followPdfLink(dest){
 if(!ready||rendering||jumpHistory.busy)return false;
 return jumpHistory.jump(async()=>{try{const d=typeof dest==='string'?await doc.getDestination(dest):dest;if(!Array.isArray(d)||!d.length)return false;
 const page=typeof d[0]==='number'?d[0]+1:1+await doc.getPageIndex(d[0]);if(!Number.isInteger(page)||page<1||page>doc.numPages)return false;
 await render(page,readingAction());
 const seq=generation,destRoot=await pdfPageElement(page);if(!destRoot||seq!==generation||current!==page)return false;
 const targetPage=await doc.getPage(page);if(seq!==generation||current!==page)return false;const viewport=viewportFor(targetPage).viewport,kind=d[1]?.name;
 if(typeof viewport.convertToViewportPoint==='function'){
   const x=kind==='XYZ'?d[2]:kind==='FitR'?d[2]:null,y=kind==='XYZ'?d[3]:kind==='FitH'||kind==='FitBH'?d[2]:kind==='FitR'?d[5]:null;
   const box=targetPage.view;
   if((Number.isFinite(x)||Number.isFinite(y))&&Array.isArray(box)){const point=viewport.convertToViewportPoint(Number.isFinite(x)?x:box[0],Number.isFinite(y)?y:box[3]),r=destRoot.getBoundingClientRect(),s=stage.getBoundingClientRect();if(Number.isFinite(y))stage.scrollTop+=r.top+point[1]-s.top-16;if(Number.isFinite(x))stage.scrollLeft+=r.left+point[0]-s.left-16}
 }
 return true
 }catch(e){statusText('Ссылка недоступна: '+e.message);return false}})
}
async function previewPdfLink(dest){
 try{
  const d=typeof dest==='string'?await doc.getDestination(dest):dest;if(!Array.isArray(d)||!d.length)return;
  const n=Number.isInteger(d[0])?d[0]+1:1+await doc.getPageIndex(d[0]);if(n<1||n>doc.numPages)return;
  const {dialog,body}=previewDialog('Внутренняя ссылка · PDF '+n,()=>followPdfLink(dest));
  body.textContent='Загрузка страницы…';let job;
  dialog.addEventListener('close',()=>{try{job?.cancel()}catch{}},{once:true});
  const page=await doc.getPage(n);if(!dialog.open)return;
  const unit=page.getViewport({scale:1}),v=page.getViewport({scale:Math.min(2,1200/Math.max(unit.width,unit.height))}),canvas=document.createElement('canvas');
  canvas.width=Math.max(1,Math.floor(v.width));canvas.height=Math.max(1,Math.floor(v.height));body.replaceChildren(canvas);
  job=page.render({canvas,viewport:v});try{await job.promise}catch(e){if(dialog.open)body.textContent=e.message}
 }catch(e){statusText(e.message)}
}
async function pdfLinks(page,viewport,wrap){
 if(typeof page.getAnnotations!=='function'||typeof viewport.convertToViewportRectangle!=='function')return;
 try{const links=await page.getAnnotations({intent:'display'});for(const a of links){
 if(a.subtype!=='Link'||!a.dest||!Array.isArray(a.rect))continue;
 const r=viewport.convertToViewportRectangle(a.rect),left=Math.min(r[0],r[2]),top=Math.min(r[1],r[3]),width=Math.abs(r[2]-r[0]),height=Math.abs(r[3]-r[1]);
 if(![left,top,width,height].every(Number.isFinite)||width<=0||height<=0)continue;
 const b=document.createElement('button');b.className='pdf-internal-link';b.title='Перейти по внутренней ссылке';b.setAttribute('aria-label',b.title);b.title+=' · Shift+клик: предпросмотр';Object.assign(b.style,{left:left+'px',top:top+'px',width:width+'px',height:height+'px'});b.onclick=e=>{e.stopPropagation();if(!getSelection()?.toString().trim())e.shiftKey?previewPdfLink(a.dest):followPdfLink(a.dest)};wrap.append(b);
 }}catch{}
}
async function paint(n,target,seq){
 const job={cancelled:false};jobs.set(n,job);const active=()=>!job.cancelled&&seq===generation&&jobs.get(n)===job;
 try{
  const page=await doc.getPage(n);if(!active())return false;
  const {scale,viewport}=viewportFor(page);dimensions.set(n,{w:viewport.width,h:viewport.height,scale});
  const wrap=document.createElement('div');wrap.className='pdf-page';wrap.style.width=viewport.width+'px';wrap.style.height=viewport.height+'px';wrap.style.setProperty('--scale-factor',String(scale));wrap.style.setProperty('--user-unit',String(page.userUnit||1));wrap.style.setProperty('--total-scale-factor',String(scale*(page.userUnit||1)));wrap.style.setProperty('--scale-round-x','1px');wrap.style.setProperty('--scale-round-y','1px');
  const canvas=document.createElement('canvas'),layer=document.createElement('div');layer.className='textLayer';layer.dataset.annotationUnit=String(n);layer.setAttribute('aria-label','Текст страницы '+n);const ratio=Math.min(devicePixelRatio||1,2,Math.sqrt(12e6/(viewport.width*viewport.height)));canvas.width=Math.max(1,Math.floor(viewport.width*ratio));canvas.height=Math.max(1,Math.floor(viewport.height*ratio));canvas.style.width=viewport.width+'px';canvas.style.height=viewport.height+'px';wrap.append(canvas,layer);
  job.render=page.render({canvas,viewport,transform:ratio!==1?[ratio,0,0,ratio,0,0]:null});await job.render.promise;if(!active())return false;
  const offscreen=mode==='continuous'?document.createElement('div'):null;if(offscreen){offscreen.className='render-staging';offscreen.append(wrap);document.body.append(offscreen);job.staging=offscreen}else target.replaceChildren(wrap);
  try{job.text=new pdfjs.TextLayer({textContentSource:page.streamTextContent(),container:layer,viewport});await job.text.render();if(!active())return false;if(mode==='single')$('message').textContent=layer.textContent.trim()?'':'На этой странице нет извлекаемого текста. Для Yomitan потребуется OCR.'}catch(e){if(!active())return false;if(mode==='single')$('message').textContent='Текстовый слой недоступен: '+e.message}
  if(active()&&!layer.textContent.trim()){
   try{const cached=await post('/api/ocr-page',{path,page:n,action:'cached'});if(active()&&ocrLayer(layer,cached.result)&&mode==='single')$('message').textContent=''}catch{}
  }
  if(active())await pdfLinks(page,viewport,wrap);
  if(active()){if(mode==='continuous'){resizeSlot(target,viewport.width,viewport.height,n);target.replaceChildren(wrap)}painted.add(n);return true}return false;
 }catch(e){if(active()){if(mode!=='continuous')$('message').textContent='Не удалось отобразить страницу: '+e.message;else{const b=document.createElement('button');b.textContent='Повторить загрузку страницы '+n;b.onclick=()=>{painted.delete(n);paint(n,target,generation)};target.replaceChildren(b);painted.add(n)}}return false}
 finally{job.staging?.remove();if(jobs.get(n)===job)jobs.delete(n)}
}
function maintainWindow(){if(mode!=='continuous'||!ready||rendering||!slots.length)return;const n=visiblePage(),want=new Set();for(let i=Math.max(1,n-3);i<=Math.min(doc.numPages,n+3);i++)want.add(i);
 for(const [i,j] of jobs)if(Math.abs(i-n)>5){cancelJob(j);jobs.delete(i);slots[i-1]?.replaceChildren(placeholder(i))}
 const selection=getSelection(),range=selection?.rangeCount&&!selection.isCollapsed?selection.getRangeAt(0):null;
 for(const i of painted)if(Math.abs(i-n)>5&&!(range&&Math.abs(i-n)<=12&&range.intersectsNode(slots[i-1]))){slots[i-1]?.replaceChildren(placeholder(i));painted.delete(i)}
 // At most two simultaneous canvas renders; prioritize the visible page.
 for(const i of [...want].sort((a,b)=>Math.abs(a-n)-Math.abs(b-n)))if(jobs.size<2&&!jobs.has(i)&&!painted.has(i))paint(i,slots[i-1],generation).finally(()=>{if(mode==='continuous'&&ready)requestAnimationFrame(maintainWindow)});
}
function jumpSlot(n){const el=slots[n-1];if(!el)return;stage.scrollTop+=el.getBoundingClientRect().top-stage.getBoundingClientRect().top-parseFloat(getComputedStyle(stage).paddingTop);}
async function render(n,action='position',reset=true,rebuild=false){
 if(!doc)return;n=clamp(n);clearSearchHit();
 if(mode==='continuous'&&slots.length&&!rebuild){ignoreScroll=true;updatePage(n);jumpSlot(n);maintainWindow();clearTimeout(settleTimer);settleTimer=setTimeout(()=>{ignoreScroll=false},180);persist(action);return}
 const wasReady=ready,seq=resetRender(true);rendering=true;requested=n;if(!wasReady){buttons(false);$('message').textContent='Загрузка страницы…';}
 if(mode==='continuous'){
  try{const p=await doc.getPage(n);if(seq!==generation)return;const {viewport}=viewportFor(p);const frag=document.createDocumentFragment();for(let i=1;i<=doc.numPages;i++){const el=document.createElement('div');el.className='page-slot';el.style.width=viewport.width+'px';el.style.height=viewport.height+'px';el.append(placeholder(i));slots.push(el);frag.append(el)}sheet.classList.add('continuous');sheet.replaceChildren(frag);rendering=false;$('message').textContent='';updatePage(n);ignoreScroll=true;jumpSlot(n);buttons(true);maintainWindow();clearTimeout(settleTimer);settleTimer=setTimeout(()=>{ignoreScroll=false},200);persist(action)}catch(e){if(seq===generation){rendering=false;$('message').textContent=e.message;buttons(true)}}return;
 }
 const staging=document.createElement('div');staging.className='render-staging';document.body.append(staging);let ok=false;
 try{if(mode==='spread'){const first=document.createElement('div'),second=document.createElement('div');staging.append(first);if(n<doc.numPages)staging.append(second);const results=await Promise.all([paint(n,first,seq),...(n<doc.numPages?[paint(n+1,second,seq)]:[])]);ok=results.every(Boolean)}else ok=await paint(n,staging,seq);
 if(seq!==generation)return;
 if(ok){if(mode==='spread')$('message').textContent='';sheet.classList.remove('continuous');sheet.replaceChildren(...staging.childNodes);updatePage(n);if(reset)stage.scrollTo(0,0);persist(action)}else $('message').textContent='Не удалось отобразить страницу. Повторите попытку.';
 }finally{staging.remove();if(seq===generation){rendering=false;requested=current;buttons(true);ink.refresh()}}
}
stage.addEventListener('scroll',()=>{if(mode!=='continuous'||!ready||rendering)return;if(!scrollFrame)scrollFrame=requestAnimationFrame(()=>{scrollFrame=0;maintainWindow();if(ignoreScroll)return;const n=visiblePage();if(n===current)return;updatePage(n);scrollDirty=true;clearTimeout(scrollTimer);scrollTimer=setTimeout(()=>persist(readingAction()),450)})},{passive:true});
function setMode(m){if(m==='continuous'&&doc.numPages>5000){statusText('Для PDF более 5000 страниц доступен постраничный режим.');$('mode').value=mode;return}mode=m;$('mode').value=m;try{localStorage.setItem('libra-reader-mode',m)}catch{}render(current,'position',true,true)}
async function gotoDest(dest){return followPdfLink(dest)}
const tocEntries=[];
// Pure, bounded heading extraction. PDF coordinates are in document units, not screen pixels.
function outlineLines(items){
 const lines=[];let line=null;
 for(const i of items.slice(0,20000)){
  const text=String(i.str||'').trim(),t=i.transform;
  if(!text||!Array.isArray(t)||t.length!==6||!t.every(Number.isFinite))continue;
  const size=Math.hypot(t[2],t[3])||Math.abs(i.height||0),x=t[4],y=t[5];
  if(!Number.isFinite(size)||size<=0||Math.abs(t[1])>size*.2)continue;
  if(!line||Math.abs(line.y-y)>Math.max(1,size*.25)||x<line.x-2||Math.abs(size-line.size)>Math.max(1,line.size*.2)||x-line.right>size*3){
   line={title:text,size,x,y,right:x+(Number(i.width)||0),bold:/bold|black|demi|heavy/i.test(i.fontName||'')};lines.push(line)
  }else{line.title+=' '+text;line.right=x+(Number(i.width)||0);line.bold||=/bold|black|demi|heavy/i.test(i.fontName||'')}
  if(i.hasEOL)line=null
 }return lines
}
function ocrOutlineLines(words){
 const sorted=words.slice(0,10000).sort((a,b)=>a.y-b.y||a.x-b.x),rows=[];
 for(const w of sorted){if(!w.text||!Number.isFinite(w.h)||w.h<=0)continue;let r=rows.at(-1);
  if(!r||Math.abs(w.y-r.y)>Math.max(.003,r.size*.45)){r={y:w.y,size:w.h,parts:[]};rows.push(r)}r.parts.push(w)}
 return rows.map(r=>({title:r.parts.sort((a,b)=>a.x-b.x).map(w=>w.text).join(' '),size:r.size,bold:false}))
}
function outlineCandidates(lines,page){
 const weight=new Map();for(const l of lines){const size=Math.round(l.size*1000)/1000;weight.set(size,(weight.get(size)||0)+Math.min(300,l.title.length))}
 const body=[...weight].sort((a,b)=>b[1]-a[1])[0]?.[0]||0;
 return lines.filter(l=>{
  const t=l.title.trim();if(t.length<3||t.length>160||! /\p{L}/u.test(t)||/\.{3,}|\s\d+\s*$/.test(t)&&/\.{2,}/.test(t))return false;
  const numbered=/^(?:глава|часть|раздел|лекция|chapter|part|section|lecture)\s+(?:\d+|[ivxlcdm]+|[а-яa-z])(?:[\s.:—–-]|$)/iu.test(t)||/^(?:§\s*)?\d+(?:\.\d+){1,4}\.?\s+\p{L}/u.test(t);
  const named=/^(?:введение|предисловие|заключение|послесловие|приложение(?:\s+[а-яa-z0-9]+)?|introduction|preface|conclusion|appendix(?:\s+[a-z0-9]+)?)$/iu.test(t);
  const big=body>0&&l.size>=body*1.22;
  return numbered||named||((big||l.bold&&l.size>=body*1.08)&&!/[.!?;]$/.test(t)&&t.split(/\s+/).length<=16)
 }).slice(0,40).map(l=>({title:l.title.trim().replace(/\s+/g,' '),page}))
}
function cleanOutlineCandidates(entries){
 const pages=new Map();for(const e of entries){const k=e.title.toLocaleLowerCase();if(!pages.has(k))pages.set(k,new Set());pages.get(k).add(e.page)}
 const seen=new Set();return entries.filter(e=>{const key=e.title.toLocaleLowerCase(),id=e.page+'|'+key;if(seen.has(id)||pages.get(key).size>2)return false;seen.add(id);return true}).slice(0,1000)
}

function printedPage(value){
 const s=String(value||'').trim();
 if(/^[1-9]\d{0,5}$/.test(s))return {kind:'arabic',n:Number(s),label:s};
 const r=s.toUpperCase();if(!r||!/^M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$/.test(r))return null;
 const m={I:1,V:5,X:10,L:50,C:100,D:500,M:1000};let n=0;
 for(let i=0;i<r.length;i++)n+=m[r[i]]<(m[r[i+1]]||0)?-m[r[i]]:m[r[i]];
 return {kind:'roman',n,label:r};
}
function contentsPageTokens(items,viewport){
 const w=viewport.width,h=viewport.height;if(!(w>0&&h>0))return [];
 const point=(x,y)=>viewport.convertToViewportPoint?viewport.convertToViewportPoint(x,y):[x,h-y];
 return items.slice(0,20000).flatMap(i=>{
  if(!i.str?.trim()||!Array.isArray(i.transform)||i.transform.length!==6||!i.transform.every(Number.isFinite))return [];
  const t=i.transform,[x,y]=point(t[4],t[5]),size=Math.hypot(t[2],t[3]),width=Math.abs(Number(i.width)||0);
  const [right,ry]=point(t[4]+width,t[5]);if(Math.abs(ry-y)>Math.max(3,size)||size<=0)return [];
  return [{text:i.str.trim(),x:Math.min(x,right)/w,right:Math.max(x,right)/w,y:y/h,h:size/h}];
 });
}
function contentsOCRTokens(words){
 return words.slice(0,10000).filter(w=>typeof w.text==='string'&&w.text.trim()&&[w.x,w.y,w.w,w.h].every(Number.isFinite)&&w.h>0).map(w=>({text:w.text.trim(),x:w.x,right:w.x+w.w,y:w.y+w.h*.8,h:w.h}));
}
function contentsRows(tokens){
 const rows=[];
 for(const t of tokens.filter(t=>[t.x,t.right,t.y,t.h].every(Number.isFinite)&&t.h>0).sort((a,b)=>a.y-b.y||a.x-b.x)){
  let row=rows.at(-1);
  if(!row||Math.abs(t.y-row.y)>Math.max(.002,Math.min(t.h,row.h)*.42)){row={y:t.y,h:t.h,parts:[]};rows.push(row)}
  row.parts.push(t);row.h=Math.max(row.h,t.h);
 }
 return rows.map(r=>({...r,parts:r.parts.sort((a,b)=>a.x-b.x)}));
}
function contentsEntries(tokens){
 const rows=contentsRows(tokens),candidates=[];
 for(const row of rows)for(const t of row.parts){
  const standalone=printedPage(t.text),tail=t.text.match(/^(.+?)(?:\.{2,}|\s+)([1-9]\d{0,5}|[IVXLCDMivxlcdm]+)$/u);
  if(standalone)candidates.push({row,t,label:standalone.label,right:t.right,x:t.x,combined:false});
  else if(tail&&printedPage(tail[2])&&/\p{L}/u.test(tail[1])&&(!/^(?:часть|part|book|том|глава|chapter|раздел|section)\s*$/iu.test(tail[1].trim()))&&( /\.{2,}|\s{2,}/.test(t.text)||/^\d+$/.test(tail[2]))){
   const x=t.right-(t.right-t.x)*tail[2].length/Math.max(1,t.text.length);
   candidates.push({row,t,label:printedPage(tail[2]).label,right:t.right,x,combined:true,title:tail[1].replace(/[.\s…]+$/u,'').trim()});
  }
 }
 // Right-aligned page-number columns must recur on distinct lines.
 const clusters=[];
 for(const c of candidates.filter(c=>c.right>.18).sort((a,b)=>a.right-b.right)){
  let g=clusters.at(-1);if(!g||Math.abs(c.right-g.right)>.022){g={right:c.right,items:[]};clusters.push(g)}g.items.push(c);g.right=g.items.reduce((s,v)=>s+v.right,0)/g.items.length;
 }
 const columns=clusters.filter(g=>new Set(g.items.filter(c=>c.combined||c.row.parts.some(t=>t!==c.t&&t.right<c.x-.012&&/\p{L}/u.test(t.text))).map(c=>c.row)).size>=2);
 // A sparse single-page contents can still be parsed when the number is visibly separated.
 if(!columns.length){const one=clusters.filter(g=>g.items.some(c=>c.combined||c.row.parts.some(t=>t!==c.t&&t.right<c.x-.04&&/\p{L}/u.test(t.text)))).sort((a,b)=>b.right-a.right)[0];if(one)columns.push(one)}
 const result=[];
 for(let col=0;col<columns.length;col++){
  const g=columns[col],left=col?columns[col-1].right+.018:0,right=g.right+.025,local=[];let pending=null;
  for(const row of rows){
   const parts=row.parts.filter(t=>t.x>=left-.004&&t.right<=right+.01),match=g.items.find(c=>c.row===row&&parts.includes(c.t));
   if(!parts.length)continue;
   const titleParts=match?parts.filter(t=>t!==match.t&&t.x<match.x):parts;
   let title=titleParts.map(t=>t.text).join(' ').replace(/[.\s…]+$/u,'').trim();
   if(match?.combined)title=(title+' '+match.title).trim();
   const x=titleParts[0]?.x??match?.t.x??parts[0].x;
   if(/^(?:оглавление|содержание|contents|table of contents)$/iu.test(title)||!/\p{L}/u.test(title)){pending=null;continue}
   if(!match){
    if(/^(?:часть|part|book|том)\s+/iu.test(title)){local.push({title,printed:'',x,group:true});pending=null}
    else pending={title,x,y:row.y,h:row.h};
    continue;
   }
   if(!match.combined&&!titleParts.some(t=>t.right<match.x-.006)){pending=null;continue}
   if(pending&&row.y-pending.y<Math.max(.035,2.4*Math.max(row.h,pending.h))&&pending.x<=x+.035&&pending.title.length+title.length<250){
    title=pending.title+' '+title;local.push({title:title.slice(0,250),printed:match.label,x:pending.x});pending=null;
   }else{local.push({title:title.slice(0,250),printed:match.label,x});pending=null}
  }
  const base=Math.min(...local.map(e=>e.x));let group=false;
  for(const e of local){if(e.group){group=true;result.push({title:e.title,printed:'',level:0});continue}const delta=e.x-base;result.push({title:e.title,printed:e.printed,level:Math.min(3,Math.max(group?1:0,delta>.055?2:delta>.018?1:0))})}
 }
 const seen=new Set();return result.filter(e=>{const key=e.title+'|'+e.printed;if(seen.has(key))return false;seen.add(key);return true}).slice(0,1000);
}
function parseContentsPages(value,max){
 const pages=new Set();for(const part of String(value).split(/[,;\s]+/).filter(Boolean)){
  const m=part.match(/^(\d+)(?:[-–—](\d+))?$/);if(!m)throw Error('Укажи номера PDF через запятую или диапазон, например 18-19, 21.');
  const a=Number(m[1]),b=Number(m[2]||m[1]);if(a<1||b<a||b>max||b-a>=40)throw Error('Некорректный диапазон страниц (до 40 за запуск).');
  for(let n=a;n<=b;n++){pages.add(n);if(pages.size>40)throw Error('До 40 страниц за запуск.')}
 }if(!pages.size)throw Error('Укажи страницы оглавления.');return [...pages].sort((a,b)=>a-b);
}
function printedAnchor(printed,pdf,kind,max){
 const a=String(printed).trim(),b=String(pdf).trim();
 if(!a&&!b)return null;
 const p=printedPage(a),n=Number(b);
 if(!p||p.kind!==kind||!b||!Number.isInteger(n)||n<1||n>max)throw Error('Укажи оба номера одной страницы: на самой странице книги и в PDF.');
 return n-p.n+1;
}
function mapPrintedPage(label,labels,arabic,roman,max){
 const p=printedPage(label);if(!p)return null;
 const anchor=p.kind==='roman'?roman:arabic;
 if(anchor!==null){const n=anchor+p.n-1;return n>=1&&n<=max?n:null}
 const matches=[];if(Array.isArray(labels))labels.forEach((v,i)=>{const a=printedPage(v);if(a&&a.kind===p.kind&&a.n===p.n)matches.push(i+1)});
 return matches.length===1?matches[0]:null;
}

// Fast candidate detection, separate from recognition and page mapping.
function contentsSearchPages(max){
 return [...new Set([...Array.from({length:Math.min(40,max)},(_,i)=>i+1),...Array.from({length:Math.min(20,max)},(_,i)=>max-i)])].sort((a,b)=>a-b)
}
function scoreContentsPage(tokens,max){
 const rows=contentsRows(tokens.slice(0,2400)),text=rows.map(r=>r.parts.map(t=>t.text).join(' ').trim());
 const heading=/^(?:оглавление|содержание|contents|table of contents|índice(?: general)?|contenido|inhaltsverzeichnis|sommaire|table des matières|indice|sommario|spis treści|satura rādītājs|目录|目次)(?:\s*[:.]|\s*$)/iu;
 const negative=/^(?:предметный указатель|именной указатель|алфавитный указатель|библиография|список литературы|references|bibliography|(?:subject|author|name|alphabetical) index|index|register|bibliographie|références|índice alfabético)(?:\s*[:.]|\s*$)/iu;
 const named=text.slice(0,10).some(v=>heading.test(v)),excluded=text.slice(0,10).some(v=>negative.test(v));
 const entries=contentsEntries(tokens.slice(0,2400)),numbered=entries.filter(e=>printedPage(e.printed)&&printedPage(e.printed).n<=max);
 const n=numbered.length,ratio=n/Math.max(1,text.length);
 let comparable=0,ascending=0;
 for(let i=1;i<n;i++){const a=printedPage(numbered[i-1].printed),b=printedPage(numbered[i].printed);if(a.kind===b.kind){comparable++;if(b.n>=a.n)ascending++}}
 const leaders=text.filter(v=>/(?:\.{2,}|…{2,})\s*(?:\d+|[IVXLCDM]+)\s*$/iu.test(v)).length;
 const paragraphs=text.filter(v=>v.length>100&&!/(?:\.{2,}|…{2,})\s*\d+\s*$/.test(v)).length;
 let score=(named?35:0)+(n>=4?25:n>=2?15:0)+(comparable>=2&&ascending/comparable>=.8?15:0)+(leaders>=2?10:0)+(n>=3&&ratio>=.35?10:0)-(paragraphs>=3&&ratio<.3?20:0)-(excluded?50:0);
 // A bare heading on a cover or a running header cannot be the only evidence.
 const candidate=!excluded&&((named&&n>=2&&score>=45)||(n>=4&&ratio>=.30&&score>=40));
 const reasons=[...(named?['заголовок оглавления']:[]),...(n?[n+' строк с номерами']:[]),...(leaders>=2?['точечные лидеры']:[]),...(excluded?['указатель / библиография']:[])];
 return {score,candidate,continuation:!excluded&&n>=2&&ratio>=.30&&score>=15,numbered:n,heading:named,reasons,preview:numbered.slice(0,3).map(e=>e.title+' · '+e.printed),empty:tokens.length===0}
}
function groupContentsCandidates(results){
 const sorted=[...results].sort((a,b)=>a.page-b.page),groups=[];
 // Include only directly adjacent plausible continuation pages, not isolated weak hits.
 for(let i=0;i<sorted.length;i++){
  if(!sorted[i].candidate&&!sorted[i].continuation)continue;
  const start=i,group=[sorted[i]];
  while(i+1<sorted.length&&sorted[i+1].page===sorted[i].page+1&&(sorted[i+1].candidate||sorted[i+1].continuation)&&!sorted[i+1].heading)group.push(sorted[++i]);
  if(group.some(x=>x.candidate)&&group.length<=40)groups.push({pages:group,score:Math.max(...group.map(x=>x.score))+Math.min(15,group.length*3)});
 }
 return groups.sort((a,b)=>b.score-a.score||a.pages[0].page-b.pages[0].page).slice(0,5)
}

// Conservative heading evidence, not proof of a section's exact starting page.
function normalizeDestinationTitle(value){
 return String(value||'').normalize('NFKC').toLowerCase().replace(/ё/g,'е').replace(/[\p{P}]/gu,c=>['-','/','\\','_','%','§','‐','–','—'].includes(c)?c:' ').replace(/\s+/g,' ').trim()
}
function destinationPageIndex(tokens,max){
 const limited=tokens.slice(0,2400),rows=contentsRows(limited).filter(r=>r.y>=.025&&r.y<=.94);
 if(!rows.length)return {readable:false,headings:new Set(),contents:false};
 const heights=rows.map(r=>r.h).sort((a,b)=>a-b),median=heights[Math.floor(heights.length/2)]||.01;
 const lines=rows.map(r=>({text:r.parts.map(p=>p.text).join(' ').trim(),y:r.y,h:r.h}));
 const headings=new Set();
 const toc=scoreContentsPage(limited,max);
 // A detected contents/index page is not evidence that the actual chapter starts there.
 const excluded=toc.candidate||toc.reasons.includes('указатель / библиография');
 if(!excluded)for(let i=0;i<lines.length;i++){
  const first=lines[i];
  const numbered=/^(?:глава|часть|раздел|лекция|chapter|part|section|lecture|§)\b/iu.test(first.text)||/^(?:глава|часть|раздел|лекция)\s/iu.test(first.text)||/^\d+(?:\.\d+){1,4}\.?\s+\p{L}/u.test(first.text);
  if(!(i<20&&first.y<.65||first.h>=median*1.22||numbered))continue;
  if(/\.{2,}\s*(?:\d+|[IVXLCDM]+)\s*$/iu.test(first.text))continue;
  let text=first.text;
  for(let n=0;n<3&&i+n<lines.length;n++){
   if(n){const a=lines[i+n-1],next=lines[i+n];if(next.y-a.y>Math.max(.035,2.4*Math.max(a.h,next.h))||/\.{2,}\s*(?:\d+|[IVXLCDM]+)\s*$/iu.test(next.text))break;text+=' '+next.text}
   if(text.length>300)break;
   const norm=normalizeDestinationTitle(text);
   if(norm&&/\p{L}/u.test(norm))headings.add(norm)
  }
 }
 return {readable:lines.some(l=>/\p{L}/u.test(l.text)),headings,contents:excluded}
}
function destinationWindow(page,max){
 if(!Number.isInteger(page)||page<1||page>max)return [];
 return [page,page-1,page+1,page-2,page+2].filter(n=>n>=1&&n<=max)
}
function classifyDestination(title,page,max,indexes){
 const norm=normalizeDestinationTitle(title),window=destinationWindow(page,max);
 if(!norm||!/\p{L}/u.test(norm)||!window.length)return {kind:'invalid',matches:[],missing:0};
 const matches=[],missing=window.filter(n=>!indexes.get(n)?.readable).length;
 for(const n of window)if(indexes.get(n)?.headings.has(norm))matches.push(n);
 matches.sort((a,b)=>a-b);
 if(matches.length>1)return {kind:'ambiguous',matches,missing};
 if(matches[0]===page)return {kind:'match',matches,missing};
 if(matches.length)return {kind:'near',matches,missing};
 return {kind:indexes.get(page)?.readable?'unmatched':'unreadable',matches,missing}
}

let generatedEntries=null,outlineBusy=false,outlineRun=0,markedContents=new Set(),hasNativeOutline=false;
const outlineRequest=(action,entries,expected,extra={})=>post('/api/generated-outline',{path,signature:info.sourceSignature,pages:doc.numPages,action,...(entries===undefined?{}:{entries}),...(expected===undefined?{}:{expected}),...extra},action==='draft-put'&&JSON.stringify(extra).length<12000);
let storedDraft=null,draftLatest=null,draftSaved=null,draftBase=null,draftWriting=null,draftTimer=null,draftError='';
function draftStatus(){
 const message=draftError?'Не удалось сохранить черновик: '+draftError:draftLatest!==draftSaved?'Сохранение черновика…':'Черновик сохранён на устройстве';
 for(const n of $('toc').querySelectorAll('.outline-draft-status'))n.textContent=message;
}
function draftStatusLine(){const n=el('p','','empty outline-draft-status');n.setAttribute('role','status');return n}
function draftSnapshot(stage,entries,message,anchors={}){
 return {stage,entries:entries.map(e=>({title:String(e.title||'').slice(0,250),level:Number(e.level)||0,...(e.printed?{printed:e.printed}:{}),...(stage==='editor'?{page:Number.isInteger(e.page)&&e.page>=0&&e.page<=1000000?e.page:null}:{})})),anchors,message:String(message||'').slice(0,2000)};
}
function queueDraft(payload,immediate=false){
 if(!draftLatest)draftBase=generatedEntries===null?null:generatedEntries.map(e=>({...e}));
 if(JSON.stringify(payload)!==JSON.stringify(draftLatest))draftLatest=payload;
 draftStatus();clearTimeout(draftTimer);
 if(immediate)flushDraft();else draftTimer=setTimeout(flushDraft,300)
}
async function flushDraft(){
 clearTimeout(draftTimer);draftTimer=null;
 if(draftWriting)return draftWriting;
 if(draftLatest===draftSaved)return true;
 draftWriting=(async()=>{
  while(draftLatest!==draftSaved){
   const snapshot=draftLatest;
   try{
    const result=await outlineRequest('draft-put',undefined,draftBase,{draft_revision:storedDraft?.revision??null,draft:snapshot});
    storedDraft=result.draft;draftSaved=snapshot;draftError=''
   }catch(e){draftError=e.message;draftStatus();return false}
   draftStatus()
  }
  return true
 })();
 try{return await draftWriting}finally{draftWriting=null}
}
function clearDraft(){clearTimeout(draftTimer);storedDraft=draftLatest=draftSaved=draftBase=null;draftError=''}
async function resumeOutlineDraft(){
 if(outlineBusy||!draftLatest)return;
 const payload=draftLatest;outlineBusy=true;
 try{
  if(payload.stage==='editor')editGeneratedOutline(payload.entries,payload.message);
  else{let labels=null;try{labels=await doc.getPageLabels()}catch{}showContentsMapping(payload.entries,labels,payload.message,undefined,payload.anchors)}
 }finally{outlineBusy=false}
}
async function discardOutlineDraft(){
 if(outlineBusy||!draftLatest||!confirm('Удалить черновик? Принятое оглавление останется без изменений.'))return;
 outlineBusy=true;
 try{
  clearTimeout(draftTimer);if(draftWriting)await draftWriting;
  if(storedDraft)await outlineRequest('draft-remove',undefined,undefined,{draft_revision:storedDraft.revision});
  else if(draftError)throw Error('Не удалось проверить сохранённый черновик. Открой книгу заново.');
  clearDraft();displayGeneratedOutline('Черновик удалён.')
 }catch(e){draftError=e.message;draftStatus();statusText(e.message)}finally{outlineBusy=false}
}
window.addEventListener('beforeunload',e=>{if(draftLatest!==draftSaved||draftWriting){flushDraft();e.preventDefault();e.returnValue=''}});
window.addEventListener('pagehide',()=>{if(draftLatest!==draftSaved)flushDraft()});
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden'&&draftLatest!==draftSaved)flushDraft()});
const aiRequest=(action,extra={})=>post('/api/outline-ai',{path,signature:info.sourceSignature,pages:doc.numPages,action,...extra},action==='cancel');
function outlineButton(label,fn,cls='outline-tool'){const b=el('button',label,cls);b.type='button';b.onclick=fn;return b}
function displayGeneratedOutline(message=''){
 const list=$('toc');list.replaceChildren();tocEntries.length=0;chapters=[];
 const head=el('div','','generated-outline-tools');
 head.append(el('p',message||(generatedEntries===null?'В документе нет встроенного оглавления.':'Автоматическое оглавление · проверь названия разделов'),'empty'));
 const generate=outlineButton(generatedEntries===null?'Сгенерировать оглавление':'Сгенерировать заново',showContentsSetup);
 if(draftLatest){
  head.append(outlineButton('Продолжить черновик',resumeOutlineDraft),outlineButton('Удалить черновик',discardOutlineDraft),draftStatusLine())
 }else{
  head.append(generate);
  if(generatedEntries===null)head.append(outlineButton('Создать вручную',()=>editGeneratedOutline()));
  if(generatedEntries!==null){head.append(outlineButton('Редактировать',()=>editGeneratedOutline()),outlineButton('Удалить',async()=>{if(!confirm('Удалить созданное оглавление?'))return;try{await outlineRequest('remove');generatedEntries=null;displayGeneratedOutline()}catch(e){statusText(e.message)}}))}
 }
 list.append(head);draftStatus();
 const entries=generatedEntries||[],stack=[];
 for(let i=0;i<entries.length;i++){
  const item=entries[i],level=item.level||0;while(stack.length&&stack.at(-1).level>=level)stack.pop();
  const parent=stack.at(-1)?.children||list,node=el('div','','toc-node'),line=el('div','','toc-line'),b=el('button','','toc-link'),num=el('span',String(item.page),'toc-number'),children=el('div','','toc-children');
  if(i+1<entries.length&&(entries[i+1].level||0)>level){const toggle=el('button','','toc-toggle');toggle.innerHTML=icon('down');toggle.setAttribute('aria-expanded','true');toggle.setAttribute('aria-label','Подразделы: '+item.title);toggle.onclick=()=>{children.hidden=!children.hidden;toggle.setAttribute('aria-expanded',String(!children.hidden));toggle.innerHTML=icon(children.hidden?'right':'down')};line.append(toggle);stack.push({level,children})}else line.append(el('span','','toc-spacer'));
  if(item.printed){num.textContent=item.printed;b.title='Страница PDF '+item.page}b.append(el('span',item.title,'toc-label'),num);b.onclick=()=>{jumpPage(item.page);closeOutline()};line.append(b);node.append(line,children);parent.append(node);tocEntries.push({item,node,b,num,page:item.page});chapters.push(item)
 }updateChapter(current);highlightToc(current)
}
async function generateOutline(useOCR){
 if(outlineBusy)return;
 outlineBusy=true;const run=++outlineRun,list=$('toc');list.replaceChildren();const status=el('p','Подготовка…','empty'),stop=outlineButton('Остановить',()=>{outlineRun++},'outline-tool');list.append(status,stop);
 const candidates=[];let scanned=0,missing=0,failed=0,recognized=0;
 try{
  for(let n=1;n<=Math.min(doc.numPages,5000);n++){
   if(run!==outlineRun)break;
   try{
    const p=await doc.getPage(n),c=await p.getTextContent();let lines=outlineLines(c.items||[]);
    if(!lines.length){
     let r=await post('/api/ocr-page',{path,page:n,action:'cached'});
     if(!r.result&&useOCR&&recognized<20){recognized++;r=await post('/api/ocr-page',{path,page:n,action:'recognize',language:ocrLanguage})}
     if(r.result)lines=ocrOutlineLines(r.result.words||[])
    }
    if(lines.length)candidates.push(...outlineCandidates(lines,n));else missing++;
   }catch{failed++}
   scanned=n;status.textContent='Проверено '+n+' из '+doc.numPages+' · найдено заголовков: '+candidates.length;
   if(candidates.length>20000)break;
   if(n%4===0)await new Promise(r=>setTimeout(r,0))
  }
  if(run!==outlineRun){displayGeneratedOutline('Генерация остановлена. Прежнее оглавление сохранено.');return}
  const entries=cleanOutlineCandidates(candidates),report='Проверено '+scanned+' из '+doc.numPages+' · без текста: '+missing+' · ошибок: '+failed;
  if(!entries.length){displayGeneratedOutline('Заголовки не найдены. '+report);return}
  editGeneratedOutline(entries,'Найдено разделов: '+entries.length+' · '+report+' · Проверь результат перед сохранением.')
 }catch(e){displayGeneratedOutline('Не удалось создать оглавление: '+e.message)}finally{outlineBusy=false}
}
let destinationCheckRun=null;
function cancelDestinationCheck(){if(destinationCheckRun)destinationCheckRun.cancelled=true}
function destinationVerification(rows,actions,capture){
 const summary=el('p','','empty'),results=new Map();
 summary.setAttribute('role','status');
 const check=outlineButton('Проверить переходы',()=>run()),stop=outlineButton('Остановить проверку',cancelDestinationCheck);stop.disabled=true;
 const help=el('p','Локальная сверка названий с текстом PDF · до 60 разделов за запуск, ±2 страницы. Без OCR и ИИ. Совпадение не доказывает начало главы.','empty');
 function rowValue(row){return {title:row.children[0].value,page:row.children[1].value===''?null:Number(row.children[1].value)}}
 function refreshSummary(prefix=''){
  for(const row of results.keys())if(!rows.contains(row))results.delete(row);
  const counts={match:0,near:0,ambiguous:0,unmatched:0,unreadable:0,invalid:0};
  for(const r of results.values())counts[r.kind]++;
  const done=results.size,total=rows.children.length;
  summary.textContent=(prefix?prefix+' · ':'')+'Проверено '+done+' из '+total+(done?' · совпадений: '+counts.match+' · рядом: '+counts.near+' · требуют проверки: '+(done-counts.match-counts.near):'');
  check.textContent=done&&done<total?'Проверить следующие разделы':done&&done===total?'Проверить заново':'Проверить переходы'
 }
 function clearRow(row){results.delete(row);row.querySelector('.destination-result')?.remove();delete row.dataset.destinationCheck}
 function clearAll(){for(const row of results.keys())clearRow(row);results.clear()}
 function show(row,result,original){
  clearRow(row);results.set(row,result);row.dataset.destinationCheck=result.kind;
  const labels={match:'Совпадение на указанной странице',near:'Совпадение рядом: PDF '+result.matches[0],ambiguous:'Несколько совпадений: PDF '+result.matches.join(', '),unmatched:'Заголовок не найден в проверенном диапазоне',unreadable:'Нет доступного текста на целевой странице',invalid:'Заполни название и корректную страницу PDF'};
  const box=el('div','','destination-result'),label=el('span',labels[result.kind],'destination-label');
  label.dataset.kind=result.kind;box.append(label);
  if(result.missing&&result.kind!=='invalid')box.append(el('small','Без доступного текста: '+result.missing+' стр. из диапазона.','destination-note'));
  if(Number.isInteger(original.page)&&original.page>=1&&original.page<=doc.numPages)box.append(outlineButton('Посмотреть PDF '+original.page,()=>jumpPage(original.page,'position'),'destination-action'));
  for(const n of result.matches.filter(n=>n!==original.page)){
   box.append(outlineButton('Посмотреть PDF '+n,()=>jumpPage(n,'position'),'destination-action'));
   if(result.kind==='near')box.append(outlineButton('Использовать PDF '+n,()=>{
    if(outlineBusy||!rows.contains(row)||rowValue(row).title!==original.title||rowValue(row).page!==original.page)return;
    row.children[1].value=String(n);clearRow(row);capture(true);refreshSummary('Номер обновлён вручную')
   },'destination-action destination-use'))
  }
  row.append(box)
 }
 async function run(){
  if(outlineBusy||!rows.isConnected)return;
  if(results.size===rows.children.length)clearAll();
  const batch=[...rows.children].filter(row=>!results.has(row)).slice(0,60);
  if(!batch.length){refreshSummary();return}
  const job={cancelled:false},cache=new Map();destinationCheckRun=job;outlineBusy=true;
  const disabled=[...rows.querySelectorAll('input,select,button'),...actions.querySelectorAll('button')].map(e=>[e,e.disabled]);
  disabled.forEach(([e])=>e.disabled=true);stop.disabled=false;
  async function get(n){
   if(cache.has(n))return;
   if(job.cancelled)return;
   try{
    const p=await doc.getPage(n);if(job.cancelled)return;
    const c=await p.getTextContent();if(job.cancelled)return;
    cache.set(n,destinationPageIndex(contentsPageTokens(c.items||[],p.getViewport({scale:1})),doc.numPages))
   }catch{cache.set(n,{readable:false,headings:new Set(),contents:false})}
  }
  try{
   for(let i=0;i<batch.length&&!job.cancelled&&rows.isConnected;i++){
    const row=batch[i],value=rowValue(row),window=destinationWindow(value.page,doc.numPages);
    if(normalizeDestinationTitle(value.title))for(const n of window){if(job.cancelled)break;await get(n)}
    if(job.cancelled||!rows.isConnected)break;
    show(row,classifyDestination(value.title,value.page,doc.numPages,cache),value);
    // New controls on completed rows must not mutate the draft during the scan.
    for(const button of row.querySelectorAll('.destination-result button')){disabled.push([button,button.disabled]);button.disabled=true}
    refreshSummary('Сверка '+(i+1)+' из '+batch.length);
    await new Promise(r=>setTimeout(r,0))
   }
  }finally{
   if(destinationCheckRun===job)destinationCheckRun=null;
   outlineBusy=false;disabled.forEach(([e,was])=>e.disabled=was);stop.disabled=true;
   if(rows.isConnected)refreshSummary(job.cancelled?'Проверка остановлена':'Проверка завершена')
  }
 }
 rows.addEventListener('input',e=>{const row=e.target.closest('.generated-outline-row');if(row){clearRow(row);refreshSummary()}});
 rows.addEventListener('change',e=>{const row=e.target.closest('.generated-outline-row');if(row){clearRow(row);refreshSummary()}});
 // Add/remove rows can invalidate the summary without changing input values.
 new MutationObserver(()=>refreshSummary()).observe(rows,{childList:true});
 actions.append(check,stop,help,summary);refreshSummary()
}

function editGeneratedOutline(preview=null,message='',expected=undefined){
 if(outlineBusy&&preview===null)return;const list=$('toc'),draft=(preview||generatedEntries||[]).map(e=>({...e}));list.replaceChildren();
 const rows=el('div','','generated-outline-edit'),status=el('p','','empty'),actions=el('div','','generated-outline-tools');
 function add(e){
  const row=el('div','','generated-outline-row'),title=el('input'),page=el('input'),level=el('select');title.value=e.title;title.maxLength=250;title.setAttribute('aria-label','Название раздела');page.type='number';page.min='1';page.max=String(doc.numPages);page.step='1';page.value=e.page==null?'':String(e.page);page.placeholder=e.printed||'PDF';page.setAttribute('aria-label','Страница PDF');
  for(let n=0;n<4;n++){const option=el('option',String(n+1));option.value=String(n);level.append(option)}level.value=String(e.level||0);level.setAttribute('aria-label','Уровень раздела');
  row.dataset.printed=e.printed||'';row.append(title,page,level,outlineButton('×',()=>{row.remove();capture()}));if(e.printed)row.append(el('span','Печатная: '+e.printed,'outline-printed'));rows.append(row)
 }
 function capture(immediate=false){
  const entries=[...rows.children].map(r=>({title:r.children[0].value,page:r.children[1].value===''?null:Number(r.children[1].value),level:Number(r.children[2].value),...(r.dataset.printed?{printed:r.dataset.printed}:{})}));
  const payload=draftSnapshot('editor',entries,message);queueDraft(payload,immediate);return payload
 }
 draft.forEach(add);
 const save=outlineButton('Сохранить',async()=>{
  if(outlineBusy)return;outlineBusy=true;const controls=[...rows.querySelectorAll('input,select,button'),...actions.querySelectorAll('button')];controls.forEach(b=>b.disabled=true);
  try{
   const payload=capture(true);if(!await flushDraft()||!storedDraft)throw Error(draftError||'Черновик не сохранён');
   generatedEntries=(await outlineRequest('put',payload.entries,undefined,{draft_revision:storedDraft.revision})).entries;
   clearDraft();displayGeneratedOutline()
  }catch(e){status.textContent=e.message}finally{outlineBusy=false;controls.forEach(b=>b.disabled=false)}
 });
 actions.append(outlineButton('+ Раздел',()=>{if(rows.children.length<1000){add({title:'',page:current});capture()}}),save,outlineButton('Отмена',()=>{if(!outlineBusy){capture(true);displayGeneratedOutline('Черновик оставлен для продолжения.')}}));if(message)list.append(el('p',message,'empty'));list.append(actions,el('p','Название · страница PDF · уровень','empty'),rows,draftStatusLine(),status);
 destinationVerification(rows,actions,capture);
 rows.addEventListener('input',()=>capture());rows.addEventListener('change',()=>capture());capture(true)
}

let contentsFindRun=null;
function cancelContentsFind(){if(contentsFindRun)contentsFindRun.cancelled=true}
function contentsFinder(fields,range,consent,update,feedback){
 const block=el('section','','contents-finder'),controls=el('div','','generated-outline-tools'),status=el('p','','empty'),results=el('div','','contents-candidates'),ocrRange=el('input');
 status.setAttribute('role','status');ocrRange.setAttribute('aria-label','Страницы поиска OCR');ocrRange.placeholder='Например, 1-12';ocrRange.value='';
 let selected=new Set(),lastResults=[],running=false;
 function applySelection(){
  if(!selected.size){status.textContent='Выбери хотя бы одну страницу.';return}
  if(selected.size>40){status.textContent='За один запуск можно выбрать не более 40 страниц.';return}
  const pages=[...selected].sort((a,b)=>a-b);range.value=pages.join(', ');markedContents=new Set(pages);consent.checked=false;update();feedback.textContent='Выбраны страницы: '+range.value;status.textContent='Страницы подставлены. Проверь способ распознавания и запусти его вручную.'
 }
 function draw(){
  results.replaceChildren();
  const groups=groupContentsCandidates(lastResults),flat=groups.flatMap(g=>g.pages);
  selected=new Set(groups[0]?.pages.map(p=>p.page)||[]);
  if(!groups.length){results.append(el('p','Уверенных кандидатов не найдено. Проверь начало или конец книги, расширь диапазон либо попробуй OCR.','empty'));return}
  results.append(el('p','Вероятные страницы оглавления. Отметь нужные и подтверди выбор. Оценка эвристическая, не вероятность.','empty'));
  for(const g of groups){
   const section=el('div','','contents-candidate-group'),first=g.pages[0].page,last=g.pages.at(-1).page;
   section.append(el('strong','PDF '+first+(last!==first?'–'+last:'')));
   for(const p of g.pages){
    const row=el('div','','contents-candidate'),label=el('label'),check=el('input');check.type='checkbox';check.checked=selected.has(p.page);check.setAttribute('aria-label','Выбрать страницу '+p.page);check.onchange=()=>{if(check.checked)selected.add(p.page);else selected.delete(p.page);consent.checked=false;update()};
    label.append(check,document.createTextNode(' Стр. '+p.page));const go=outlineButton('Посмотреть',()=>{jumpPage(p.page,'position');},'outline-tool');
    const details=el('p',p.reasons.join(' · ')+(p.source==='ocr'?' · OCR':''),'empty');
    row.append(label,go,details);for(const line of p.preview)row.append(el('small',line,'contents-preview-line'));section.append(row)
   }
   results.append(section)
  }
  results.append(outlineButton('Использовать выбранные страницы',applySelection));
 }
 async function scan(pages,useOCR){
  if(outlineBusy||running||!pages.length)return;
  running=outlineBusy=true;const run={cancelled:false};contentsFindRun=run;
  for(const c of controls.querySelectorAll('button,input'))c.disabled=true;stop.disabled=false;update();
  results.replaceChildren();selected.clear();lastResults=[];let failed=0,blank=[];
  try{
   for(let i=0;i<pages.length&&!run.cancelled;i++){
    const n=pages[i];status.textContent=(useOCR?'OCR: ':'Поиск: ')+(i+1)+' из '+pages.length+' · PDF '+n;
    try{
     let tokens=[];
     if(useOCR){
      let r=await post('/api/ocr-page',{path,page:n,action:'cached'},false);
      if(run.cancelled)break;
      if(!r.result)r=await post('/api/ocr-page',{path,page:n,action:'recognize',language:ocrLanguage},false);
      tokens=contentsOCRTokens(r.result?.words||[])
     }else{
      const p=await doc.getPage(n);if(run.cancelled)break;
      const content=await p.getTextContent();tokens=contentsPageTokens(content.items||[],p.getViewport({scale:1}))
     }
     if(run.cancelled)break;
     const scored=scoreContentsPage(tokens,doc.numPages);if(scored.empty)blank.push(n);lastResults.push({page:n,source:useOCR?'ocr':'text',...scored})
    }catch{failed++}
    if(i%3===0)await new Promise(r=>setTimeout(r,0))
   }
   if(!block.isConnected)return;
   if(!useOCR&&blank.length)ocrRange.value=blank.slice(0,12).join(', ');
   status.textContent=(run.cancelled?'Поиск остановлен. ':'Поиск завершён. ')+'Проверено '+lastResults.length+' из '+pages.length+(failed?' · ошибок: '+failed:'')+(blank.length?' · без текста: '+blank.length:'')+'.';
   draw()
  }finally{
   if(contentsFindRun===run)contentsFindRun=null;
   running=outlineBusy=false;for(const c of controls.querySelectorAll('button,input'))c.disabled=false;stop.disabled=true;update()
  }
 }
 function manual(ocr){
  try{const pages=parseContentsPages(ocr?ocrRange.value:range.value,doc.numPages);if(ocr&&pages.length>12)throw Error('Для поиска с OCR — до 12 выбранных страниц за запуск.');scan(pages,ocr)}
  catch(e){status.textContent=e.message}
 }
 const stop=outlineButton('Остановить поиск',cancelContentsFind);stop.disabled=true;
 controls.append(outlineButton('Найти оглавление',()=>scan(contentsSearchPages(doc.numPages),false)),
  outlineButton('Искать в указанном диапазоне',()=>manual(false)),
  el('p','Для сканов: укажи до 12 страниц. OCR запускается только по отдельной кнопке.','empty'),ocrRange,
  outlineButton('Найти с OCR',()=>manual(true)),stop);
 block.append(controls,status,results);fields.append(block);
}

function showContentsSetup(){
 if(outlineBusy)return;if(draftLatest){displayGeneratedOutline('Сначала продолжи или удали сохранённый черновик.');return}const list=$('toc');list.replaceChildren();
 const box=el('div','','generated-outline-tools'),range=el('input'),ocr=el('input'),force=el('input'),feedback=el('p','','empty'),method=el('select');
 const modes=el('fieldset','','outline-mode'),legend=el('legend','Способ создания');modes.append(legend);
 const local=el('input'),ai=el('input');local.type=ai.type='radio';local.name=ai.name='outline-mode';local.checked=true;
 for(const [input,title,description] of [[local,'Локальное распознавание','Текст и OCR. Без расхода токенов.'],[ai,'Распознавание с ИИ','Codex (ChatGPT). Расходует квоту или кредиты.']]){
  const label=el('label','','outline-mode-option'),copy=el('span');copy.append(el('strong',title),el('small',description));label.append(input,copy);modes.append(label)
 }
 for(const [value,text] of [['pages','Распознать страницы оглавления'],['auto','Найти заголовки во всём документе'],['manual','Создать вручную']]){const o=el('option',text);o.value=value;method.append(o)}method.setAttribute('aria-label','Способ генерации');
 range.value=[...markedContents].sort((a,b)=>a-b).join(', ')||String(current);range.placeholder='18-19, 21';range.setAttribute('aria-label','Страницы оглавления PDF');
 const fields=el('div','','generated-outline-tools');fields.append(el('label','Номера страниц PDF (не печатные номера)'),range);
 const mark=outlineButton('Добавить текущую страницу ('+current+')',()=>{try{const pages=parseContentsPages(range.value,doc.numPages);markedContents=new Set([...pages,current]);range.value=[...markedContents].sort((a,b)=>a-b).join(', ');consent.checked=false;update();feedback.textContent=''}catch(e){feedback.textContent=e.message}});
 fields.append(mark);ocr.type='checkbox';ocr.checked=true;const label=el('label','');label.append(ocr,document.createTextNode(' Использовать OCR, если текст не распознан'));
 force.type='checkbox';const forceLabel=el('label','');forceLabel.append(force,document.createTextNode(' Использовать OCR вместо текстового слоя'));fields.append(forceLabel);
 const consent=el('input');consent.type='checkbox';const consentLabel=el('label','');consentLabel.append(consent,document.createTextNode(' Разрешаю отправку выбранных страниц в Codex и расход квоты для этого задания'));
 const aiDetails=el('div','','generated-outline-tools');aiDetails.append(el('p','Провайдер: Codex · вход через ChatGPT · низкое усилие рассуждения. До 8 изображений, не более 5 минут. Точный расход заранее неизвестен. Платные кредиты могут расходоваться. Без автоматического повторного запуска.','empty'),consentLabel);
 const start=outlineButton('Распознать и проверить',()=>{
  try{
   if(outlineBusy)return;
   if(ai.checked){if(!consent.checked)return;const pages=parseContentsPages(range.value,doc.numPages);if(pages.length>8)throw Error('Для ИИ выбери не более 8 страниц.');markedContents=new Set(pages);consent.checked=false;update();recognizeAIContents(pages);return}
   if(method.value==='manual'){editGeneratedOutline([]);return}if(method.value==='auto'){generateOutline(ocr.checked);return}
   const pages=parseContentsPages(range.value,doc.numPages);markedContents=new Set(pages);recognizeContentsPages(pages,ocr.checked||force.checked,force.checked)
  }catch(e){feedback.textContent=e.message}
 });
 function update(){const usingAI=ai.checked;method.hidden=usingAI;fields.hidden=!usingAI&&method.value!=='pages';label.hidden=usingAI||method.value==='manual';forceLabel.hidden=usingAI;aiDetails.hidden=!usingAI;start.disabled=outlineBusy||usingAI&&!consent.checked;start.textContent=usingAI?'Запустить Codex':'Распознать и проверить'}
 local.onchange=ai.onchange=()=>{consent.checked=false;update()};method.onchange=update;consent.onchange=update;range.oninput=()=>{consent.checked=false;update()};
 contentsFinder(fields,range,consent,update,feedback);
 box.append(modes,method,fields,label,aiDetails,start,outlineButton('Отмена',()=>{cancelContentsFind();displayGeneratedOutline()}),feedback);list.append(box);update();
}
let aiJob=null;
function cancelAI(){
 const job=aiJob;if(!job)return;job.cancelled=true;
 if(job.id)aiRequest('cancel',{job_id:job.id}).catch(()=>{});
}
window.addEventListener('pagehide',()=>{cancelDestinationCheck();cancelContentsFind();cancelAI()});
async function recognizeAIContents(pages){
 if(outlineBusy)return;
 outlineBusy=true;const job={id:null,cancelled:false};aiJob=job;
 const expected=generatedEntries===null?null:generatedEntries.map(e=>({...e})),list=$('toc'),status=el('p','Подготовка локальных изображений…','empty'),cancel=outlineButton('Остановить ИИ',()=>{cancelAI();status.textContent='Остановка…';cancel.disabled=true});
 status.setAttribute('role','status');list.replaceChildren(status,cancel,el('p','Codex может расходовать квоту до подтверждения остановки. Прежнее оглавление не изменяется.','empty'));
 try{
  let result=await aiRequest('start',{selected:pages,confirmed:true});job.id=result.job_id;
  if(job.cancelled)await aiRequest('cancel',{job_id:job.id});
  for(;;){
   if(['ready','error','cancelled'].includes(result.status))break;
   status.textContent=(job.cancelled?'Остановка…':result.phase)+' · '+result.seconds+' с';
   await new Promise(r=>setTimeout(r,700));
   result=await aiRequest('status',{job_id:job.id});
  }
  const usage=result.usage;
  const cost=usage?' · токены: вход '+(usage.input_tokens??'—')+', выход '+(usage.output_tokens??'—')+' (кэш '+(usage.cached_input_tokens??'—')+')':' · расход токенов не получен';
  if(job.cancelled||result.status==='cancelled'){displayGeneratedOutline('ИИ остановлен. Прежнее оглавление сохранено.'+cost);return}
  if(result.status!=='ready')throw Error((result.error||'Codex не завершил задачу')+cost);
  let labels=null;try{labels=await doc.getPageLabels()}catch{}
  if(job.cancelled){displayGeneratedOutline('ИИ остановлен. Прежнее оглавление сохранено.'+cost);return}
  showContentsMapping(result.entries,labels,'Черновик ИИ: '+result.entries.length+' разделов'+cost+'. Проверь печатные номера и переходы.',expected);
 }catch(e){
  if(job.id)aiRequest('cancel',{job_id:job.id}).catch(()=>{});
  displayGeneratedOutline('ИИ: '+e.message+'. Прежнее оглавление сохранено. Повторный запуск только вручную.');
 }finally{if(aiJob===job)aiJob=null;outlineBusy=false}
}
async function recognizeContentsPages(pages,useOCR,forceOCR=false){
 if(outlineBusy)return;outlineBusy=true;const run=++outlineRun,list=$('toc'),status=el('p','Подготовка…','empty');list.replaceChildren(status,outlineButton('Остановить',()=>{outlineRun++}));const all=[];let failed=0,recognized=0;
 try{
  for(const n of pages){if(run!==outlineRun)break;
   try{const p=await doc.getPage(n);let entries=[];
    if(!forceOCR)try{const content=await p.getTextContent();entries=contentsEntries(contentsPageTokens(content.items||[],p.getViewport({scale:1})))}catch{}
    // A corrupt text layer can be worse than an empty one: retry with OCR when no rows were found.
    if(!entries.length){
     let r=await post('/api/ocr-page',{path,page:n,action:'cached'});
     if(!r.result&&useOCR&&recognized<20){recognized++;r=await post('/api/ocr-page',{path,page:n,action:'recognize',language:ocrLanguage})}
     if(r.result)entries=contentsEntries(contentsOCRTokens(r.result.words||[]))
    }
    if(!entries.length)failed++;else all.push(...entries);
   }catch{failed++}
   status.textContent='Проверено '+n+' · найдено разделов: '+all.length;
  }
  if(run!==outlineRun){displayGeneratedOutline('Распознавание остановлено. Прежнее оглавление сохранено.');return}
  if(!all.length){displayGeneratedOutline('Не удалось распознать строки оглавления. Проверь номера страниц или создай вручную.');return}
  let labels=null;try{labels=await doc.getPageLabels()}catch{}
  showContentsMapping(all.slice(0,1000),labels,'Распознано разделов: '+all.length+(failed?' · страниц без результата: '+failed:''));
 }catch(e){displayGeneratedOutline('Не удалось распознать оглавление: '+e.message)}finally{outlineBusy=false}
}
function showContentsMapping(entries,labels,message,expected=undefined,restored={}){
 const list=$('toc'),box=el('div','','generated-outline-tools'),summary=el('p','','empty'),groups=new Map();
 list.replaceChildren();box.append(el('p',message,'empty'),el('h3','Проверка номеров страниц','outline-mapping-title'),
  el('p','Номер, напечатанный в книге, может отличаться от номера страницы PDF. Выбери любую страницу, где виден её номер, и укажи оба значения.','empty'));
 for(const kind of ['arabic','roman']){
  const numbered=entries.map(e=>printedPage(e.printed)).filter(p=>p?.kind===kind);
  if(!numbered.length)continue;
  const group=el('div','','outline-anchor-group'),printed=el('input'),pdf=el('input');
  const roman=kind==='roman',example=numbered[0].label;
  const title=roman?'Римские номера (I, II, III…)':'Обычные номера (1, 2, 3…)';
  if(roman||entries.some(e=>printedPage(e.printed)?.kind==='roman'))group.append(el('h4',title,'outline-mapping-title'));
  printed.type='text';printed.maxLength=15;printed.inputMode=roman?'text':'numeric';printed.placeholder=example;
  pdf.type='number';pdf.min='1';pdf.max=String(doc.numPages);pdf.step='1';pdf.placeholder=String(current);
  const a=roman?'Номер на странице книги (римский)':'Номер на странице книги',b=roman?'Номер этой страницы PDF (римский)':'Номер этой страницы PDF';
  for(const [input,text] of [[printed,a],[pdf,b]]){input.setAttribute('aria-label',text);const label=el('label',text,'outline-anchor-field');label.append(input);group.append(label)}
  const auto=numbered.every(p=>mapPrintedPage(p.label,labels,null,null,doc.numPages)!==null);
  if(auto)group.append(el('p','В PDF есть метки страниц. Они уже сопоставлены; поля можно оставить пустыми или уточнить привязку.','empty'));
  else if(!roman)group.append(el('p','Например: если на странице PDF 38 напечатано 3, введи 3 и 38.','empty'));
  if(!roman)group.append(outlineButton('Номера книги и PDF совпадают',()=>{printed.value='1';pdf.value='1';update()}));
  group.append(outlineButton('Использовать текущую страницу PDF ('+current+')',()=>{pdf.value=String(current);printed.focus();update()}));
  if(restored[kind]){printed.value=restored[kind][0];pdf.value=restored[kind][1]}
  printed.oninput=pdf.oninput=()=>update();groups.set(kind,{printed,pdf});box.append(group)
 }
 if(!groups.size)box.append(el('p','Номера в оглавлении не распознаны. Укажи страницы в следующем редакторе.','empty'));
 function anchor(kind){const g=groups.get(kind);return g?printedAnchor(g.printed.value,g.pdf.value,kind,doc.numPages):null}
 function mapped(){const a=anchor('arabic'),r=anchor('roman'),out=entries.map(e=>({...e,page:mapPrintedPage(e.printed,labels,a,r,doc.numPages)}));
  for(let i=0;i<out.length;i++)if(!out[i].printed)out[i].page=out.slice(i+1).find(e=>e.page!=null)?.page??null;return out
 }
 function update(immediate=false){
  const anchors=Object.fromEntries([...groups].map(([kind,g])=>[kind,[g.printed.value,g.pdf.value]]));
  queueDraft(draftSnapshot('mapping',entries,message,anchors),immediate);
  try{const out=mapped();summary.textContent='Готово переходов: '+out.filter(e=>e.page!==null).length+' из '+out.length+'. Проверь их перед сохранением.'}catch(e){summary.textContent=e.message}
 }
 summary.setAttribute('role','status');
 box.append(summary,outlineButton('Проверить разделы',()=>{try{editGeneratedOutline(mapped(),message+' · Проверь названия, номера страниц PDF и уровни. Пустые страницы нужно заполнить перед сохранением.',expected)}catch(e){summary.textContent=e.message}}),outlineButton('Отмена',()=>{update(true);displayGeneratedOutline('Черновик оставлен для продолжения.')}),draftStatusLine());list.append(box);update(true)
}

async function loadGeneratedOutline(){
 try{const result=await outlineRequest('get');generatedEntries=result.entries;storedDraft=result.draft;draftLatest=draftSaved=storedDraft?.payload??null;displayGeneratedOutline()}catch(e){displayGeneratedOutline('Не удалось загрузить оглавление: '+e.message)}
}
function tocNodes(items,parent,depth=0){if(depth>20)return;for(const item of items||[]){const node=el('div','','toc-node');const line=el('div','','toc-line');const nested=!!item.items?.length;const children=el('div','','toc-children');children.hidden=true;if(nested){const toggle=el('button','','toc-toggle');toggle.innerHTML=icon('right');toggle.setAttribute('aria-label','Раскрыть подразделы: '+(item.title||'Раздел'));toggle.setAttribute('aria-expanded','false');toggle.onclick=()=>{children.hidden=!children.hidden;toggle.setAttribute('aria-expanded',String(!children.hidden));toggle.innerHTML=icon(children.hidden?'right':'down')};line.append(toggle)}else line.append(el('span','','toc-spacer'));const b=el('button','','toc-link');b.append(el('span',item.title||'Раздел','toc-label'));const num=el('span','','toc-number');b.append(num);b.disabled=!item.dest;if(item.dest){b.onclick=async()=>{await gotoDest(item.dest);closeOutline()};tocEntries.push({item,node,b,num})}line.append(b);node.append(line);if(nested){tocNodes(item.items,children,depth+1);node.append(children)}parent.append(node)}}
function highlightToc(n){let active=null;for(const x of tocEntries){if(x.page!=null&&x.page<=n&&(!active||x.page>=active.page))active=x}for(const x of tocEntries){if(x===active)x.b.setAttribute('aria-current','location');else x.b.removeAttribute('aria-current')}return active}
function revealToc(){const active=highlightToc(current);if(!active)return;let p=active.node.parentElement;while(p&&p.id!=='toc'){if(p.classList.contains('toc-children')&&p.hidden)p.parentElement.querySelector('.toc-toggle')?.click();p=p.parentElement}const sc=$('toc'),a=active.b.getBoundingClientRect(),b=sc.getBoundingClientRect();if(a.top<b.top)sc.scrollTop+=a.top-b.top;else if(a.bottom>b.bottom)sc.scrollTop+=a.bottom-b.bottom}
function openTab(next,show=true){if(next!=='toc'){cancelDestinationCheck();cancelContentsFind();cancelAI();}if(show)panelFocus.capture();tab=next;closePopup();for(const n of ['toc','marks','search'])$(n).hidden=n!==tab;$('panelTitle').textContent={toc:'Оглавление',marks:'Закладки',search:'Поиск по тексту'}[tab];if(show){showControls(true);$('outline').hidden=false}$('outlineToggle').setAttribute('aria-expanded',String(!$('outline').hidden));if(next==='search'&&show)$('query').focus();if(next==='toc'&&show)revealToc();if(show&&next!=='search')panelFocus.enter($('closeOutline'))}
function showBookmark(){const mark=info?.bookmarks?.find(b=>b.page===current),button=$('marksToggle');button.innerHTML=icon(mark?'bookmarkfill':'bookmark');button.setAttribute('aria-pressed',String(!!mark));button.title=mark?'Удалить закладку':'Добавить закладку';button.setAttribute('aria-label',button.title);button.disabled=!ready||bookmarkBusy;$('bookmark').disabled=button.disabled;const add=$('marks').querySelector('.add-mark');if(add){add.disabled=button.disabled;add.textContent=mark?'Удалить закладку текущей страницы':'+ Добавить текущую страницу'}}
function drawBookmarks(){const list=$('marks');list.replaceChildren();if(!info.bookmarks?.length){const p=document.createElement('p');p.className='empty';p.textContent='Закладок пока нет.';list.append(p);return}for(const mark of info.bookmarks){const row=document.createElement('div');row.className='markrow';const go=document.createElement('button');go.textContent='Страница '+mark.page;go.onclick=()=>jumpPage(mark.page);const del=document.createElement('button');del.className='minor';del.innerHTML=icon('trash');del.title='Удалить';del.setAttribute('aria-label','Удалить закладку '+mark.page);del.onclick=()=>annotationUI.scheduleMarkDelete(mark);row.append(go,del);list.append(row)}}
async function saveMark(n,action,label){if(bookmarkBusy||annotationUI.blocked())return;if(action==='remove'){const mark=info.bookmarks.find(b=>b.page===n);if(mark)await annotationUI.scheduleMarkDelete(mark);return}bookmarkBusy=true;showBookmark();try{const result=await post('/api/reader-bookmark',{path,page:n,pages:doc.numPages,action,label});info.bookmarks=result.bookmarks;drawBookmarks();statusText(action==='put'?'Закладка сохранена':'Закладка удалена')}catch(e){statusText(e.message)}finally{bookmarkBusy=false;showBookmark()}}
const normalized=s=>s.normalize('NFKC').toLocaleLowerCase().replace(/\s+/g,' ').trim();
async function searchText(){if(!doc)return;const q=normalized($('query').value);if(!q)return;const run=++searchRun;const list=$('results');list.replaceChildren();$('stopSearch').hidden=false;let count=0,scanned=0,fail=0;try{let ocrHits={};try{ocrHits=(await post('/api/ocr-search',{path,query:q})).hits}catch{}for(let n=1;n<=doc.numPages;n++){if(run!==searchRun)return;let text='';try{const p=await doc.getPage(n);const c=await p.getTextContent();text=normalized(c.items.map(i=>i.str||'').join(' '))}catch{fail++}if(run!==searchRun)return;scanned=n;let ix=text.indexOf(q);if(ix<0&&ocrHits[n]){text=ocrHits[n];ix=text.indexOf(q)}if(ix>=0){count++;const b=document.createElement('button'),title=document.createElement('strong'),excerpt=document.createElement('small');title.textContent='Страница '+n;excerpt.textContent=(ix>50?'…':'')+text.slice(Math.max(0,ix-50),ix+q.length+80)+(ix+q.length+80<text.length?'…':'');b.append(title,excerpt);b.onclick=async()=>{if(await jumpPage(n)){closeOutline();await showSearchPage(n,q)}};list.append(b)}$('searchStatus').textContent=`Проверено ${n} / ${doc.numPages} · найдено страниц: ${count}`;if(count>=200)break;if(n%4===0)await new Promise(r=>setTimeout(r,0))}if(run===searchRun)$('searchStatus').textContent=`Найдено страниц: ${count} · проверено ${scanned} / ${doc.numPages}`+(count>=200&&scanned<doc.numPages?' · лимит 200 результатов, уточни запрос':'')+(fail?` · ошибок: ${fail}`:'')+(!count?' · в сканах без текста поиск недоступен':'')}finally{if(run===searchRun)$('stopSearch').hidden=true}}
$('searchForm').onsubmit=e=>{e.preventDefault();searchText()};$('stopSearch').onclick=()=>{searchRun++;$('stopSearch').hidden=true;$('searchStatus').textContent+=' · остановлено'};$('find').onclick=()=>openTab('search');document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>openTab(b.dataset.tab));
$('bookmark').onclick=()=>{if(!ready||bookmarkBusy)return;const mark=info.bookmarks?.find(b=>b.page===current);saveMark(current,mark?'remove':'put','')};
$('back').onclick=e=>{e.preventDefault();navigate(null)};
$('outlineToggle').onclick=()=>toggleTab('toc');
$('prev').onclick=()=>turn(-1);$('next').onclick=()=>turn(1);$('page').onchange=()=>jumpPage($('page').value);$('page').onkeydown=e=>{if(e.key==='Enter')$('page').blur()};$('zoom').onchange=()=>{zoom=$('zoom').value;syncZoom();render(current,'position',false,true)};$('mode').onchange=()=>setMode($('mode').value);
$('start').onclick=()=>{if(info.status==='В процессе'){if(confirm('Отметить книгу завершённой?'))persist('complete')}else if(info.status!=='Завершено')persist('start')};
$('theme').onclick=()=>changeTheme(document.documentElement.dataset.theme==='dark'?'light':'dark');
$('focus').onclick=async()=>{document.body.classList.toggle('focus');if(document.body.classList.contains('focus')){try{await document.documentElement.requestFullscreen()}catch{}}else if(document.fullscreenElement){await document.exitFullscreen()}if(doc)render(current,'position',false,true)};
document.addEventListener('fullscreenchange',()=>{if(!document.fullscreenElement&&document.body.classList.contains('focus')){document.body.classList.remove('focus');if(doc)render(current,'position',false,true)}});
$('external').onclick=async()=>{try{await post('/api/open',{path});statusText('Открыто во внешнем приложении')}catch(e){statusText(e.message)}};
document.addEventListener('keydown',e=>{if(e.defaultPrevented||document.querySelector('dialog[open]'))return;if(e.key==='Escape'){if(!$('popup').hidden){e.preventDefault();closePopup(true)}else if(!$('outline').hidden){e.preventDefault();closeOutline(true)}else showControls(!controls);return}if((e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey){if(e.key.toLowerCase()==='k'){e.preventDefault();showControls(true);quick();return}if(e.key.toLowerCase()==='f'&&ready){e.preventDefault();openTab('search');return}}if(e.ctrlKey||e.altKey||e.metaKey||e.shiftKey||/INPUT|SELECT|TEXTAREA|BUTTON/.test(e.target.tagName)||!ready||window.getSelection()?.toString())return;if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();turn(e.key==='ArrowRight'?1:-1)}});
let resizeTimer;window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{if(doc&&workspaceVisible()&&(zoom==='width'||zoom==='page'))render(current,'position',false,true)},220)});
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden'&&scrollDirty&&doc){clearTimeout(scrollTimer);persist(readingAction())}});
window.addEventListener('beforeunload',e=>{if(scrollDirty&&doc)persist(readingAction());if(saveError||pending>0||bookmarkBusy){e.preventDefault();e.returnValue=''}});
async function init(){buttons(false);$('external').disabled=true;try{
 const r=await fetch('/reader/state'+qs);if(!r.ok)throw Error('Файл недоступен. Обнови каталог.');info=await r.json();info.bookmarks=info.bookmarks||[];drawBookmarks();$('external').disabled=false;$('title').textContent=info.title;$('author').textContent=info.author;document.title=info.title+' · Либра';let t=info.theme;try{t=localStorage.getItem('libra-reader-theme')||t;mode=['continuous','single','spread'].includes(localStorage.getItem('libra-reader-mode'))?localStorage.getItem('libra-reader-mode'):'single'}catch{}changeTheme(t);zoom=info.zoom||'page';syncZoom();
 pdfjs=await import('/pdfjs/build/pdf.mjs');pdfjs.GlobalWorkerOptions.workerSrc='/pdfjs/build/pdf.worker.mjs';
 const loading=pdfjs.getDocument({url:'/reader/document'+qs,cMapUrl:'/pdfjs/cmaps/',cMapPacked:true,standardFontDataUrl:'/pdfjs/standard_fonts/',wasmUrl:'/pdfjs/wasm/',iccUrl:'/pdfjs/iccs/',disableAutoFetch:true,disableStream:true,rangeChunkSize:65536,isEvalSupported:false,enableHWA:false,enableWebGPU:false,disableWorkerRendering:true});
 loading.onPassword=(update,reason)=>{const password=prompt(reason===2?'Неверный пароль. Повтори ввод:':'Пароль PDF:');if(password===null){loading.destroy();return}update(password)};
 doc=await loading.promise;$('page').max=doc.numPages;if(doc.numPages>5000)mode='single';$('mode').value=mode;const target=new URL(location.href).searchParams,at=target.get('at');await render(clamp(at!==null&&/^\d+$/.test(at)?Number(at):info.page||1),'position',true,true);await annotationUI.load();if(target.get('annotation'))await annotationUI.openSaved(target.get('annotation'));else if(initialSearchQuery())await showSearchPage(current,initialSearchQuery());
 try{const outline=await doc.getOutline();if(outline?.length){hasNativeOutline=true;tocNodes(outline,$('toc'));indexChapters(outline)}else await loadGeneratedOutline()}catch{await loadGeneratedOutline()}
 }catch(e){$('message').textContent='Не удалось открыть PDF: '+e.message;statusText('Можно открыть файл во внешнем приложении.');$('readerRecovery').hidden=false;showControls(true)}}
$('readerRetry').onclick=()=>location.reload();$('readerReturn').onclick=()=>navigate(null);


/* Bootstrap Icons — https://icons.getbootstrap.com/ . Glyph outlines converted to inline SVG.
The MIT License (MIT)
Copyright (c) 2019-2024 The Bootstrap Authors
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE. */
const paths={"library":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M94 300H244Q259 300 270.0 289.0Q281 278 281 262V75Q281 59 270.0 48.5Q259 38 244 38Q244 22 233.0 11.0Q222 0 206 0H56Q41 0 30.0 11.0Q19 22 19 37H38Q38 30 43.0 24.5Q48 19 56 19H206Q214 19 219.5 24.5Q225 30 225 38V225Q225 233 219.5 238.5Q214 244 206 244H56Q48 244 43.0 238.5Q38 233 38 225H19Q19 241 30.0 252.0Q41 263 56 263H206Q222 263 233.0 252.0Q244 241 244 225V56Q252 56 257.5 61.5Q263 67 263 75V263Q263 270 257.5 275.5Q252 281 244 281H94Q86 281 80.5 275.5Q75 270 75 263H56Q56 278 67.0 289.0Q78 300 94 300ZM19 188V197Q19 201 21.5 203.5Q24 206 28.0 206.0Q32 206 35.0 203.5Q38 201 38 197V188H47Q51 188 53.5 185.0Q56 182 56.0 178.0Q56 174 53.5 171.5Q51 169 47 169H9Q5 169 2.5 171.5Q0 174 0.0 178.0Q0 182 2.5 185.0Q5 188 9 188ZM19 131V141Q19 145 21.5 147.5Q24 150 28.0 150.0Q32 150 35.0 147.5Q38 145 38 141V131H47Q51 131 53.5 128.5Q56 126 56.0 122.0Q56 118 53.5 115.0Q51 112 47 112H9Q5 113 2.5 115.5Q0 118 0.0 122.0Q0 126 2.5 128.5Q5 131 9 131ZM19 84V75H9Q5 75 2.5 72.5Q0 70 0.0 66.0Q0 62 2.5 59.0Q5 56 9 56H47Q51 56 53.5 59.0Q56 62 56.0 66.0Q56 70 53.5 72.5Q51 75 47 75H38V84Q38 88 35.0 91.0Q32 94 28.0 94.0Q24 94 21.5 91.0Q19 88 19 84Z\"/>","all":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M19 253Q19 265 27.0 273.0Q35 281 47 281H103Q115 281 123.0 273.0Q131 265 131 253V197Q131 185 123.0 177.0Q115 169 103 169H47Q35 169 27.0 177.0Q19 185 19 197ZM47 263Q43 263 40.5 260.0Q38 257 38 253V197Q38 193 40.5 190.5Q43 188 47 187H103Q107 188 110.0 190.5Q113 193 113 197V253Q113 257 110.0 260.0Q107 263 103 263ZM169 253Q169 265 177.0 273.0Q185 281 197 281H253Q265 281 273.0 273.0Q281 265 281 253V197Q281 185 273.0 177.0Q265 169 253 169H197Q185 169 177.0 177.0Q169 185 169 197ZM197 263Q193 263 190.5 260.0Q188 257 187 253V197Q188 193 190.5 190.0Q193 187 197 187H253Q257 188 260.0 190.5Q263 193 263 197V253Q263 257 260.0 260.0Q257 263 253 263ZM19 103Q19 115 27.0 123.0Q35 131 47 131H103Q115 131 123.0 123.0Q131 115 131 103V47Q131 35 123.0 27.0Q115 19 103 19H47Q35 19 27.0 27.0Q19 35 19 47ZM47 113Q43 112 40.5 109.5Q38 107 38 103V47Q38 43 40.5 40.5Q43 38 47 38H103Q107 38 110.0 40.5Q113 43 113 47V103Q112 107 109.5 110.0Q107 113 103 113ZM169 103Q169 115 177.0 123.0Q185 131 197 131H253Q265 131 273.0 123.0Q281 115 281 103V47Q281 35 273.0 27.0Q265 19 253 19H197Q185 19 177.0 27.0Q169 35 169 47ZM197 113Q193 112 190.0 109.5Q187 107 187 103V47Q188 43 190.5 40.5Q193 38 197 38H253Q257 38 260.0 40.5Q263 43 263 47V103Q263 107 260.0 110.0Q257 113 253 113Z\"/>","book":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M19 247Q51 261 82 264Q123 268 141 250V67Q118 80 80 76Q51 73 19 61ZM159 250Q177 268 218 264Q249 261 281 247V61Q249 73 220 76Q182 80 159 67ZM150 267Q126 287 80 282Q61 280 39 274Q21 269 5 262Q0 259 0 253V47Q0 42 4.5 39.0Q9 36 13 38Q28 45 44 50Q64 56 82 57Q126 62 143 41Q146 38 150.0 38.0Q154 38 157 41Q174 62 218 57Q236 56 256 50Q273 45 287 38Q291 36 295.5 39.0Q300 42 300 47V253Q300 259 295 262Q279 269 261 274Q239 280 220 282Q174 287 150 267Z\"/>","course":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M154 262Q150 263 146 262L5 196Q0 193 0.0 187.0Q0 181 6 179L147 123Q150 121 153 123L263 166V56Q255 56 249.5 50.5Q244 45 244 38V0H300V38Q300 45 294.5 50.5Q289 56 281 56V174L294 179Q300 181 300.0 187.0Q300 193 295 196ZM150 141 33 188 150 243 267 188ZM78 131Q74 132 70.5 130.0Q67 128 66 125L57 93Q56 89 57.5 86.0Q59 83 62 81L147 48Q150 46 153 48L238 81Q241 83 242.5 86.0Q244 89 243 93L234 125Q233 128 229.5 130.0Q226 132 222 131L150 104ZM77 96 81 110 147 85Q150 84 153 85L219 110L223 96L150 66Z\"/>","reading":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M159 250Q177 268 218 264Q249 261 281 247V61Q249 73 220 76Q182 80 159 67ZM150 267Q126 287 80 282Q61 280 39 274Q21 269 5 262Q0 259 0 253V47Q0 42 4.5 39.0Q9 36 13 38Q28 45 44 50Q64 56 82 57Q126 62 143 41Q146 38 150.0 38.0Q154 38 157 41Q174 62 218 57Q236 56 256 50Q273 45 287 38Q291 36 295.5 39.0Q300 42 300 47V253Q300 259 295 262Q279 269 261 274Q239 280 220 282Q174 287 150 267Z\"/>","star":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M54 22Q53 15 57.5 11.5Q62 8 68 10L150 53L232 10Q238 8 242.5 11.5Q247 15 246 22L231 110L297 173Q301 178 299.5 184.0Q298 190 292 191L200 204L159 285Q156 291 150.0 291.0Q144 291 141 285L100 204L9 191Q2 190 0.5 184.0Q-1 178 3 173L69 110ZM146 73 77 38 90 112Q91 118 87 122L32 174L108 184Q113 185 115 190L150 258L185 190Q187 185 192 184L268 174L213 122Q209 118 210 112L223 38L154 73Q150 76 146 73Z\"/>","check":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M150 19Q114 19 84.0 36.5Q54 54 36.5 84.0Q19 114 19.0 150.0Q19 186 36.5 216.0Q54 246 84.0 263.5Q114 281 150.0 281.0Q186 281 216.0 263.5Q246 246 263.5 216.0Q281 186 281.0 150.0Q281 114 263.5 84.0Q246 54 216.0 36.5Q186 19 150 19ZM150 0Q191 0 225.5 20.0Q260 40 280.0 74.5Q300 109 300.0 150.0Q300 191 280.0 225.5Q260 260 225.5 280.0Q191 300 150.0 300.0Q109 300 74.5 280.0Q40 260 20.0 225.5Q0 191 0.0 150.0Q0 109 20.0 74.5Q40 40 74.5 20.0Q109 0 150 0ZM206 207Q205 207 205 206L140 123L101 163Q97 167 91.0 166.5Q85 166 81.0 162.0Q77 158 77.0 152.5Q77 147 81 143L131 93Q135 89 141.0 89.0Q147 89 151 94L226 187Q230 191 230.0 197.0Q230 203 225.5 207.0Q221 211 215.5 211.0Q210 211 206 207Z\"/>","folder":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M10 227 9 244Q9 259 20.0 270.0Q31 281 47 281H116Q131 281 142 270L158 255Q169 244 184 244H259Q275 244 286.5 231.5Q298 219 296 203L284 72Q283 57 272.5 47.5Q262 38 247 38H53Q38 38 27.5 47.5Q17 57 16 72L4 203Q2 216 10 227ZM41 225Q33 225 27.5 219.0Q22 213 22 205L34 73Q35 66 40.5 61.0Q46 56 53 56H247Q254 56 259.5 61.0Q265 66 266 73L278 205Q278 213 272.5 219.0Q267 225 259 225ZM129 257Q124 263 116 263H47Q39 263 33.5 257.5Q28 252 28 244V242Q34 244 41 244H142Z\"/>","search":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M220 106Q239 131 243.0 161.5Q247 192 236.0 221.0Q225 250 201.0 270.5Q177 291 147.0 297.5Q117 304 87.5 295.0Q58 286 35.5 264.0Q13 242 4.5 212.5Q-4 183 2.5 153.0Q9 123 29.5 99.0Q50 75 79.0 64.0Q108 53 138.5 57.0Q169 61 194 80L268 5Q273 0 281.0 0.0Q289 0 294.5 5.5Q300 11 300.0 19.0Q300 27 295 32ZM225 178Q225 150 211.0 126.5Q197 103 173.5 89.0Q150 75 122.0 75.0Q94 75 70.0 89.0Q46 103 32.5 126.5Q19 150 19.0 178.0Q19 206 32.5 230.0Q46 254 70.0 267.5Q94 281 122.0 281.0Q150 281 173.5 267.5Q197 254 211.0 230.0Q225 206 225 178Z\"/>","list":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M94 84Q94 88 96.5 91.0Q99 94 103 94H272Q276 94 278.5 91.0Q281 88 281.0 84.0Q281 80 278.5 77.5Q276 75 272 75H103Q99 75 96.5 77.5Q94 80 94 84ZM94 159Q94 163 96.5 166.0Q99 169 103 169H272Q276 169 278.5 166.0Q281 163 281.0 159.0Q281 155 278.5 152.5Q276 150 272 150H103Q99 150 96.5 152.5Q94 155 94 159ZM94 234Q94 238 96.5 241.0Q99 244 103 244H272Q276 244 278.5 241.0Q281 238 281.0 234.0Q281 230 278.5 227.5Q276 225 272 225H103Q99 225 96.5 227.5Q94 230 94 234ZM38 216Q45 216 50.5 221.5Q56 227 56.0 234.5Q56 242 50.5 247.5Q45 253 37.5 253.0Q30 253 24.5 247.5Q19 242 19.0 234.5Q19 227 24.5 221.5Q30 216 38 216ZM38 141Q45 141 50.5 146.5Q56 152 56.0 159.5Q56 167 50.5 172.5Q45 178 37.5 178.0Q30 178 24.5 172.5Q19 167 19.0 159.5Q19 152 24.5 146.5Q30 141 38 141ZM38 66Q45 66 50.5 71.5Q56 77 56.0 84.5Q56 92 50.5 97.5Q45 103 37.5 103.0Q30 103 24.5 97.5Q19 92 19.0 84.5Q19 77 24.5 71.5Q30 66 38 66Z\"/>","grid":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M19 253Q19 265 27.0 273.0Q35 281 47 281H103Q115 281 123.0 273.0Q131 265 131 253V197Q131 185 123.0 177.0Q115 169 103 169H47Q35 169 27.0 177.0Q19 185 19 197ZM47 263Q43 263 40.5 260.0Q38 257 38 253V197Q38 193 40.5 190.5Q43 188 47 187H103Q107 188 110.0 190.5Q113 193 113 197V253Q113 257 110.0 260.0Q107 263 103 263ZM169 253Q169 265 177.0 273.0Q185 281 197 281H253Q265 281 273.0 273.0Q281 265 281 253V197Q281 185 273.0 177.0Q265 169 253 169H197Q185 169 177.0 177.0Q169 185 169 197ZM197 263Q193 263 190.5 260.0Q188 257 187 253V197Q188 193 190.5 190.0Q193 187 197 187H253Q257 188 260.0 190.5Q263 193 263 197V253Q263 257 260.0 260.0Q257 263 253 263ZM19 103Q19 115 27.0 123.0Q35 131 47 131H103Q115 131 123.0 123.0Q131 115 131 103V47Q131 35 123.0 27.0Q115 19 103 19H47Q35 19 27.0 27.0Q19 35 19 47ZM47 113Q43 112 40.5 109.5Q38 107 38 103V47Q38 43 40.5 40.5Q43 38 47 38H103Q107 38 110.0 40.5Q113 43 113 47V103Q112 107 109.5 110.0Q107 113 103 113ZM169 103Q169 115 177.0 123.0Q185 131 197 131H253Q265 131 273.0 123.0Q281 115 281 103V47Q281 35 273.0 27.0Q265 19 253 19H197Q185 19 177.0 27.0Q169 35 169 47ZM197 113Q193 112 190.0 109.5Q187 107 187 103V47Q188 43 190.5 40.5Q193 38 197 38H253Q257 38 260.0 40.5Q263 43 263 47V103Q263 107 260.0 110.0Q257 113 253 113Z\"/>","more":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M56 122Q45 122 36.5 130.0Q28 138 28.0 150.0Q28 162 36.5 170.0Q45 178 56.5 178.0Q68 178 76.0 170.0Q84 162 84.0 150.0Q84 138 76.0 130.0Q68 122 56 122ZM150 122Q138 122 130.0 130.0Q122 138 122.0 150.0Q122 162 130.0 170.0Q138 178 150.0 178.0Q162 178 170.0 170.0Q178 162 178.0 150.0Q178 138 170.0 130.0Q162 122 150 122ZM244 122Q232 122 224.0 130.0Q216 138 216.0 150.0Q216 162 224.0 170.0Q232 178 243.5 178.0Q255 178 263.5 170.0Q272 162 272.0 150.0Q272 138 263.5 130.0Q255 122 244 122Z\"/>","settings":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M150 211Q133 211 119.5 202.5Q106 194 97.5 180.5Q89 167 89.0 150.0Q89 133 97.5 119.5Q106 106 119.5 97.5Q133 89 150.0 89.0Q167 89 180.5 97.5Q194 106 202.5 119.5Q211 133 211.0 150.0Q211 167 202.5 180.5Q194 194 180.5 202.5Q167 211 150 211ZM108 150Q108 167 120.5 179.5Q133 192 150.0 192.0Q167 192 179.5 179.5Q192 167 192.0 150.0Q192 133 179.5 120.5Q167 108 150.0 108.0Q133 108 120.5 120.5Q108 133 108 150ZM184 275Q179 291 164.5 297.0Q150 303 135.5 297.0Q121 291 116 275L115 269Q112 261 105.0 258.0Q98 255 91 259L86 262Q71 270 56.5 264.0Q42 258 36.0 243.5Q30 229 38 214L41 209Q45 202 42.0 195.0Q39 188 31 185L25 184Q9 179 3.0 164.5Q-3 150 3.0 135.5Q9 121 25 116L31 115Q39 112 42.0 105.0Q45 98 41 91L38 86Q30 71 36.0 56.5Q42 42 56.5 36.0Q71 30 86 38L91 41Q98 45 105.0 42.0Q112 39 115 31L116 25Q121 9 135.5 3.0Q150 -3 164.5 3.0Q179 9 184 25L185 31Q188 39 195.0 42.0Q202 45 209 41L214 38Q229 30 243.5 36.0Q258 42 264.0 56.5Q270 71 262 86L259 91Q255 98 258.0 105.0Q261 112 269 115L275 116Q291 121 297.0 135.5Q303 150 297.0 164.5Q291 179 275 184L269 185Q261 188 258.0 195.0Q255 202 259 209L262 214Q270 229 264.0 243.5Q258 258 243.5 264.0Q229 270 214 262L209 259Q202 255 195.0 258.0Q188 261 185 269ZM134 270Q137 277 143.5 280.0Q150 283 156.5 280.0Q163 277 166 270L167 264Q170 256 175.0 250.0Q180 244 187.5 241.0Q195 238 203.0 238.5Q211 239 218 243L223 246Q230 249 237.0 246.5Q244 244 246.5 237.0Q249 230 246 223L243 218Q239 211 238.5 203.0Q238 195 241.0 187.5Q244 180 250.0 175.0Q256 170 264 167L270 166Q277 163 280.0 156.5Q283 150 280.0 143.5Q277 137 270 134L264 133Q256 130 250.0 125.0Q244 120 241.0 112.5Q238 105 238.5 97.0Q239 89 243 82L246 77Q249 70 246.5 63.0Q244 56 237.0 53.5Q230 51 223 54L218 57Q211 61 203.0 61.5Q195 62 187.5 59.0Q180 56 175.0 50.0Q170 44 167 36L166 30Q163 23 156.5 20.0Q150 17 143.5 20.0Q137 23 134 30L133 36Q130 44 125.0 50.0Q120 56 112.5 59.0Q105 62 97.0 61.5Q89 61 82 57L77 54Q70 51 63.0 53.5Q56 56 53.5 63.0Q51 70 54 77L57 82Q61 89 61.5 97.0Q62 105 59.0 112.5Q56 120 50.0 125.0Q44 130 36 133L30 134Q23 137 20.0 143.5Q17 150 20.0 156.5Q23 163 30 166L36 167Q44 170 50.0 175.0Q56 180 59.0 187.5Q62 195 61.5 203.0Q61 211 57 218L54 223Q51 230 53.5 237.0Q56 244 63.0 246.5Q70 249 77 246L82 243Q89 239 97.0 238.5Q105 238 112.5 241.0Q120 244 125.0 250.0Q130 256 133 264Z\"/>","sun":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M150 94Q127 94 110.5 110.5Q94 127 94.0 150.0Q94 173 110.5 189.5Q127 206 150.0 206.0Q173 206 189.5 189.5Q206 173 206.0 150.0Q206 127 189.5 110.5Q173 94 150 94ZM150 75Q170 75 187.5 85.0Q205 95 215.0 112.5Q225 130 225.0 150.0Q225 170 215.0 187.5Q205 205 187.5 215.0Q170 225 150.0 225.0Q130 225 112.5 215.0Q95 205 85.0 187.5Q75 170 75.0 150.0Q75 130 85.0 112.5Q95 95 112.5 85.0Q130 75 150 75ZM150 300Q154 300 156.5 297.5Q159 295 159 291V253Q159 249 156.5 246.5Q154 244 150.0 244.0Q146 244 143.5 246.5Q141 249 141 253V291Q141 295 143.5 297.5Q146 300 150 300ZM150 56Q154 56 156.5 53.5Q159 51 159 47V9Q159 5 156.5 2.5Q154 0 150.0 0.0Q146 0 143.5 2.5Q141 5 141 9V47Q141 51 143.5 53.5Q146 56 150 56ZM300 150Q300 146 297.5 143.5Q295 141 291 141H253Q249 141 246.5 143.5Q244 146 244.0 150.0Q244 154 246.5 156.5Q249 159 253 159H291Q295 159 297.5 156.5Q300 154 300 150ZM56 150Q56 146 53.5 143.5Q51 141 47 141H9Q5 141 2.5 143.5Q0 146 0.0 150.0Q0 154 2.5 156.5Q5 159 9 159H47Q51 159 53.5 156.5Q56 154 56 150ZM256 256Q259 253 259.0 249.5Q259 246 256 243L230 216Q227 214 223.0 214.0Q219 214 216.5 216.5Q214 219 214.0 223.0Q214 227 216 230L243 256Q246 259 249.5 259.0Q253 259 256 256ZM84 84Q86 81 86.0 77.0Q86 73 84 70L57 44Q54 41 50.5 41.0Q47 41 44.0 44.0Q41 47 41.0 50.5Q41 54 44 57L70 84Q73 86 77.0 86.0Q81 86 84 84ZM256 44Q253 41 249.5 41.0Q246 41 243 44L216 70Q214 73 214.0 77.0Q214 81 216.5 83.5Q219 86 223.0 86.0Q227 86 230 84L256 57Q259 54 259.0 50.5Q259 47 256 44ZM84 216Q81 214 77.0 214.0Q73 214 70 216L44 243Q40 247 41.5 252.0Q43 257 48.0 258.5Q53 260 57 256L84 230Q86 227 86.0 223.0Q86 219 84 216Z\"/>","moon":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M113 295Q115 291 115.5 287.0Q116 283 114 279Q97 248 98 214Q98 177 116.0 145.5Q134 114 165.5 95.5Q197 77 235 77Q249 77 263 80Q268 81 272.0 79.5Q276 78 278.5 74.5Q281 71 281.0 66.0Q281 61 278 58Q256 30 224.0 15.0Q192 0 156 0Q114 0 78.0 21.0Q42 42 21.0 77.5Q0 113 0 155Q0 203 26.5 242.0Q53 281 96 299Q100 301 105.0 299.5Q110 298 112 295ZM91 275Q58 258 38.5 225.5Q19 193 19.0 155.5Q19 118 37.5 87.0Q56 56 87.5 37.5Q119 19 156 19Q184 19 209.5 29.5Q235 40 254 60Q245 58 235 58Q192 58 156.0 79.0Q120 100 99.0 136.0Q78 172 78 214Q78 246 91 275Z\"/>","table":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M0 263Q0 278 11.0 289.0Q22 300 38 300H263Q278 300 289.0 289.0Q300 278 300 262V38Q300 22 289.0 11.0Q278 0 262 0H38Q22 0 11.0 11.0Q0 22 0 37ZM281 225H206V169H281ZM281 150H206V94H281ZM281 75H206V19H263Q270 19 275.5 24.5Q281 30 281 38ZM188 19V75H113V19ZM94 19V75H19V38Q19 30 24.5 24.5Q30 19 38 19ZM19 94H94V150H19ZM19 169H94V225H19ZM113 225V169H188V225ZM188 150H113V94H188Z\"/>","sidebar":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M0 244Q0 259 11.0 270.0Q22 281 38 281H263Q278 281 289.0 270.0Q300 259 300 244V56Q300 41 289.0 30.0Q278 19 262 19H38Q22 19 11.0 30.0Q0 41 0 56ZM94 263V38H263Q270 38 275.5 43.0Q281 48 281 56V244Q281 252 275.5 257.5Q270 263 263 263ZM75 263H38Q30 263 24.5 257.5Q19 252 19 244V56Q19 48 24.5 43.0Q30 38 38 38H75Z\"/>","external":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M162 234Q162 238 159.0 241.0Q156 244 153 244H28Q16 244 8.0 235.5Q0 227 0 216V28Q0 16 8.0 8.0Q16 0 28 0H216Q227 0 235.5 8.0Q244 16 244 28V153Q244 156 241.0 159.0Q238 162 234.0 162.0Q230 162 227.5 159.0Q225 156 225 153V28Q225 24 222.5 21.5Q220 19 216 19H28Q24 19 21.5 21.5Q19 24 19 28V216Q19 220 21.5 222.5Q24 225 28 225H153Q156 225 159.0 227.5Q162 230 162 234ZM300 291Q300 295 297.5 297.5Q295 300 291 300H197Q193 300 190.0 297.5Q187 295 187.5 291.0Q188 287 190.5 284.0Q193 281 197 281H268L115 129Q112 126 112.0 122.0Q112 118 115.0 115.0Q118 112 122.0 112.0Q126 112 129 115L281 268V197Q281 193 284.0 190.5Q287 188 291.0 188.0Q295 188 297.5 190.5Q300 193 300 197Z\"/>","folderopen":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M19 234Q19 246 27.0 254.5Q35 263 47 262H99Q111 263 122.0 256.5Q133 250 142 240Q156 225 169 225H253Q265 225 273.0 217.0Q281 209 281 197V185Q289 181 293.5 173.0Q298 165 297 156L285 60Q283 42 269.5 30.5Q256 19 239 19H61Q44 19 30.5 30.5Q17 42 15 60L3 156Q2 165 6.0 173.0Q10 181 19 185ZM38 188H263V197Q263 201 260.0 203.5Q257 206 253 206H169Q147 206 128 228Q114 244 99 244H47Q43 244 40.5 241.0Q38 238 38 234ZM31 169Q26 169 23.5 165.5Q21 162 21 158L33 62Q35 52 43.0 44.5Q51 37 61 37H239Q249 37 257.0 44.5Q265 52 267 62L279 158Q279 162 276.5 165.5Q274 169 269 169Z\"/>","up":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M150 19Q154 19 156.5 21.5Q159 24 159 28V249L218 190Q221 187 225.0 187.0Q229 187 231.5 190.0Q234 193 234.0 197.0Q234 201 232 204L157 279Q154 281 150.0 281.0Q146 281 143 279L68 204Q66 201 66.0 197.0Q66 193 68.5 190.0Q71 187 75.0 187.0Q79 187 82 190L141 249V28Q141 24 143.5 21.5Q146 19 150 19Z\"/>","down":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M31 213Q34 216 37.5 216.0Q41 216 44 213L150 107L256 213Q259 216 262.5 216.0Q266 216 269.0 213.0Q272 210 272.0 206.0Q272 202 269 200L157 87Q154 84 150.0 84.0Q146 84 143 87L31 200Q28 202 28.0 206.0Q28 210 31 213Z\"/>","left":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M213 269Q216 266 216.0 262.5Q216 259 213 256L107 150L213 44Q216 41 216.0 37.5Q216 34 213.0 31.0Q210 28 206.0 28.0Q202 28 200 31L87 143Q84 146 84.0 150.0Q84 154 87 157L200 269Q202 272 206.0 272.0Q210 272 213 269Z\"/>","right":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M87 269Q90 272 94.0 272.0Q98 272 100 269L213 157Q216 154 216.0 150.0Q216 146 213 143L100 31Q98 28 94.0 28.0Q90 28 87.0 31.0Q84 34 84.0 37.5Q84 41 87 44L193 150L87 256Q84 259 84.0 262.5Q84 266 87 269Z\"/>","close":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M260 260Q263 257 263.0 253.0Q263 249 260 246L54 40Q51 37 47.0 37.0Q43 37 40.0 40.0Q37 43 37.0 47.0Q37 51 40 54L246 260Q249 263 253.0 263.0Q257 263 260 260ZM40 260Q37 257 37.0 253.0Q37 249 40 246L246 40Q249 37 253.0 37.0Q257 37 260.0 40.0Q263 43 263.0 47.0Q263 51 260 54L54 260Q51 263 47.0 263.0Q43 263 40 260Z\"/>","sliders":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M216 263Q204 263 196.0 254.5Q188 246 187.5 234.5Q187 223 195.5 214.5Q204 206 215.5 206.0Q227 206 235.5 214.5Q244 223 244.0 234.5Q244 246 235.5 254.5Q227 263 216 262ZM170 244Q173 260 186.0 270.5Q199 281 215.5 281.0Q232 281 245.0 270.5Q258 260 262 244H300V225H262Q258 209 245.0 198.0Q232 187 215.5 187.0Q199 187 186.0 198.0Q173 209 170 225H0V244ZM84 169Q73 169 64.5 160.5Q56 152 56.0 140.5Q56 129 64.5 121.0Q73 113 84.5 113.0Q96 113 104.0 121.0Q112 129 112.5 140.5Q113 152 104.5 160.5Q96 169 84 169ZM38 150Q42 166 55.0 177.0Q68 188 84.5 188.0Q101 188 114.0 177.0Q127 166 130 150H300V131H130Q127 115 114.0 104.5Q101 94 84.5 94.0Q68 94 55.0 104.5Q42 115 38 131H0V150ZM216 75Q204 75 196.0 67.0Q188 59 188.0 47.0Q188 35 196.0 27.0Q204 19 215.5 19.0Q227 19 235.5 27.0Q244 35 244.0 47.0Q244 59 235.5 67.0Q227 75 216 75ZM170 56Q173 73 186.0 83.5Q199 94 215.5 94.0Q232 94 245.0 83.5Q258 73 262 56H300V38H262Q258 21 245.0 10.5Q232 0 215.5 0.0Q199 0 186.0 10.5Q173 21 170 38H0V56Z\"/>","circle":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M150 19Q114 19 84.0 36.5Q54 54 36.5 84.0Q19 114 19.0 150.0Q19 186 36.5 216.0Q54 246 84.0 263.5Q114 281 150.0 281.0Q186 281 216.0 263.5Q246 246 263.5 216.0Q281 186 281.0 150.0Q281 114 263.5 84.0Q246 54 216.0 36.5Q186 19 150 19ZM150 0Q191 0 225.5 20.0Q260 40 280.0 74.5Q300 109 300.0 150.0Q300 191 280.0 225.5Q260 260 225.5 280.0Q191 300 150.0 300.0Q109 300 74.5 280.0Q40 260 20.0 225.5Q0 191 0.0 150.0Q0 109 20.0 74.5Q40 40 74.5 20.0Q109 0 150 0Z\"/>","pause":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M150 19Q114 19 84.0 36.5Q54 54 36.5 84.0Q19 114 19.0 150.0Q19 186 36.5 216.0Q54 246 84.0 263.5Q114 281 150.0 281.0Q186 281 216.0 263.5Q246 246 263.5 216.0Q281 186 281.0 150.0Q281 114 263.5 84.0Q246 54 216.0 36.5Q186 19 150 19ZM150 0Q191 0 225.5 20.0Q260 40 280.0 74.5Q300 109 300.0 150.0Q300 191 280.0 225.5Q260 260 225.5 280.0Q191 300 150.0 300.0Q109 300 74.5 280.0Q40 260 20.0 225.5Q0 191 0.0 150.0Q0 109 20.0 74.5Q40 40 74.5 20.0Q109 0 150 0ZM94 183Q94 193 100.5 199.5Q107 206 117.0 206.0Q127 206 134.0 199.5Q141 193 141 183V117Q141 107 134.0 100.5Q127 94 117.0 94.0Q107 94 100.5 100.5Q94 107 94 117ZM159 183Q159 193 166.0 199.5Q173 206 183.0 206.0Q193 206 199.5 199.5Q206 193 206 183V117Q206 107 199.5 100.5Q193 94 183.0 94.0Q173 94 166.0 100.5Q159 107 159 117Z\"/>","bookmark":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M38 263Q38 278 48.5 289.0Q59 300 75 300H225Q241 300 252.0 289.0Q263 278 263 262V9Q262 4 257.5 1.0Q253 -2 248 2L150 54L52 2Q47 -2 42.5 1.0Q38 4 38 9ZM75 281Q67 281 61.5 275.5Q56 270 56 263V27L145 73Q150 77 155 73L244 27V263Q244 270 238.5 275.5Q233 281 225 281Z\"/>","fullscreen":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M28 281Q24 281 21.5 278.5Q19 276 19 272V197Q19 193 16.0 190.5Q13 188 9.0 188.0Q5 188 2.5 190.5Q0 193 0 197V272Q0 284 8.0 292.0Q16 300 28 300H103Q107 300 110.0 297.5Q113 295 113.0 291.0Q113 287 110.0 284.0Q107 281 103 281ZM188 291Q188 295 190.5 297.5Q193 300 197 300H272Q284 300 292.0 292.0Q300 284 300 272V197Q300 193 297.5 190.0Q295 187 291.0 187.5Q287 188 284.0 190.5Q281 193 281 197V272Q281 276 278.5 278.5Q276 281 272 281H197Q193 281 190.5 284.0Q188 287 187 291ZM9 113Q13 112 16.0 109.5Q19 107 19 103V28Q19 24 21.5 21.5Q24 19 28 19H103Q107 19 110.0 16.0Q113 13 113.0 9.0Q113 5 110.0 2.5Q107 0 103 0H28Q16 0 8.0 8.0Q0 16 0 28V103Q0 107 2.5 110.0Q5 113 9 113ZM291 113Q295 113 297.5 110.0Q300 107 300 103V28Q300 16 292.0 8.0Q284 0 272 0H197Q193 0 190.0 2.5Q187 5 187.5 9.0Q188 13 190.5 16.0Q193 19 197 19H272Q276 19 278.5 21.5Q281 24 281 28V103Q281 107 284.0 110.0Q287 113 291 113Z\"/>","play":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M203 150 94 213V87ZM217 163Q225 159 225.0 150.0Q225 141 217 137L98 68Q91 63 83.0 67.5Q75 72 75 81V219Q75 228 83.0 232.5Q91 237 98 232Z\"/>","edit":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M228 297Q230 300 234.0 300.0Q238 300 241 297L297 241Q300 238 300.0 234.0Q300 230 297 228L110 40Q108 39 107 38L13 1Q7 -2 2.5 2.5Q-2 7 1 13L38 107Q39 108 40 110ZM210 253 253 210 277 234 234 277ZM240 197 197 240 75 118V113H84Q88 112 91.0 109.5Q94 107 94 103V94H103Q107 94 110.0 91.0Q113 88 113 84V75H118ZM57 100 55 98 26 26 98 55 100 57Q97 58 95.5 60.5Q94 63 94 66V75H84Q80 75 77.5 77.5Q75 80 75 84V94H66Q63 94 60.5 95.5Q58 97 57 100Z\"/>","trash":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M103 197Q107 197 110.0 194.0Q113 191 113 188V75Q112 71 109.5 68.5Q107 66 103.0 66.0Q99 66 96.5 68.5Q94 71 94 75V188Q94 191 96.5 194.0Q99 197 103 197ZM150 197Q154 197 156.5 194.0Q159 191 159 188V75Q159 71 156.5 68.5Q154 66 150.0 66.0Q146 66 143.5 68.5Q141 71 141 75V188Q141 191 143.5 194.0Q146 197 150 197ZM206 188Q206 191 203.5 194.0Q201 197 197.0 197.0Q193 197 190.0 194.0Q187 191 187 188V75Q188 71 190.5 68.5Q193 66 197.0 66.0Q201 66 203.5 68.5Q206 71 206 75ZM272 244Q272 236 266.5 230.5Q261 225 253 225H244V56Q244 41 233.0 30.0Q222 19 206 19H94Q78 19 67.0 30.0Q56 41 56 56V225H47Q39 225 33.5 230.5Q28 236 28 244V263Q28 270 33.5 275.5Q39 281 47 281H113Q112 289 117.5 294.5Q123 300 131 300H169Q177 300 182.5 294.5Q188 289 188 281H253Q261 281 266.5 275.5Q272 270 272 263ZM77 225 75 224V56Q75 48 80.5 43.0Q86 38 94 38H206Q214 38 219.5 43.0Q225 48 225 56V224L223 225ZM47 244V263H253V244Z\"/>","file":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M263 216V38Q263 22 252.0 11.0Q241 0 225 0H75Q59 0 48.0 11.0Q37 22 37 37V263Q38 278 48.5 289.0Q59 300 75 300H178ZM206 216Q195 216 186.5 224.0Q178 232 178 244V281H75Q67 281 61.5 275.5Q56 270 56 263V38Q56 30 61.5 24.5Q67 19 75 19H225Q233 19 238.5 24.5Q244 30 244 38V216Z\"/>","tick":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M260 232Q263 229 263.0 225.0Q263 221 260 218L129 87Q126 84 122.0 84.0Q118 84 115 87L50 153Q47 155 47.0 159.0Q47 163 49.5 166.0Q52 169 56.0 169.0Q60 169 63 166L122 107L246 232Q249 234 253.0 234.0Q257 234 260 232Z\"/>","back":"<path fill=\"currentColor\" stroke=\"none\" transform=\"translate(0 24) scale(.08 -.08)\" d=\"M281 150Q281 154 278.5 156.5Q276 159 272 159H51L110 218Q113 221 113.0 225.0Q113 229 110.0 231.5Q107 234 103.0 234.0Q99 234 96 232L21 157Q19 154 19.0 150.0Q19 146 21 143L96 68Q99 66 103.0 66.0Q107 66 110.0 68.5Q113 71 113.0 75.0Q113 79 110 82L51 141H272Q276 141 278.5 143.5Q281 146 281 150Z\"/>"};

function compactMenu(trigger,entries,getValue,selectValue){
  trigger.type='button';trigger.setAttribute('aria-haspopup','listbox');trigger.setAttribute('aria-expanded','false');
  const popup=document.createElement('div');popup.className='compact-menu';popup.setAttribute('popover','auto');popup.setAttribute('role','listbox');popup.setAttribute('aria-label',trigger.getAttribute('aria-label')||trigger.title||'Выбор');
  const owner=trigger.closest('.popup')||document.body;owner.append(popup);
  function update(){const value=getValue();popup.replaceChildren();for(const [v,label] of entries()){const b=document.createElement('button');b.type='button';b.textContent=label;b.dataset.value=v;b.setAttribute('role','option');b.setAttribute('aria-selected',String(v===value));b.onclick=()=>{popup.hidePopover();selectValue(v);if(trigger.isConnected)trigger.focus({preventScroll:true})};popup.append(b)}}
  function position(){const r=trigger.getBoundingClientRect();const w=Math.min(Math.max(r.width,158),innerWidth-24);popup.style.width=w+'px';popup.style.left=Math.max(8,Math.min(r.left,innerWidth-w-8))+'px';popup.style.top=Math.max(8,Math.min(r.bottom+4,innerHeight-popup.offsetHeight-8))+'px'}
  function open(){if(popup.matches(':popover-open')){popup.hidePopover();return}update();popup.showPopover();position();trigger.setAttribute('aria-expanded','true');(popup.querySelector('[aria-selected=true]')||popup.firstElementChild)?.focus({preventScroll:true})}
  trigger.onclick=e=>{e.preventDefault();e.stopPropagation();open()};trigger.addEventListener('keydown',e=>{if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();if(!popup.matches(':popover-open'))open()}});
  popup.addEventListener('toggle',()=>{trigger.setAttribute('aria-expanded',String(popup.matches(':popover-open')))});
  popup.addEventListener('keydown',e=>{const list=[...popup.children];const i=list.indexOf(document.activeElement);if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){e.preventDefault();list[e.key==='Home'?0:e.key==='End'?list.length-1:(i+(e.key==='ArrowDown'?1:-1)+list.length)%list.length]?.focus()}else if(e.key==='Escape'){e.preventDefault();popup.hidePopover();trigger.focus({preventScroll:true})}});
  return popup;
}
function decorateSelect(select,svg){if(!select||select.dataset.compact)return;select.dataset.compact='1';const b=document.createElement('button');b.className='select-button';b.setAttribute('aria-label',select.getAttribute('aria-label')||'Выбор');select.after(b);select.hidden=true;select.tabIndex=-1;const update=()=>{b.replaceChildren(document.createTextNode(select.selectedOptions[0]?.textContent||''));const s=document.createElement('span');s.innerHTML=svg;b.append(s);b.hidden=select.dataset.hideCompact==='1'};compactMenu(b,()=>[...select.options].map(o=>[o.value,o.textContent]),()=>select.value,v=>{select.value=v;update();select.dispatchEvent(new Event('input',{bubbles:true}));select.dispatchEvent(new Event('change',{bubbles:true}))});select.addEventListener('input',update);select.addEventListener('change',update);update();return update}

const statusNames={unread:'Не начато',reading:'В процессе',done:'Завершено',paused:'Отложено'};
Object.assign(paths,{"status-unread":"<circle cx=\"12\" cy=\"12\" r=\"8.5\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"1.7\"/>","status-reading":"<circle cx=\"12\" cy=\"12\" r=\"8.5\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"1.7\"/><path d=\"M12 3.5a8.5 8.5 0 0 1 0 17z\" fill=\"currentColor\" stroke=\"none\"/>","status-done":"<circle cx=\"12\" cy=\"12\" r=\"9\" fill=\"currentColor\" stroke=\"none\"/>","status-paused":"<circle cx=\"12\" cy=\"12\" r=\"8.5\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"1.7\"/><path d=\"M10 8v8m4-8v8\" stroke=\"currentColor\" stroke-width=\"1.7\" stroke-linecap=\"round\" fill=\"none\"/>","bookmarkfill":"<path transform=\"scale(1.5)\" fill=\"currentColor\" stroke=\"none\" d=\"M2 2a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v13.5a.5.5 0 0 1-.8.4L8 12l-5.2 3.9a.5.5 0 0 1-.8-.4z\"/>"});
const statusIcons={unread:'status-unread',reading:'status-reading',done:'status-done',paused:'status-paused'};
let controls=false,panel='',chapters=[],pointer=null;
const icon=n=>`<svg viewBox="0 0 24 24" aria-hidden="true">${paths[n]||''}</svg>`;
Object.assign(paths,{left:'<path d="m15 6-6 6 6 6"/>',right:'<path d="m9 6 6 6-6 6"/>',down:'<path d="m6 9 6 6 6-6"/>'});
document.querySelectorAll('[data-icon]').forEach(b=>b.innerHTML=icon(b.dataset.icon));
let panelSide='right';try{panelSide=localStorage.getItem('libra-panel-side')==='left'?'left':'right'}catch{}
function setPanelSide(v){panelSide=v==='left'?'left':'right';document.documentElement.dataset.panelSide=panelSide;try{localStorage.setItem('libra-panel-side',panelSide)}catch{}}
setPanelSide(panelSide);
function syncMenuSlider(value,max,min=0){
 const slider=$('menuProgress');slider.min=String(min);slider.max=String(max);slider.value=String(value);slider.disabled=max<=min;slider.style.setProperty('--pct',(max>min?100*(value-min)/(max-min):100)+'%');
}
$('menuProgress').addEventListener('input',e=>{const x=e.target;const min=Number(x.min),max=Number(x.max);x.style.setProperty('--pct',(max>min?100*(Number(x.value)-min)/(max-min):100)+'%')});

function el(tag,txt='',cls=''){const e=document.createElement(tag);e.textContent=txt;if(cls)e.className=cls;return e}
function closePopup(restore=false){const wasOpen=!$('popup').hidden;panel='';$('popup').hidden=true;$('popup').replaceChildren();$('statusToggle').setAttribute('aria-expanded','false');$('identity').setAttribute('aria-expanded','false');if(restore===true&&wasOpen)panelFocus.restore()}
function closeOutline(restore=false){const wasOpen=!$('outline').hidden;cancelDestinationCheck();cancelContentsFind();cancelAI();$('outline').hidden=true;$('outlineToggle').setAttribute('aria-expanded','false');if(restore===true&&wasOpen)panelFocus.restore()}
function showControls(v,focusStage=true){if(v&&ink.enabled&&!ink.blocked())ink.stop();controls=v;$('readerNav').hidden=!v;document.body.classList.toggle('show-controls',v);$('toolbar').classList.toggle('off',!v);$('toolbar').inert=!v;if(!v){closePopup();closeOutline();panelFocus.clear();if(focusStage)stage.focus({preventScroll:true})}$('hint').classList.add('fade');workspaceMenu(v)}
function toggleTab(t){if(!$('outline').hidden&&tab===t)closeOutline(true);else openTab(t)}
function pop(name,title,left=false){if(panel===name){closePopup(true);return null}panelFocus.capture();closePopup();closeOutline();showControls(true);panel=name;const p=$('popup');p.replaceChildren();p.className='popup'+(left?' left':'');p.dataset.panel=name;p.hidden=false;const h=el('div','','pophead');const heading=el('h2',title);heading.id='popupTitle';h.append(heading);const b=el('button','','icon');b.innerHTML=icon('close');b.setAttribute('aria-label','Закрыть');b.onclick=()=>closePopup(true);h.append(b);p.append(h);panelFocus.enter(b);return p}
function row(text,sub,fn,active=false,ico='list',end=''){const b=el('button','','result'+(active?' active':''));const i=el('span');i.innerHTML=icon(ico);const m=el('span','','meta');m.append(el('strong',text));if(sub)m.append(el('small',sub));b.append(i,m);if(end)b.append(el('span',end,'mini'));b.onclick=fn;return b}
async function prepareReaderExit(strict=true){
 if(ink.blocked()||annotationUI.blocked()||bookmarkBusy||outlineBusy||jumpHistory.busy||rendering||document.querySelector('dialog[open]')){statusText('Заверши текущую операцию.');return false}
 if(draftLatest!==draftSaved||draftWriting){if(!await flushDraft()&&(strict||!confirm('Черновик не сохранён. Всё равно выйти?')))return false}
 clearTimeout(scrollTimer);if(doc&&ready)persist(readingAction());await queue;
 if(saveError&&(strict||!confirm('Позиция не сохранена. Продолжить?')))return false;
 return true
}
async function navigate(rel){
 if(!await prepareReaderExit(inWorkspace()))return;
 if(inWorkspace()){if(!workspaceNavigate(rel))statusText('Не удалось открыть книгу в рабочем пространстве.');return}
 location.href=rel?(/\.(epub|fb2|fb2\.zip)$/i.test(rel)?'/ebook':'/reader')+'?path='+encodeURIComponent(rel):'/'
}
async function quick(){const p=pop('quick','Быстрый доступ',true);if(!p)return;$('identity').setAttribute('aria-expanded','true');const q=el('input','','searchbox');q.placeholder='Название или автор';q.setAttribute('aria-label','Найти книгу');const list=el('div','','quick-list');p.append(q,list);q.focus({preventScroll:true});try{const r=await fetch('/reader/catalog');if(!r.ok)throw Error('Каталог недоступен');const books=await r.json();if(panel!=='quick'||!p.contains(q))return;function draw(){list.replaceChildren();const words=q.value.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);const matches=words.length?books.filter(b=>words.every(w=>(b.title+' '+b.author+' '+b.path).toLocaleLowerCase().includes(w))).slice(0,50):books.filter(b=>b.page||Number.isInteger(b.chapter)||b.path===path).slice(0,8);if(!words.length)list.append(el('p','Недавние','quick-caption'));for(const b of matches){const button=el('button','','result'+(b.path===path?' active':''));const m=el('span','','meta');m.append(el('strong',b.title));if(b.author)m.append(el('small',b.author));button.append(m);if(b.page)button.append(el('span','стр. '+b.page,'mini'));else if(Number.isInteger(b.chapter))button.append(el('span','разд. '+(b.chapter+1),'mini'));button.onclick=()=>b.path===path?closePopup():navigate(b.path);list.append(button)}if(!matches.length)list.append(el('p',words.length?'Ничего не найдено':'Начните вводить название или автора.'))}q.oninput=draw;q.onkeydown=e=>{if(e.key==='Enter')list.querySelector('button')?.click()};draw()}catch(e){if(p.contains(list))list.textContent=e.message}}
function statusMenu(){if(!ready||!info.tracked)return;const p=pop('status','Статус');if(!p)return;$('statusToggle').setAttribute('aria-expanded','true');const list=el('div','','status-list');list.setAttribute('role','menu');for(const [key,label] of Object.entries(statusNames)){const b=el('button',label,'status-option');b.insertAdjacentHTML('afterbegin',icon(statusIcons[key]));b.dataset.status=key;b.setAttribute('role','menuitemradio');b.setAttribute('aria-checked',String(info.status===label));b.onclick=()=>{persist('status:'+key);closePopup(true)};list.append(b)}p.append(list);list.querySelector('[aria-checked=true]')?.focus({preventScroll:true})}
function choice(p,label,options,active,fn){p.append(el('p',label));const d=el('div','','choice');for(const [v,t] of options){const b=el('button',t);b.setAttribute('aria-pressed',String(v===active));b.onclick=()=>{fn(v);d.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',String(x===b)))};d.append(b)}p.append(d)}
function appearance(){const p=pop('appearance','Вид чтения');if(!p)return;choice(p,'Тема',[['white','Белая'],['light','Бумага'],['dark','Чернила'],['black','Чёрная']],document.documentElement.dataset.theme,v=>{changeTheme(v);if(v==='white'||v==='black'){const tone=v==='black'?'night':'original';document.documentElement.dataset.pageTone=tone;try{localStorage.setItem('libra-page-tone',tone)}catch{}const choices=p.querySelectorAll('.choice')[1];choices?.querySelectorAll('button').forEach((b,i)=>b.setAttribute('aria-pressed',String(i===(tone==='night'?2:0))))}});choice(p,'Страницы PDF',[['original','Оригинал'],['sepia','Сепия'],['night','Ночь']],document.documentElement.dataset.pageTone||'original',v=>{document.documentElement.dataset.pageTone=v;try{localStorage.setItem('libra-page-tone',v)}catch{}});if(doc){choice(p,'Режим',[['continuous','Прокрутка'],['single','Страница'],['spread','Разворот']],mode,setMode);const d=el('div','','option');d.append(el('span','Масштаб'));const z=$('zoom').cloneNode(true);z.removeAttribute('id');z.value=zoom;z.onchange=()=>{zoom=z.value;syncZoom();render(current,'position',false,true)};d.append(z);p.append(d);decorateSelect(z,icon('down'))}choice(p,'Сторона панелей',[['left','Слева'],['right','Справа']],panelSide,setPanelSide);p.append(row('Полноэкранный режим','',()=>{if(document.fullscreenElement)document.exitFullscreen?.();else document.documentElement.requestFullscreen?.().catch(()=>{});closePopup()},false,'fullscreen'))}
async function planCurrentReading(){
 if(!ready||!info?.tracked)return;
 if(inWorkspace()){if(!await prepareReaderExit())return;closePopup();if(!workspacePlan({token:info.token,signature:info.sourceSignature,unit:current,label:'Страница '+current}))statusText('Не удалось открыть планировщик.');return}
 if(await prepareReaderExit())location.href='/?planReading='+encodeURIComponent(path)
}
function additionalTools(){const p=pop('tools','Инструменты');if(!p)return;p.append(el('h3','Обучение','reader-tool-heading'));if(ready&&info?.tracked)p.append(outlineButton('Запланировать чтение',planCurrentReading));p.append(outlineButton('Учёба',()=>annotationUI.study()),el('h3','Аннотации','reader-tool-heading'),outlineButton('Ввести формулу LaTeX',()=>annotationUI.formula()),outlineButton('Рукописные заметки',()=>{if(!ready||ink.blocked())return;regions.clear();loupe.off();annotationUI.hide();closePopup();showControls(false);ink.start()}),outlineButton('Закладки областей',()=>regions.list()),el('h3','Просмотр документа','reader-tool-heading'),outlineButton(loupe.enabled?'Выключить лупу':'Лупа для формул',()=>{loupe.toggle();closePopup();showControls(false)}));p.append(el('h3','Работа с PDF','reader-tool-heading'));if(!hasNativeOutline&&doc)p.append(row('Отметить как страницу оглавления',markedContents.has(current)?'Уже отмечена':'Добавить текущую страницу',()=>{markedContents.add(current);openTab('toc');showContentsSetup()},false,'search'));choice(p,'Язык OCR',[['rus+eng','Рус + Eng'],['eng','English'],['spa+eng','Esp + Eng'],['fra+eng','Fr + Eng']],ocrLanguage,v=>{ocrLanguage=v;try{localStorage.setItem('libra-ocr-language',v)}catch{}});p.append(row('Распознать страницу (OCR)','Локально, без изменения PDF',recognizeCurrent,false,'search'));p.append(row('Внешний просмотрщик','',()=>$('external').click(),false,'external'))}
function turn(d){if(!ready||jumpHistory.busy||ink.blocked())return;const n=clamp((rendering?requested:current)+d*(mode==='spread'?2:1));if(n===(rendering?requested:current))return;render(n,readingAction())}
function updateChapter(n){let c=null;for(const x of chapters){if(x.page>n)break;c=x}const label=c?.title||'PDF';$('chapter').textContent=label;$('chapter').title=c?.title||'Оглавление';$('menuChapterTitle').textContent=label;$('menuChapter').title=c?.title||'Оглавление';const next=chapters.find(x=>x.page>n);const remaining=Math.max(0,(next?next.page-1:doc.numPages)-Math.min(doc.numPages,n+(mode==='spread'?1:0)));$('menuRemaining').textContent='ещё '+remaining+' стр.';highlightToc(n)}
async function indexChapters(items){const a=[];for(const x of tocEntries){try{const dest=x.item.dest,d=typeof dest==='string'?await doc.getDestination(dest):dest;if(!d)continue;const ref=d[0],ix=Number.isInteger(ref)?ref:await doc.getPageIndex(ref);if(ix>=0&&ix<doc.numPages){x.page=ix+1;x.num.textContent=String(x.page);a.push({page:x.page,title:x.item.title||'Раздел'})}}catch{}}chapters=a.sort((a,b)=>a.page-b.page);updateChapter(current);highlightToc(current)}
$('library').onclick=()=>navigate(null);$('identity').onclick=quick;$('appearance').onclick=appearance;$('readerTools').onclick=additionalTools;$('marksToggle').onclick=()=>$('bookmark').click();$('marksList').onclick=()=>annotationUI.notebook();$('chapter').onclick=()=>toggleTab('toc');$('closeOutline').onclick=()=>closeOutline(true);$('statusToggle').onclick=statusMenu;
function addMarkButton(){const b=el('button','+ Добавить текущую страницу','result add-mark');b.onclick=()=>$('bookmark').click();$('marks').prepend(b);showBookmark()}
const originalDraw=drawBookmarks;drawBookmarks=function(){originalDraw();addMarkButton()};
$('position').onclick=()=>{if(!doc)return;const p=pop('jump','Перейти к странице');if(!p)return;const d=el('div','','jump');const i=el('input');i.type='number';i.min=1;i.max=doc.numPages;i.value=current;i.setAttribute('aria-label','Номер страницы');const b=el('button','Перейти');b.onclick=()=>{jumpPage(i.value);closePopup()};i.onkeydown=e=>{if(e.key==='Enter')b.click()};d.append(i,b);p.append(d);i.focus();i.select()};

$('menuChapter').onclick=()=>$('chapter').click();$('menuPosition').onclick=()=>$('position').click();
$('menuProgress').onchange=e=>{if(ready)jumpPage(Number(e.target.value))};
$('progress').onclick=e=>{if(ready)jumpPage(Math.ceil(e.clientX/innerWidth*doc.numPages))};$('progress').onkeydown=e=>{if(ready&&['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();e.stopPropagation();render(current+(e.key==='ArrowRight'?1:-1),readingAction())}};
stage.addEventListener('pointerdown',e=>pointer={x:e.clientX,y:e.clientY});stage.addEventListener('click',e=>{if(e.button!==0||e.ctrlKey||e.altKey||e.shiftKey||e.metaKey||String(getSelection()).trim()||!pointer||Math.hypot(e.clientX-pointer.x,e.clientY-pointer.y)>6||e.target.closest('button,a,input,select'))return;showControls(!controls)});
const annotationUI=annotations({
 path,stage,signature:()=>info?.sourceSignature,unit:()=>current,jumpUnit:n=>{closePopup();jumpPage(n)},openStudy:()=>ready?pop('study','Учёба',true):null,roots:()=>[...sheet.querySelectorAll('.textLayer[data-annotation-unit]')],
 post,message:statusText,go:n=>render(n,readingAction()),travel:fn=>jumpHistory.jump(fn),
 label:n=>'Страница '+n,marks:()=>info?.bookmarks||[],
 markLabel:b=>'Страница '+b.page,goMark:b=>jumpPage(b.page),
 removeMark:async(b,expected)=>{if(bookmarkBusy)throw Error('Закладка ещё сохраняется');bookmarkBusy=true;showBookmark();try{const result=await post('/api/reader-bookmark',{path,page:b.page,pages:doc.numPages,action:'remove',label:'',expected});info.bookmarks=result.bookmarks;drawBookmarks();statusText('Закладка удалена')}finally{bookmarkBusy=false;showBookmark()}},
 openPanel:()=>ready?pop('notebook','Блокнот',true):null,
 closePanel:()=>{closePopup();closeOutline()}
});
const ink=attachInk({stage,sheet,identity:()=>({path,signature:info.sourceSignature,pages:doc.numPages}),post,ready:()=>ready&&!!doc,current:()=>current,status:statusText});
const loupe=attachLoupe(stage);
const regions=attachRegions({stage,identity:()=>({path,signature:info.sourceSignature,pages:doc.numPages}),post,openPanel:()=>ready?pop('regions','Закладки областей',true):null,closePanel:()=>{closePopup();closeOutline();showControls(false);loupe.off();ink.stop()},go:async (n,focus)=>jumpHistory.jump(async()=>{await render(n,readingAction());const root=await pdfPageElement(n);if(!root||current!==n)return false;focus(root);return true}),status:statusText});
const readingStats=attachReadingStats({
 post,identity:()=>info?{path,signature:info.sourceSignature}:null,
 measure:()=>doc?{fraction:(current-1)/Math.max(1,doc.numPages),maxStep:2.01/doc.numPages}:null,
 reading:()=>ready&&workspaceVisible()&&!jumpHistory.busy&&!rendering&&!controls&&!document.body.classList.contains('region-selecting')&&!ink.enabled&&!document.querySelector('.annotation-menu:not([hidden])')&&!!sheet.querySelector('.textLayer[data-annotation-unit="'+current+'"]')
});
$('readingStats').onclick=()=>{if(!ready||!doc)return;const p=pop('reading-stats','Статистика чтения');if(p)showReadingStats(p,readingStats,current+' из '+doc.numPages+' стр. · '+Math.round(current/doc.numPages*100)+'%',{book:(doc.numPages-current)/doc.numPages,chapter:((chapters.find(x=>x.page>current)?.page??doc.numPages+1)-1-current)/doc.numPages})};
connectWorkspace(prepareReaderExit,v=>{if(controls!==v)showControls(v,false)});
try{document.documentElement.dataset.pageTone=localStorage.getItem('libra-page-tone')||'original'}catch{}setTimeout(()=>$('hint').classList.add('fade'),4500);init();
