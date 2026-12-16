// Shared annotation UI. CSS Custom Highlights leave the selectable text DOM intact.
import {studyTools} from '/study-tools.mjs';
const COLORS={yellow:'#FFD675',coral:'#FF8676',blue:'#86E1FF',mint:'#75F1DA',gray:'#D3D3D3'};
const LABELS={yellow:'Жёлтый',coral:'Коралловый',blue:'Голубой',mint:'Мятный',gray:'Серый'};
const $=id=>document.getElementById(id);
function el(tag,text='',cls=''){const e=document.createElement(tag);e.className=cls;e.textContent=text;return e}
function btn(text,fn,cls=''){const b=el('button',text,cls);b.type='button';b.onclick=fn;return b}
function rangeAt(root,start,end){
 const w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);let n,offset=0,a=null,b=null;
 while(n=w.nextNode()){
   const next=offset+n.length;
   if(!a&&start<next)a=[n,start-offset];
   if(end<=next&&a){b=[n,end-offset];break}
   offset=next;
 }
 if(!a||!b)return null;const r=new Range();r.setStart(...a);r.setEnd(...b);return r;
}
function locate(root,a){
 const text=root.textContent;
 if(text.slice(a.start,a.end)===a.quote)return rangeAt(root,a.start,a.end);
 const i=text.indexOf(a.quote);if(i<0||text.indexOf(a.quote,i+1)>=0)return null;
 return rangeAt(root,i,i+a.quote.length);
}
function dateTime(v){return v?new Date(v).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'}):''}
function palette(selected,change){
 const p=el('div','','annotation-colors');
 for(const [key,color] of Object.entries(COLORS)){
   const b=btn('',()=>change(key),'annotation-color');b.style.background=color;b.title=LABELS[key];b.setAttribute('aria-label',LABELS[key]);b.setAttribute('aria-pressed',String(key===selected));b.dataset.color=key;p.append(b);
 }
 return p;
}
export function annotations(api){
 const menu=el('div','','annotation-menu');menu.hidden=true;menu.setAttribute('role','group');menu.setAttribute('aria-label','Выделенный текст');document.body.append(menu);
 let items=[],markNotes=[],loaded=false,busy=false,active=null,lastColor='yellow',drawPanel=null,frame=0,painted=[],editor=null;
 let pendingDelete=null;
 const deleteNotice=el('div','','annotation-delete-notice');deleteNotice.hidden=true;deleteNotice.setAttribute('role','group');deleteNotice.setAttribute('aria-label','Отмена удаления записи');
 const deleteMessage=el('span');deleteMessage.setAttribute('role','status');
 const undoDelete=btn('Отменить',()=>cancelDelete()),commitDelete=btn('Удалить сейчас',()=>finishDelete());
 deleteNotice.append(deleteMessage,undoDelete,commitDelete);document.body.append(deleteNotice);
 function clearDelete(){
  const pending=pendingDelete;if(!pending)return null;
  clearTimeout(pending.timer);pendingDelete=null;deleteNotice.hidden=true;return pending
 }
 function cancelDelete(){
  const pending=clearDelete();if(!pending)return;
  drawPanel?.();const target=[...document.querySelectorAll('.notebook-card')].find(card=>pending.mark?card.dataset.markKey===pending.key:card.dataset.annotationId===pending.a.id);
  (target?.querySelector('.notebook-open')||api.stage).focus({preventScroll:true})
 }
 async function finishDelete(){
  const pending=clearDelete();if(!pending)return;
  try{if(pending.mark){busy=true;try{await api.removeMark(pending.mark,pending.expected);markNotes=markNotes.filter(n=>n.unit!==(pending.mark.page??pending.mark.chapter)||(pending.mark.chapter!==undefined&&n.offset!==pending.mark.offset))}finally{busy=false;drawPanel?.()}}else await save(pending.a,'remove',pending.expected)}
  catch(e){error(e);await load();drawPanel?.()}
  if(document.activeElement===document.body||deleteNotice.contains(document.activeElement))api.stage.focus({preventScroll:true})
 }
 function scheduleDelete(a){
  if(busy||editor||pendingDelete){error('Сначала завершите текущее действие.');return}
  pendingDelete={a,expected:{kind:a.kind,color:a.color,note:a.note,updated:a.updated},timer:0};
  deleteMessage.textContent='Аннотация и её связи будут удалены через 12 секунд.';
  deleteNotice.hidden=false;drawPanel?.();undoDelete.focus({preventScroll:true});
  pendingDelete.timer=setTimeout(finishDelete,12000)
 }
 function markKey(mark){return JSON.stringify([mark.page??mark.chapter,mark.offset??null])}
 function scheduleMarkDelete(mark){
  if(busy||editor||pendingDelete||document.querySelector('.bookmark-note-form')){error('Сначала завершите текущее действие.');return}
  const unit=mark.page??mark.chapter,n=markNotes.find(x=>x.unit===unit&&(mark.chapter===undefined||x.offset===mark.offset));
  pendingDelete={mark:{...mark},key:markKey(mark),expected:{created:mark.created,...(mark.page===undefined?{}:{label:mark.label}),note:n?{note:n.note,updated:n.updated}:null},timer:0};
  deleteMessage.textContent='Закладка и запись к ней будут удалены через 12 секунд.';deleteNotice.hidden=false;drawPanel?.();undoDelete.focus({preventScroll:true});pendingDelete.timer=setTimeout(finishDelete,12000)
 }
 let enabled=!!(globalThis.CSS?.highlights&&globalThis.Highlight);
 const study=studyTools(api);
 let mask=null;
 const reveal=btn('Показать скрытый текст',()=>clearMask(),'study-mask-reveal');reveal.hidden=true;document.body.append(reveal);
 function clearMask(){mask=null;CSS.highlights?.delete('libra-study-mask');reveal.hidden=true}
 function conceal(a){
  clearMask();const range=a.range.cloneRange(),root=api.roots().find(r=>r.contains(range.startContainer));
  if(!root||!range.toString())return;
  mask={range,root,text:range.toString()};const highlight=new Highlight(range);highlight.priority=10;CSS.highlights.set('libra-study-mask',highlight);reveal.hidden=false
 }
 function error(e){api.message(e instanceof Error?e.message:String(e))}
 async function load(){
   try{const r=await fetch('/annotations/state?path='+encodeURIComponent(api.path));const data=await r.json();if(!r.ok)throw Error(data.error||'Блокнот недоступен');items=data.annotations;markNotes=data.bookmarkNotes||[];loaded=true;document.body.dataset.annotationsReady='true';refresh();return true}
   catch(e){error(e);return false}
 }
 function refresh(){
   if(frame)return;frame=requestAnimationFrame(()=>{frame=0;paint()});
 }
 function paint(){
   if(!enabled)return;
   if(mask&&(!mask.root.isConnected||mask.range.toString()!==mask.text))clearMask();
   const groups=new Map();painted=[];
   for(const kind of ['quote','note'])for(const color of Object.keys(COLORS))groups.set(kind+'-'+color,[]);
   for(const root of api.roots()){
     const unit=Number(root.dataset.annotationUnit);
     if(!Number.isInteger(unit))continue;
     for(const a of items){
       const anchor=a.segments?a.segments.find(x=>x.unit===unit):a.unit===unit?a:null;if(!anchor)continue;
       const range=locate(root,anchor);if(!range)continue;
       groups.get(a.kind+'-'+a.color).push(range);painted.push({a,range});
     }
   }
   for(const [key,ranges] of groups){const h=new Highlight(...ranges);h.priority=key.startsWith('note')?2:1;CSS.highlights.set('libra-'+key,h)}
 }
 function hide(restore=false){const focused=menu.contains(document.activeElement);menu.hidden=true;active=null;if(restore===true&&focused)api.stage.focus({preventScroll:true})}
 function selection(){
   const s=getSelection();if(!s||s.rangeCount!==1||s.isCollapsed)return null;
   const r=s.getRangeAt(0),roots=api.roots();
   const first=roots.findIndex(x=>x.contains(r.startContainer)),last=roots.findIndex(x=>x.contains(r.endContainer));
   if(first<0||last<first||last-first>=12)return null;
   const segments=[];
   for(let i=first;i<=last;i++){
     const root=roots[i],unit=Number(root.dataset.annotationUnit),part=new Range();part.selectNodeContents(root);
     if(i===first)part.setStart(r.startContainer,r.startOffset);if(i===last)part.setEnd(r.endContainer,r.endOffset);
     const prefix=new Range();prefix.selectNodeContents(root);prefix.setEnd(part.startContainer,part.startOffset);
     const start=prefix.toString().length,quote=part.toString(),end=start+quote.length;
     if(!quote.length||root.textContent.slice(start,end)!==quote||i>first&&unit!==segments.at(-1).unit+1){error('Выделение должно проходить по соседним загруженным страницам');return null}
     segments.push({unit,start,end,quote});
   }
   const quote=segments.map(x=>x.quote).join('\n');if(!quote.trim()||quote.length>4000){error('Максимум 4000 символов в цитате');return null}
   return {id:crypto.randomUUID(),...segments[0],quote,...(segments.length>1?{segments}:{}),kind:'quote',color:lastColor,note:'',range:r.cloneRange()};
 }
 function positionMenu(range){
   const b=range.getBoundingClientRect();menu.hidden=false;
   const width=menu.offsetWidth,height=menu.offsetHeight;
   const left=document.documentElement.dataset.panelSide==='left';
   const preferred=left?b.left:b.right-width;
   menu.style.left=Math.max(8,Math.min(innerWidth-width-8,preferred))+'px';
   menu.style.top=Math.max(8,Math.min(innerHeight-height-8,b.bottom+8+height<=innerHeight?b.bottom+8:b.top-height-8))+'px';
 }
 function showSelection(){
   if(!loaded||busy||editor||pendingDelete||document.body.classList.contains('ink-mode'))return false;
   // A delayed selection callback must not replace the keyboard-focused actions.
   if(!menu.hidden&&active&&menu.contains(document.activeElement))return true;
   const a=selection();if(!a){hide();return false}
   if(!enabled){error('Для разметки нужен браузер с CSS Custom Highlights');return false}active=a;menu.replaceChildren();
   const first=el('div','','annotation-menu-row');
   first.append(btn('Цитата',()=>commitSelection('quote'),'annotation-action'),palette(a.color,c=>{lastColor=c;commitSelection('quote',c)}),el('kbd','Q'));
   menu.append(first,action('Заметка','N',()=>commitSelection('note')),action('Копировать','C',async()=>{try{await navigator.clipboard.writeText(a.quote);hide(true)}catch(e){error(e)}}));
   if(api.signature){const use=fn=>{hide(true);getSelection()?.removeAllRanges();fn()};menu.append(action('Формула → LaTeX','',()=>use(()=>study.formula(a.quote))),action('В словарь','',()=>use(()=>study.edit('term',a))),action('Карточка Anki / самопроверка','',()=>use(()=>study.edit('card',a))),action('Скрыть ответ','',()=>use(()=>conceal(a))))}
   positionMenu(a.range);return true;
 }
 function action(label,key,fn){const b=btn('',fn,'annotation-menu-row annotation-action');b.append(el('span',label),el('kbd',key));return b}
 // Preserve the text selection when a mouse clicks a palette or a menu action.
 menu.addEventListener('pointerdown',e=>e.preventDefault());
 async function save(a,operation='put',expected=null){
   if(busy)throw Error('Предыдущая запись ещё сохраняется');
   busy=true;
   try{
     const payload={path:api.path,action:operation,id:a.id};
     if(operation==='put')for(const k of ['unit','start','end','quote','kind','color','note'])payload[k]=a[k];
     if(operation==='put'&&a.segments)payload.segments=a.segments;
     if(expected){payload.action=operation==='remove'?'remove':'edit';payload.expected=expected;for(const k of ['unit','start','end','quote','segments'])delete payload[k]}
     const result=await api.post('/api/annotation',payload);items=result.annotations;refresh();drawPanel?.();
   }finally{busy=false}
 }
 function commitSelection(kind,color){
   const a=active;if(!a||busy||pendingDelete)return;
   a.kind=kind;a.color=color||a.color;hide(true);getSelection()?.removeAllRanges();
   if(kind==='note')edit(a);else save(a).catch(error);
 }
 function edit(a){
   if(editor||busy||pendingDelete)return;hide();const draft={...a},expected=items.some(x=>x.id===a.id)?{kind:a.kind,color:a.color,note:a.note,updated:a.updated}:null;
   const dialog=el('dialog','','annotation-editor');dialog.setAttribute('aria-label',a.kind==='quote'?'Редактировать цитату':'Редактировать заметку');editor=dialog;
   const head=el('div','','annotation-editor-head');
   const close=btn('×',()=>finish(),'annotation-close');close.setAttribute('aria-label','Закрыть и сохранить');
   head.append(el('h2',a.kind==='quote'?'Цитата':'Заметка'),close);dialog.append(head);
   const quote=el('blockquote',a.quote,'annotation-quote');quote.style.borderLeftColor=COLORS[draft.color];dialog.append(quote);
   const input=el('textarea');input.placeholder='Ваш комментарий…';input.setAttribute('aria-label','Комментарий к цитате');input.maxLength=10000;input.value=a.note||'';dialog.append(input);
   const p=palette(draft.color,c=>{draft.color=c;quote.style.borderLeftColor=COLORS[c];p.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.color===c)))});
   const foot=el('div','','annotation-editor-foot');const meta=el('span',api.label(a.unit));foot.append(meta,p);dialog.append(foot);
   const feedback=el('p','','annotation-feedback');feedback.setAttribute('role','status');dialog.append(feedback);
   const cancel=btn('Отменить изменения',()=>dismiss(),'annotation-cancel');dialog.append(cancel);
   let finishing=false;
   function dismiss(){dialog.close();dialog.remove();editor=null}
   async function finish(){
     if(finishing)return;finishing=true;close.disabled=cancel.disabled=true;input.disabled=true;p.querySelectorAll('button').forEach(b=>b.disabled=true);
     draft.kind=a.kind==='quote'&&!input.value.trim()?'quote':'note';draft.note=draft.kind==='quote'?'':input.value;
     try{await save(draft,'put',expected);lastColor=draft.color;dismiss()}
     catch(e){feedback.textContent=e.message;finishing=false;close.disabled=cancel.disabled=input.disabled=false;p.querySelectorAll('button').forEach(b=>b.disabled=false)}
   }
   dialog.addEventListener('cancel',e=>{e.preventDefault();finish()});
   document.body.append(dialog);dialog.showModal();input.focus();
 }
 async function jump(a){
   const travel=api.travel||((fn)=>fn());
   return travel(async()=>{api.closePanel();hide();await api.go(a.unit);
   const end=Date.now()+7000;
   while(Date.now()<end){
     const root=api.roots().find(r=>Number(r.dataset.annotationUnit)===a.unit);
     if(root){const r=locate(root,a.segments?.[0]||a);if(r){const box=r.getBoundingClientRect(),stage=api.stage.getBoundingClientRect();api.stage.scrollTop+=box.top-stage.top-stage.height*.35;api.stage.scrollLeft+=Math.min(0,box.left-stage.left);refresh();return true}}
     await new Promise(resolve=>setTimeout(resolve,80));
   }
   error('Фрагмент не найден в текущей версии книги');return false});
 }
 async function notebook(){
   const p=api.openPanel();if(!p)return;
   const loading=el('p','Блокнот загружается…');p.append(loading);const ok=await load();if(!loading.isConnected||p.closest('[hidden]'))return;loading.remove();if(!ok){p.append(el('p','Не удалось загрузить блокнот.'));return}
   const head=el('div','','notebook-head');const q=el('input','','searchbox');q.type='search';q.placeholder='Поиск по блокноту';q.setAttribute('aria-label','Поиск по блокноту');
   let selectedColor='';
   const colors=el('div','','notebook-color-filter');colors.setAttribute('aria-label','Фильтр по цвету');
   const all=btn('Все',()=>{selectedColor='';draw()},'notebook-all-colors');all.title='Все цвета';all.dataset.color='';
   colors.append(all,palette('',c=>{selectedColor=c;draw()}));
   const tabs=el('div','','notebook-tabs'),list=el('div','','notebook-list');head.append(q,colors,tabs);p.append(head,list);
   if(api.signature)head.append(btn('Учёба',()=>{api.closePanel();const target=api.openStudy();if(target)study.panel(target)},'study-tool-button'));
   let tab='quote';if(!items.some(x=>x.kind==='quote'))tab=items.some(x=>x.kind==='note')?'note':api.marks().length?'marks':'quote';
   function draw(){
     if(!list.isConnected){drawPanel=null;return}
     tabs.replaceChildren();list.replaceChildren();
     for(const [k,t,count] of [['quote','Цитаты',items.filter(a=>a.kind==='quote').length],['note','Заметки',items.filter(a=>a.kind==='note').length],['marks','Закладки',api.marks().length]]){
       const b=btn(t+' '+count,()=>{tab=k;if(k==='marks')selectedColor='';draw()});b.setAttribute('aria-pressed',String(tab===k));tabs.append(b);
     }
     colors.querySelectorAll('button').forEach(b=>{b.disabled=tab==='marks';b.setAttribute('aria-pressed',String(b.dataset.color===selectedColor))});const query=q.value.trim().toLocaleLowerCase();
     if(tab==='marks'){
       for(const mark of api.marks()){
         const label=api.markLabel(mark),unit=mark.page??mark.chapter,note=markNotes.find(n=>n.unit===unit&&(mark.chapter===undefined||n.offset===mark.offset))?.note||'';if(!(label+' '+note).toLocaleLowerCase().includes(query))continue;
         const card=el('div','','notebook-card');card.dataset.markKey=markKey(mark);card.append(btn(label,()=>{api.closePanel();api.goMark(mark)},'notebook-open'));if(note)card.append(el('p',note,'notebook-note'));
         const footer=el('div','','notebook-footer');footer.append(el('span',dateTime(mark.created)));
         footer.append(btn(note?'Изменить запись':'Добавить запись',()=>{if(busy||pendingDelete||list.querySelector('.bookmark-note-form'))return;const form=el('div','','bookmark-note-form'),input=el('textarea');input.value=note;input.maxLength=10000;input.setAttribute('aria-label','Запись к закладке');const save=btn('Сохранить',async()=>{save.disabled=cancel.disabled=true;busy=true;try{const result=await api.post('/api/bookmark-note',{path:api.path,unit,offset:mark.offset,note:input.value});markNotes=result.bookmarkNotes;draw()}catch(e){error(e);save.disabled=cancel.disabled=false}finally{busy=false}},'notebook-action'),cancel=btn('Отмена',()=>form.remove(),'notebook-action');form.append(input,save,cancel);card.append(form);input.focus()},'notebook-action'),btn(pendingDelete?.key===markKey(mark)?'Ожидает удаления':'Удалить',()=>scheduleMarkDelete(mark),'notebook-action'));if(pendingDelete)footer.querySelectorAll('button').forEach(b=>b.disabled=true);card.append(footer);list.append(card);
       }
     }else for(const a of items){
       if(a.kind!==tab||selectedColor&&selectedColor!==a.color||!(a.quote+' '+a.note+' '+api.label(a.unit)).toLocaleLowerCase().includes(query))continue;
       const card=el('div','','notebook-card');card.dataset.annotationId=a.id;const text=btn(a.quote,()=>jump(a),'notebook-open annotation-quote');text.style.borderLeftColor=COLORS[a.color];card.append(text);
       if(a.note)card.append(el('p',a.note,'notebook-note'));
       const footer=el('div','','notebook-footer');footer.append(el('span',api.label(a.unit)+' · '+dateTime(a.updated)));
       const editButton=btn('Изменить',()=>edit(a),'notebook-action'),deleteButton=btn(pendingDelete?.a?.id===a.id?'Ожидает удаления':'Удалить',()=>scheduleDelete(a),'notebook-action');
       editButton.disabled=deleteButton.disabled=!!pendingDelete;
       footer.append(editButton,deleteButton);
       if(api.signature)footer.append(btn('Связи',()=>study.links(a,async id=>{if(await load()){const target=items.find(x=>x.id===id);if(target)await jump(target);else error('Заметка не найдена')}}),'notebook-action'));
       card.append(footer);list.append(card);
     }
     if(!list.childElementCount)list.append(el('p','Нет записей','empty'));
   }
   q.oninput=draw;drawPanel=draw;draw();
 }
 // Do not intercept modified clicks or Yomitan lookup gestures.
 api.stage.addEventListener('pointerup',e=>{if(e.button===0&&!e.shiftKey&&!e.ctrlKey&&!e.altKey&&!e.metaKey)setTimeout(showSelection,0)});
 api.stage.addEventListener('click',e=>{
   if(document.body.classList.contains('ink-mode')||e.button!==0||e.shiftKey||e.ctrlKey||e.altKey||e.metaKey||getSelection()?.toString().trim())return;
   const hit=painted.find(({range})=>[...range.getClientRects()].some(r=>e.clientX>=r.left&&e.clientX<=r.right&&e.clientY>=r.top&&e.clientY<=r.bottom));
   if(hit){e.stopImmediatePropagation();edit(hit.a)}
 },true);
 document.addEventListener('pointerdown',e=>{if(!menu.contains(e.target))hide()},true);
 document.addEventListener('keydown',e=>{
   if(editor){if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();editor.querySelector('.annotation-close').click()}return}
   if(e.key==='Escape'&&!menu.hidden){e.preventDefault();e.stopImmediatePropagation();hide(true);return}
    if(e.key==='F2'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!e.shiftKey&&!document.querySelector('dialog[open]')&&!/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)){
      if((!menu.hidden&&active)||showSelection()){e.preventDefault();e.stopImmediatePropagation();menu.querySelector('button')?.focus({preventScroll:true})}return
    }
    if(!menu.hidden&&menu.contains(document.activeElement)&&['ArrowDown','ArrowUp','ArrowLeft','ArrowRight','Home','End'].includes(e.key)){
      const buttons=[...menu.querySelectorAll('button:not(:disabled)')],i=buttons.indexOf(document.activeElement);if(i<0||!buttons.length)return;
      const next=e.key==='Home'?0:e.key==='End'?buttons.length-1:(i+(['ArrowRight','ArrowDown'].includes(e.key)?1:-1)+buttons.length)%buttons.length;
      e.preventDefault();e.stopImmediatePropagation();buttons[next].focus({preventScroll:true});return
    }
   if(e.shiftKey&&e.key.startsWith('Arrow'))setTimeout(showSelection,0);
   if(menu.hidden||!active||e.ctrlKey||e.altKey||e.metaKey||/INPUT|TEXTAREA|SELECT/.test(e.target.tagName))return;
   const k=e.key.toLowerCase();if(k==='q'||k==='n'||k==='c'){e.preventDefault();e.stopImmediatePropagation();if(k==='c'){navigator.clipboard.writeText(active.quote).then(()=>hide(true)).catch(error)}else commitSelection(k==='q'?'quote':'note')}
 },true);
 menu.addEventListener('focusout',e=>{if(e.relatedTarget&&!menu.contains(e.relatedTarget))hide()});
  function repositionOrHide(){
   if(!menu.hidden&&active&&menu.contains(document.activeElement)){
    const range=active.range,roots=api.roots(),box=range.getBoundingClientRect(),stage=api.stage.getBoundingClientRect();
    // Keep a keyboard action stable even if its still-valid selection scrolls offscreen.
    if(!range.collapsed&&range.startContainer.isConnected&&range.endContainer.isConnected&&roots.some(r=>r.contains(range.startContainer))&&roots.some(r=>r.contains(range.endContainer))){if(box.bottom>=stage.top&&box.top<=stage.bottom&&box.right>=stage.left&&box.left<=stage.right)positionMenu(range);return}
   }
   hide(true)
 }
 api.stage.addEventListener('scroll',repositionOrHide,{passive:true});window.addEventListener('resize',repositionOrHide);
 window.addEventListener('beforeunload',e=>{if(busy||editor||pendingDelete||study.blocked()){e.preventDefault();e.returnValue=''}});
 const observer=new MutationObserver(refresh);observer.observe(api.stage,{childList:true,subtree:true,characterData:true});
 return {load,refresh,notebook,hide,scheduleMarkDelete:async mark=>{if(busy||editor||pendingDelete)return;busy=true;let ok;try{ok=await load()}finally{busy=false}if(ok)scheduleMarkDelete(mark)},study:()=>{const p=api.openStudy();if(p)study.panel(p)},formula:()=>study.formula(''),openSaved:async id=>{const a=items.find(a=>a.id===id);if(a)await jump(a);else error('Запись не найдена в блокноте этой книги')},blocked:()=>busy||!!editor||!!pendingDelete||study.blocked()};
}
