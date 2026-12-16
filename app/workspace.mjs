// The ordinary reader shell retains distinct live book tabs and shares menu visibility.
const $=id=>document.getElementById(id);
const tabs=$('workspaceTabs'),panes=$('workspacePanes'),picker=$('workspacePicker'),results=$('workspaceResults'),query=$('workspaceQuery');
const maxTabs=4,books=new Map(),opened=new Map();
const tools=$('workspaceTools'),primaryTools=$('workspacePrimaryTools'),overflow=$('workspaceOverflow'),more=$('workspaceMore'),divider=$('workspaceDivider');
const narrow=matchMedia('(max-width:760px)'),compact=matchMedia('(max-width:420px)'),stacked=matchMedia('(max-width:720px)');
const essential=new Set(['outlineToggle','tocBtn','marksList','marksBtn','appearance','appearanceBtn']),alwaysVisible=new Set(['outlineToggle','tocBtn']);
function closeOverflow(){if(overflow.matches(':popover-open'))overflow.hidePopover()}
function clearTools(){closeOverflow();primaryTools.replaceChildren();overflow.replaceChildren();more.hidden=true}
function arrangeTools(){
 const wasFocused=document.activeElement,wasOverflow=overflow.contains(wasFocused);
 for(const [id,proxy] of toolButtons){const parent=(compact.matches&&!alwaysVisible.has(id))||(!compact.matches&&narrow.matches&&!essential.has(id))?overflow:primaryTools;if(proxy.parentElement!==parent)parent.append(proxy)}
 more.hidden=![...overflow.children].some(b=>b.matches('button')&&!b.hidden);if(more.hidden)closeOverflow();
 if(wasFocused?.matches('[data-reader-control]')&&wasFocused.isConnected&&document.activeElement!==wasFocused){if(!overflow.contains(wasFocused)||overflow.matches(':popover-open'))wasFocused.focus({preventScroll:true});else more.focus({preventScroll:true})}
 if(wasOverflow&&more.hidden&&wasFocused?.isConnected&&!wasFocused.hidden)wasFocused.focus({preventScroll:true});
}
more.onclick=()=>{if(overflow.matches(':popover-open')){closeOverflow();return}overflow.showPopover();const r=more.getBoundingClientRect();overflow.style.top=(r.bottom+6)+'px';overflow.style.left=Math.max(8,Math.min(innerWidth-overflow.offsetWidth-8,r.right-overflow.offsetWidth))+'px';overflow.querySelector('button:not(:disabled):not([hidden])')?.focus({preventScroll:true})};
overflow.addEventListener('toggle',()=>more.setAttribute('aria-expanded',String(overflow.matches(':popover-open'))));
overflow.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();closeOverflow();more.focus({preventScroll:true})}});
narrow.addEventListener('change',arrangeTools);compact.addEventListener('change',arrangeTools);
let toolSource=null,toolObserver=null,toolButtons=new Map();
function activeRecord(){return opened.get(active)}
function refreshTools(){
 const record=activeRecord();
 let source=null;
 try{source=record?.frame.contentDocument?.querySelector('#toolbar .tools')||null}catch{}
 if(source!==toolSource){
  toolObserver?.disconnect();toolObserver=null;toolSource=source;toolButtons.clear();clearTools();
  if(source){
   toolObserver=new MutationObserver(refreshTools);
   toolObserver.observe(source,{subtree:true,childList:true,attributes:true,characterData:true})
  }
 }
 if(!source)return;
 const originals=[...source.querySelectorAll('button[id]')];
 if(originals.length!==toolButtons.size||originals.some(b=>!toolButtons.has(b.id))){
  clearTools();toolButtons.clear();
  for(const original of originals){
   const id=original.id,proxy=button('',()=>{
    // Re-resolve the current reader at click time; never dispatch to a stale tab.
    const current=activeRecord();
    if(busy||planDialog.open||!menuOpen||current!==record||!visible(current.path))return;
    const doc=current.frame.contentDocument,action=doc?.getElementById(id);
    if(!action||action.disabled||doc.querySelector('dialog[open]'))return;
    if(overflow.contains(proxy)){closeOverflow();more.focus({preventScroll:true})}
    action.click();
    refreshTools()
   });
   proxy.dataset.readerControl=id;
   toolButtons.set(id,proxy);primaryTools.append(proxy)
  }
 }
 for(const original of originals){
  const proxy=toolButtons.get(original.id);
  proxy.className=original.className;proxy.disabled=busy||original.disabled;
  proxy.hidden=original.hidden;
  for(const name of ['title','aria-label','aria-pressed','aria-expanded','aria-haspopup','data-current']){
   const value=original.getAttribute(name);
   if(value===null)proxy.removeAttribute(name);else proxy.setAttribute(name,value)
  }
  proxy.dataset.toolLabel=original.getAttribute('aria-label')||original.title||original.textContent;
  // Trusted local reader markup; clone only the display, not IDs or handlers.
  const markup=original.innerHTML;
  if(proxy.dataset.renderedMarkup!==markup){
   proxy.replaceChildren(...[...original.childNodes].map(n=>document.importNode(n,true)));
   proxy.dataset.renderedMarkup=markup
  }
 }
 arrangeTools()
}
let primary=null,secondary=null,active=null,busy=false,pickMode='open',menuOpen=false,syncingMenu=false,nextTabId=0,pickerLimit=80;
const initialURL=new URL(location.href);let initialPending=true,sessionReady=false,splitRatio=50;
const sessionKey='libra-reader-session-v1',persistentKey='libra-reader-session-persistent-v1';
function readSession(persistent=false){try{const x=JSON.parse((persistent?localStorage:sessionStorage).getItem(persistent?persistentKey:sessionKey)||'null');if(!x||!Array.isArray(x.paths)||x.paths.length>maxTabs||!x.paths.every(p=>typeof p==='string')||new Set(x.paths).size!==x.paths.length)return null;return x}catch{return null}}
function saveSession(){if(!sessionReady||busy)return;const value=JSON.stringify({paths:[...opened.keys()],primary,secondary,active,ratio:splitRatio});try{sessionStorage.setItem(sessionKey,value)}catch{}try{localStorage.setItem(persistentKey,value)}catch{}}
function setRatio(n){splitRatio=Math.min(75,Math.max(25,Math.round(Number(n)||50)));panes.style.setProperty('--workspace-ratio',splitRatio+'%');divider.setAttribute('aria-valuenow',String(splitRatio));divider.setAttribute('aria-valuetext',splitRatio+'% / '+(100-splitRatio)+'%');saveSession()}
function syncDivider(){divider.hidden=!secondary;divider.setAttribute('aria-orientation',stacked.matches?'horizontal':'vertical')}
stacked.addEventListener('change',syncDivider);
let drag=null;
divider.addEventListener('pointerdown',e=>{if(e.button!==0||!secondary||busy)return;e.preventDefault();divider.focus({preventScroll:true});drag=e.pointerId;divider.setPointerCapture(drag);panes.classList.add('is-resizing')});
divider.addEventListener('pointermove',e=>{if(drag!==e.pointerId)return;const r=panes.getBoundingClientRect();setRatio(100*(stacked.matches?(e.clientY-r.top)/r.height:(e.clientX-r.left)/r.width))});
function stopDrag(e){if(drag!==e.pointerId)return;drag=null;panes.classList.remove('is-resizing')}
for(const type of ['pointerup','pointercancel','lostpointercapture'])divider.addEventListener(type,stopDrag);
divider.addEventListener('dblclick',()=>setRatio(50));
divider.addEventListener('keydown',e=>{const delta=stacked.matches?{ArrowUp:-5,ArrowDown:5}:{ArrowLeft:-5,ArrowRight:5};if(e.key==='Home'||e.key==='End'||Object.hasOwn(delta,e.key)){e.preventDefault();setRatio(e.key==='Home'?25:e.key==='End'?75:splitRatio+delta[e.key])}});
const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n};
const button=(text,fn,cls='')=>{const n=el('button',text,cls);n.type='button';n.onclick=fn;return n};
function status(message=''){$('workspaceStatus').hidden=!message;$('workspaceStatus').textContent=message}
function syncTheme(){try{const theme=localStorage.getItem('libra-reader-theme');if(['white','light','dark','black'].includes(theme))document.documentElement.dataset.theme=theme}catch{}}
syncTheme();window.addEventListener('storage',syncTheme);
function readerURL(path,initial=false){
 const u=new URL(/\.(epub|fb2|fb2\.zip)$/i.test(path)?'/ebook':'/reader',location.origin);u.searchParams.set('path',path);u.searchParams.set('workspace','1');
 if(initial){for(const key of ['at','offset','annotation'])if(initialURL.searchParams.has(key))u.searchParams.set(key,initialURL.searchParams.get(key));const find=new URLSearchParams(initialURL.hash.slice(1)).get('find');if(find&&find.length<=300)u.hash=new URLSearchParams({find}).toString()}
 return u.pathname+u.search+u.hash
}
function updateBar(){
 $('workspaceBar').hidden=opened.size>0&&!menuOpen;if(!menuOpen)closeOverflow();
}
function syncMenu(){
 if(syncingMenu)return;syncingMenu=true;
 try{
  updateBar();
  for(const record of opened.values()){
   if(!visible(record.path))continue;
   try{record.frame.contentWindow.libraReaderSetMenu?.(menuOpen)}catch{}
  }
 }finally{syncingMenu=false}
}
function updateAddress(){
 if(!active)return;
 const record=opened.get(active);if(!record)return;
 document.title=record.title+' · Либра.';
 // Keep deep-link parameters for the original tab; switching does not navigate.
 const u=new URL(record.url,location.origin);u.searchParams.delete('workspace');
 if(location.pathname!==u.pathname||location.search!==u.search||location.hash)history.replaceState(null,'',u.pathname+u.search)
}
function visible(path){return path===primary||path===secondary}
function notify(record){
 record.frame.hidden=!visible(record.path);
 record.frame.style.order=record.path===secondary?'3':'1';
 try{record.frame.contentWindow.dispatchEvent(new Event('libra-workspace-visibility'))}catch{}
}
function draw(){
 const restoreTabFocus=tabs.contains(document.activeElement);
 tabs.replaceChildren();
 for(const record of opened.values()){
  const tab=el('div','','workspace-tab'),select=button(record.title,()=>selectTab(record.path),'workspace-tab-title');
  tab.setAttribute('role','presentation');select.setAttribute('role','tab');select.setAttribute('aria-selected',String(active===record.path));select.setAttribute('aria-controls',record.frame.id);select.setAttribute('aria-keyshortcuts','Delete');select.tabIndex=active===record.path?0:-1;select.title=record.title;
  const close=button('×',()=>closeTab(record.path),'workspace-tab-close');close.setAttribute('aria-label','Закрыть '+record.title);close.tabIndex=-1;
  select.disabled=close.disabled=busy;tab.append(select,close);tabs.append(tab);notify(record)
 }
 panes.classList.toggle('is-split',!!secondary);syncDivider();
 $('workspaceSplit').setAttribute('aria-pressed',String(!!secondary));$('workspaceSplit').setAttribute('aria-label',secondary?'Одна книга':'Две книги');$('workspaceSplit').title=secondary?'Вернуться к одной книге':'Открыть две книги рядом';
 $('workspaceSplit').disabled=busy||!primary;$('workspaceAdd').disabled=busy;$('workspaceLibrary').disabled=busy;syncMenu();refreshTools();updateAddress();saveSession();if(restoreTabFocus&&!busy)tabs.querySelector('[aria-selected=true]')?.focus({preventScroll:true})
}
function selectTab(path){
 if(busy||!opened.has(path))return;
 if(!visible(path)){if(active===secondary&&secondary)secondary=path;else primary=path}
 active=path;draw()
}
function open(path,mode='open'){
 if(busy||planDialog.open||!books.has(path)){status('Книга отсутствует в каталоге.');return false}
 if(mode==='split'&&path===primary){status('Выбери другую книгу для второй панели.');return false}
 if(!opened.has(path)){
  if(opened.size>=maxTabs){status('Открыто 4 книги. Закрой одну из вкладок или выбери уже открытую.');if(picker.open)$('workspacePickerFeedback').textContent='Открыто 4 книги. Закрой окно выбора, затем закрой одну из вкладок.';return false}
  const book=books.get(path),frame=el('iframe'),url=readerURL(path,initialPending&&path===initialURL.searchParams.get('path'));initialPending=false;frame.id='workspace-book-'+(++nextTabId);frame.title=book.title;frame.src=url;frame.allowFullscreen=true;
  const record={path,title:book.title,frame,url};opened.set(path,record);
  frame.addEventListener('load',()=>{if(opened.get(path)===record){notify(record);syncMenu();refreshTools()}});panes.append(frame)
 }
 if(mode==='split'){secondary=path;active=path}
 else if(!primary){primary=active=path}
 else selectTab(path);
 status();draw();return true
}
function sourceRecord(source){return [...opened.values()].find(record=>record.frame.contentWindow===source)}
window.libraWorkspaceVisible=source=>{const r=sourceRecord(source);return !!r&&visible(r.path)&&!busy};
window.libraWorkspaceMenu=(source,value)=>{const r=sourceRecord(source);if(syncingMenu||!r||!visible(r.path)||typeof value!=='boolean')return;menuOpen=value;syncMenu();refreshTools()};
window.libraWorkspaceTheme=source=>{if(sourceRecord(source))syncTheme()};
window.libraWorkspaceFocus=source=>{const r=sourceRecord(source);if(r&&visible(r.path)&&active!==r.path){active=r.path;draw()}};
window.libraWorkspaceNavigate=(source,path)=>{
 const r=sourceRecord(source);if(!r||!visible(r.path)||busy)return false;
 if(path===null){leave();return true}
 return typeof path==='string'&&open(path)
};
const planDialog=$('workspacePlan'),planForm=$('workspacePlanForm'),planSelect=$('workspacePlanSelect'),planName=$('workspaceNewPlan'),planFeedback=$('workspacePlanFeedback'),planSubmit=$('workspacePlanSubmit');
let planContext=null,planBusy=false,planRequest=null;
window.addEventListener('beforeunload',event=>{if(planBusy||planRequest||replacementBusy){event.preventDefault();event.returnValue=''}});
function localDay(){const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')}
function planControls(){
 const locked=planBusy||!!planRequest;
 for(const node of planForm.querySelectorAll('input,select'))node.disabled=locked;
 const newPlan=planSelect.value==='new';$('workspaceNewPlanLabel').hidden=!newPlan;planName.required=newPlan;
 $('workspacePlanClose').disabled=planBusy;$('workspacePlanFull').disabled=planBusy||!!planRequest;
 planSubmit.disabled=planBusy||!planContext?.loaded||(!planRequest&&(!planContext.canAdd||planSelect.selectedOptions[0]?.disabled||!planSelect.value));
 planSubmit.textContent=planBusy?'Сохранение…':planRequest?'Повторить запрос':'Добавить занятие';
}
async function planApi(context,body){
 const response=await fetch('/api/reader-plan',{method:'POST',headers:{'Content-Type':'application/json','X-Library-Token':context.token},body:JSON.stringify({path:context.record.path,signature:context.signature,...body})});
 const data=await response.json();if(!response.ok){const e=Error(data.error||'Ошибка сервера');e.definitive=response.status>=400&&response.status<500;throw e}return data
}
async function loadPlans(context){
 planBusy=true;planControls();planFeedback.textContent='Загрузка планов…';
 try{
  const result=await planApi(context,{action:'list'});if(planContext!==context)return;
  planSelect.replaceChildren();
  const add=el('option','Создать новый план');add.value='new';add.disabled=!result.canCreate||!result.canAdd;planSelect.append(add);
  for(const p of result.plans){const option=el('option',p.title+(p.tasks>=300?' (лимит этапов)':''));option.value='id:'+p.id;option.disabled=p.tasks>=300||!result.canAdd;planSelect.append(option)}
  context.loaded=true;context.canAdd=result.canAdd;const available=[...planSelect.options].find(o=>!o.disabled);planSelect.value=available?.value||'';planFeedback.textContent=available?'':'Достигнут лимит планов или занятий. Освободи место в полном планировщике.';
 }catch(e){if(planContext===context)planFeedback.textContent='Не удалось загрузить планы: '+e.message+' — можно открыть полное автопланирование.'}
 finally{planBusy=false;planControls();if(planContext===context)planSelect.focus()}
}
window.libraWorkspacePlan=(source,context)=>{
 const record=sourceRecord(source);
 if(!record||!visible(record.path)||busy||planDialog.open||picker.open||!context||typeof context.token!=='string'||typeof context.signature!=='string'||!Number.isInteger(context.unit)||typeof context.label!=='string')return false;
 planContext={record,token:context.token,signature:context.signature,unit:context.unit,loaded:false,focus:record.frame.contentDocument.activeElement};planRequest=null;
 planSelect.replaceChildren();planName.value=('Чтение: '+record.title).slice(0,200);$('workspacePlanBook').textContent=record.title+' · '+context.label;
 $('workspacePlanTask').value=('Читать: '+record.title+' · '+context.label).slice(0,300);$('workspacePlanDate').value=localDay();$('workspacePlanMinutes').value='30';
 planDialog.showModal();loadPlans(planContext);return true
};
planSelect.onchange=planControls;
planForm.addEventListener('input',()=>{if(!planBusy&&!planRequest&&planContext?.loaded&&planContext.canAdd&&planSelect.value)planFeedback.textContent=''})
$('workspacePlanClose').onclick=()=>{if(!planBusy&&(!planRequest||confirm('Ответ сервера не получен. Занятие могло сохраниться. Закрыть форму?')))planDialog.close()};
planDialog.addEventListener('cancel',e=>{if(planBusy||planRequest)e.preventDefault()});
planDialog.addEventListener('close',()=>{if(planDialog.open)return;const context=planContext;planContext=null;planRequest=null;planBusy=false;if(context&&visible(context.record.path))context.record.frame.contentDocument?.getElementById('stage')?.focus({preventScroll:true})});
$('workspacePlanFull').onclick=()=>{if(planBusy||!planContext||planRequest)return;const path=planContext.record.path;planDialog.close();leave('/?planReading='+encodeURIComponent(path))};
planForm.onsubmit=async e=>{
 e.preventDefault();const context=planContext;if(!context?.loaded||planBusy||(!planRequest&&planSubmit.disabled))return;
 if(!planRequest)planRequest={action:'add',requestId:crypto.randomUUID().replaceAll('-',''),planId:planSelect.value==='new'?'':planSelect.value.slice(3),planTitle:planSelect.value==='new'?planName.value.trim():'',title:$('workspacePlanTask').value.trim(),due:$('workspacePlanDate').value,minutes:Number($('workspacePlanMinutes').value),unit:context.unit};
 planBusy=true;planControls();planFeedback.textContent='Сохраняем занятие…';
 try{const result=await planApi(context,planRequest);planRequest=null;planDialog.close();status(result.replayed?'Запрос уже обработан. План не изменён.':'Занятие добавлено в план «'+result.plan+'».')}
 catch(e){if(e.definitive)planRequest=null;planFeedback.textContent=e.message+(planRequest?' — повтори тот же запрос, чтобы избежать дублей.':'')}
 finally{planBusy=false;planControls()}
};
async function prepare(record){
 try{
  const w=record.frame.contentWindow;
  if(typeof w.libraReaderPrepareExit==='function')return await w.libraReaderPrepareExit();
  // Loading readers have not yet accepted user actions. Failed or missing documents do not block closing.
  return true
 }catch(e){status('Не удалось сохранить '+record.title+': '+e.message);return false}
}
async function closeTab(path){
 if(busy||planDialog.open)return;const record=opened.get(path);if(!record)return;const restoreFocus=tabs.contains(document.activeElement);busy=true;draw();
 try{
  if(!await prepare(record)){status('Сначала сохрани изменения в книге: '+record.title);return}
  record.frame.remove();opened.delete(path);
  if(secondary===path)secondary=null;
  if(primary===path){primary=secondary||opened.keys().next().value||null;secondary=null}
  if(!visible(active))active=primary;
  status()
 }finally{busy=false;draw();if(restoreFocus&&(document.activeElement===document.body||tabs.contains(document.activeElement)))(tabs.querySelector('[aria-selected=true]')||$('workspaceAdd')).focus({preventScroll:true})}
}
async function leave(destination='/'){
 if(busy||planDialog.open)return;busy=true;draw();
 try{
  for(const record of opened.values())if(!await prepare(record)){status('Сначала сохрани изменения в книге: '+record.title);return}
  location.href=destination
 }finally{busy=false;draw()}
}
let replacementBusy=false;
function lockPicker(value){
 replacementBusy=value;picker.setAttribute('aria-busy',String(value));
 for(const node of picker.querySelectorAll('button,input,select'))node.disabled=value;
 if(value){$('workspacePickerFeedback').textContent='Сохраняем закрываемую книгу…';$('workspacePickerFeedback').tabIndex=-1;$('workspacePickerFeedback').focus({preventScroll:true})}
}
picker.addEventListener('cancel',e=>{if(replacementBusy)e.preventDefault()});
function offerReplacement(path){
 if(replacementBusy||busy||!picker.open)return;
 const host=$('workspaceReplace');host.replaceChildren();host.hidden=false;host.append(el('p','Чтобы открыть новую книгу, выбери вкладку для замены. Позиция чтения будет сохранена.','meta'));
 for(const record of opened.values()){if(pickMode==='split'&&record.path===primary)continue;const b=button('Заменить: '+record.title,async()=>{if(busy||replacementBusy||!picker.open)return;const mode=pickMode;lockPicker(true);try{await closeTab(record.path);if(opened.has(record.path)){$('workspacePickerFeedback').textContent='Не удалось закрыть книгу. Заверши сохранение и повтори.';return}if(open(path,mode)){host.hidden=true;picker.close()}}finally{lockPicker(false);if(picker.open)host.querySelector('button')?.focus({preventScroll:true})}},'workspace-book');host.append(b)}
 host.append(button('Отмена',()=>{if(replacementBusy)return;host.hidden=true;host.replaceChildren();$('workspacePickerFeedback').textContent='';query.focus()},'workspace-book'));host.querySelector('button')?.focus({preventScroll:true});
}
function drawPicker(){
 if(replacementBusy)return;
 results.replaceChildren();const words=query.value.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
 const matches=[...books.values()].filter(b=>pickMode!=='split'||b.path!==primary).filter(b=>{const haystack=(b.title+' '+b.author+' '+b.path).toLocaleLowerCase();return words.every(w=>haystack.includes(w))}),found=matches.slice(0,pickerLimit);
 for(const b of found){const n=button('',()=>{if(replacementBusy||busy||!picker.open)return;if(!opened.has(b.path)&&opened.size>=maxTabs){offerReplacement(b.path);return}if(open(b.path,pickMode))picker.close()},'workspace-book');n.dataset.path=b.path;n.append(el('strong',b.title),el('small',b.author||b.path));results.append(n)}
 if(!found.length)results.append(el('p','Ничего не найдено.','empty'));else if(matches.length>found.length){results.append(el('p','Показано '+found.length+' из '+matches.length+' книг.','meta'),button('Показать ещё',()=>{if(replacementBusy||busy)return;const first=pickerLimit;pickerLimit+=80;drawPicker();results.querySelectorAll('.workspace-book')[first]?.focus({preventScroll:true})},'workspace-book'))}
}
function choose(mode){if(busy||replacementBusy||planDialog.open)return;menuOpen=true;syncMenu();pickMode=mode;pickerLimit=80;$('workspacePickerFeedback').textContent='';$('workspaceReplace').hidden=true;$('workspaceReplace').replaceChildren();$('workspacePickerTitle').textContent=mode==='split'?'Вторая книга':'Открыть книгу';query.value='';drawPicker();picker.showModal();query.focus()}
$('workspaceAdd').onclick=()=>choose('open');$('workspaceSplit').onclick=()=>{if(secondary){secondary=null;active=primary;draw()}else choose('split')};
$('workspaceLibrary').onclick=()=>leave();$('workspacePickerClose').onclick=()=>{if(!replacementBusy)picker.close()};query.oninput=()=>{if(replacementBusy)return;pickerLimit=80;$('workspaceReplace').hidden=true;$('workspaceReplace').replaceChildren();drawPicker()};
tabs.addEventListener('keydown',event=>{const tab=event.target.closest('[role=tab]');if(!tab||busy||event.ctrlKey||event.metaKey||event.altKey||event.shiftKey)return;const paths=[...opened.keys()],i=[...tabs.querySelectorAll('[role=tab]')].indexOf(tab);if(i<0)return;let next;if(event.key==='ArrowRight')next=(i+1)%paths.length;else if(event.key==='ArrowLeft')next=(i+paths.length-1)%paths.length;else if(event.key==='Home')next=0;else if(event.key==='End')next=paths.length-1;else if(event.key==='Delete'){event.preventDefault();closeTab(paths[i]);return}else return;event.preventDefault();selectTab(paths[next]);tabs.querySelector('[aria-selected=true]')?.focus({preventScroll:true})});
document.addEventListener('keydown',event=>{if(event.defaultPrevented)return;if(event.key==='Escape'&&menuOpen&&!picker.open&&!busy){event.preventDefault();menuOpen=false;syncMenu();activeRecord()?.frame.contentDocument?.getElementById('stage')?.focus({preventScroll:true})}});
async function ensureBook(path){
 if(books.has(path))return true;
 if(typeof path!=='string'||path.length>4096||!(/\.(pdf|epub|fb2|fb2\.zip)$/i.test(path)))return false;
 try{
  const route=/\.(epub|fb2|fb2\.zip)$/i.test(path)?'/ebook/state':'/reader/state',state=await fetch(route+'?path='+encodeURIComponent(path));
  if(!state.ok)return false;const data=await state.json();if(data.path!==path)return false;
  books.set(path,{path,title:data.title,author:data.author||''});return true
 }catch{return false}
}
async function init(){
 try{
  const r=await fetch('/reader/catalog');if(!r.ok)throw Error('Каталог недоступен');
  for(const b of await r.json())books.set(b.path,b);
  const initial=new URL(location.href).searchParams.get('path');if(initial)await ensureBook(initial);
  const resume=initialURL.pathname==='/workspace'&&initialURL.searchParams.get('resume')==='1';
  const saved=readSession(resume),reload=performance.getEntriesByType('navigation')[0]?.type==='reload';
  if(resume){
   initialPending=false;
   for(const p of saved?.paths||[])if(await ensureBook(p))open(p);
   if(opened.size){
    primary=opened.has(saved.primary)?saved.primary:opened.keys().next().value;
    secondary=opened.has(saved.secondary)&&saved.secondary!==primary?saved.secondary:null;
    active=opened.has(saved.active)&&visible(saved.active)?saved.active:primary;
    setRatio(saved.ratio);sessionReady=true;draw();
    if(opened.size!==saved.paths.length)status('Некоторые книги отсутствуют в каталоге и не восстановлены.');
    return
   }
   sessionReady=true;draw();choose('open');status('Нет доступных книг для восстановления.');return
  }
  if(reload&&initial&&saved&&saved.active===initial&&saved.paths.includes(initial)&&books.has(initial)){
   initialPending=false;for(const p of saved.paths)if(await ensureBook(p))open(p);
   primary=opened.has(saved.primary)?saved.primary:initial;secondary=opened.has(saved.secondary)&&saved.secondary!==primary?saved.secondary:null;active=visible(initial)?initial:primary;setRatio(saved.ratio);sessionReady=true;draw();return
  }
  sessionReady=true;if(initial&&open(initial))return;draw();choose('open')
 }catch(e){menuOpen=true;updateBar();status(e.message)}
}
draw();init();
