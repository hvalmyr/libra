import {annotations} from '/annotations.mjs';
import {previewDialog,attachLoupe,inWorkspace,workspaceVisible,workspaceNavigate,workspacePlan,workspaceMenu,connectWorkspace,readerPanelFocus,clearSearchHit,initialSearchQuery,revealSearchHit} from '/reader-extras.mjs';
import {attachJumpHistory} from '/reader-history.mjs';
import {attachReadingStats,showReadingStats} from '/reading-stats.mjs';
// Reflowable reader. Publication data is rendered as DOM text and allowlisted nodes.
const $=id=>document.getElementById(id),stage=$('stage'),article=$('text');
const panelFocus=readerPanelFocus(stage);
const path=new URL(location.href).searchParams.get('path')||'';
const qs='?path='+encodeURIComponent(path);
const icons={list:'<path d="M8 5h12M8 12h12M8 19h12"/><circle cx="4" cy="5" r=".7"/><circle cx="4" cy="12" r=".7"/><circle cx="4" cy="19" r=".7"/>',search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',bookmark:'<path d="M6 3h12v18l-6-4-6 4z"/>',bookmarkfill:'<path d="M6 3h12v18l-6-4-6 4z" fill="currentColor"/>',down:'<path d="m6 9 6 6 6-6"/>',left:'<path d="m15 5-7 7 7 7"/>',right:'<path d="m9 5 7 7-7 7"/>',close:'<path d="m6 6 12 12M18 6 6 18"/>',sliders:'<path d="M4 6h16M4 12h16M4 18h16"/><circle cx="8" cy="6" r="2" fill="var(--bg)"/><circle cx="16" cy="12" r="2" fill="var(--bg)"/><circle cx="10" cy="18" r="2" fill="var(--bg)"/>',unread:'<circle cx="12" cy="12" r="8.5"/>',reading:'<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor" stroke="none"/>',done:'<circle cx="12" cy="12" r="9" fill="currentColor" stroke="none"/>',paused:'<circle cx="12" cy="12" r="8.5"/><path d="M10 8v8m4-8v8"/>'};
function glyph(name){return '<svg viewBox="0 0 24 24" aria-hidden="true">'+icons[name]+'</svg>'}
Object.assign(icons,{left:'<path d="m15 6-6 6 6 6"/>',right:'<path d="m9 6 6 6-6 6"/>',down:'<path d="m6 9 6 6 6-6"/>'});
document.querySelectorAll('[data-glyph]').forEach(b=>b.innerHTML=glyph(b.dataset.glyph));
let panelSide='right';try{panelSide=localStorage.getItem('libra-panel-side')==='left'?'left':'right'}catch{}
function setPanelSide(v){panelSide=v==='left'?'left':'right';document.documentElement.dataset.panelSide=panelSide;try{localStorage.setItem('libra-panel-side',panelSide)}catch{}}
setPanelSide(panelSide);
function syncMenuSlider(value,max,min=0){
 const slider=$('menuProgress');slider.min=String(min);slider.max=String(max);slider.value=String(value);slider.disabled=max<=min;slider.style.setProperty('--pct',(max>min?100*(value-min)/(max-min):100)+'%');
}
$('menuProgress').addEventListener('input',e=>{const x=e.target;const min=Number(x.min),max=Number(x.max);x.style.setProperty('--pct',(max>min?100*(Number(x.value)-min)/(max-min):100)+'%')});

const statuses=['Не начато','В процессе','Завершено','Отложено'],statusIcons=['unread','reading','done','paused'];
const allowed=new Set('div section article p h1 h2 h3 h4 h5 h6 blockquote pre code em strong i b u s sub sup ul ol li dl dt dd table thead tbody tfoot tr th td br hr span figure figcaption'.split(' '));
function node(value){
 if(typeof value==='string')return document.createTextNode(value);
 if(!Array.isArray(value)||!Array.isArray(value[1]))return document.createTextNode('');
 const [tag,children,meta]=value;
 if(tag==='img'){
   const img=document.createElement('img');img.alt=String(children[1]||'');img.decoding='async';
   if(/^data:image\/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+$/.test(children[0]))img.src=children[0];
   return img;
 }
 const e=document.createElement(meta?.link?'a':allowed.has(tag)?tag:'span');if(meta?.anchor)e.dataset.bookAnchor=meta.anchor;if(meta?.link){e.href='#';e.onclick=event=>{event.preventDefault();followLink(meta.link,!!meta.note||event.shiftKey)}}for(const child of children)e.append(node(child));return e;
}
function textOf(value){return typeof value==='string'?value:value[0]==='img'?'':value[1].map(textOf).join(' ')}
function button(text,fn,cls=''){const b=document.createElement('button');b.type='button';b.textContent=text;b.className=cls;b.onclick=fn;return b}
function element(tag,text='',cls=''){const e=document.createElement(tag);e.textContent=text;e.className=cls;return e}
function clamp(n,lo,hi){return Math.max(lo,Math.min(hi,n))}
let info=null,current=0,weights=[],total=1,controls=false,panel='',timer,queue=Promise.resolve(),pending=0,saveError=false,dirty=false,restoring=false,ready=false,markBusy=false,pointer=null;
let prefs={size:20,font:'serif',leading:1.6,width:70};
try{const p=JSON.parse(localStorage.getItem('libra-ebook-appearance')||'{}');
 if(Number.isFinite(p.size))prefs.size=clamp(p.size,14,36);
 if(['serif','sans','mono'].includes(p.font))prefs.font=p.font;
 if([1.35,1.6,1.9].includes(p.leading))prefs.leading=p.leading;
 if([55,70,90].includes(p.width))prefs.width=p.width;
}catch{}
function theme(v){if(!['white','light','dark','black'].includes(v))v='light';document.documentElement.dataset.theme=v;try{localStorage.setItem('libra-reader-theme',v)}catch{}}
function applyStyle(){
 article.style.setProperty('--reading-size',prefs.size+'px');
 article.style.setProperty('--reading-leading',prefs.leading);
 article.style.setProperty('--reading-width',prefs.width+'ch');
 article.style.setProperty('--reading-font',prefs.font==='serif'?'Georgia, "Times New Roman", serif':prefs.font==='mono'?'ui-monospace, monospace':'system-ui, sans-serif');
 $('fontReset').textContent=prefs.size+'px';$('smaller').disabled=prefs.size<=14;$('larger').disabled=prefs.size>=36;
}
function offset(){const max=stage.scrollHeight-stage.clientHeight;return max>1?clamp(stage.scrollTop/max,0,1):1}
function progress(f=offset()){return clamp((weights[current]+info.chapters[current].weight*f)/total*100,0,100)}
function position(){return {path,chapter:current,offset:offset(),progress:progress(),chapters:info.chapters.length}}
function update(){
 if(!ready)return;const pct=progress();syncMenuSlider(pct,100);$('menuChapterTitle').textContent=info.chapters[current].title;$('menuChapter').title=info.chapters[current].title;$('menuRemaining').textContent='ещё '+(info.chapters.length-current-1)+' разд.';$('menuPosition').textContent=Math.floor(pct)+'% · '+(current+1)+' из '+info.chapters.length+' разд.';$('fill').style.width=pct+'%';$('progress').setAttribute('aria-valuenow',pct.toFixed(2));
 $('position').textContent=Math.floor(pct)+'%';$('chapter').textContent=info.chapters[current].title;
 $('chapter').title=info.chapters[current].title;$('prev').disabled=current===0&&stage.scrollTop<=1;
 $('next').disabled=current===info.chapters.length-1&&offset()>=.999;
 const marked=!!currentMark();
 $('markBtn').innerHTML=glyph(marked?'bookmarkfill':'bookmark');$('markBtn').setAttribute('aria-pressed',String(marked));
 $('markBtn').title=marked?'Удалить закладку':'Добавить закладку';$('markBtn').setAttribute('aria-label',$('markBtn').title);
 $('markBtn').disabled=markBusy;
 const status=info.status,idx=Math.max(0,statuses.indexOf(status));$('statusBtn').innerHTML=glyph(statusIcons[idx]);
 $('statusBtn').title='Статус: '+statuses[idx];$('statusBtn').setAttribute('aria-label',$('statusBtn').title);$('statusBtn').disabled=!info.tracked;
}
async function post(route,payload){
 const r=await fetch(route,{method:'POST',headers:{'Content-Type':'application/json','X-Library-Token':info.token},body:JSON.stringify(payload),keepalive:true});
 const data=await r.json();if(!r.ok)throw Error(data.error||'Ошибка сервера');return data;
}
function persist(status){
 if(!ready)return queue;clearTimeout(timer);dirty=false;const payload=position();if(status)payload.status=status;pending++;
 queue=queue.then(async()=>{try{const r=await post('/api/ebook-position',payload);info.status=r.status;saveError=false;$('saved').textContent='';update()}catch(e){saveError=true;$('saved').textContent='Не сохранено: '+e.message}finally{pending--}});return queue;
}
function jumpOffset(f){
 restoring=true;stage.scrollTop=clamp(f,0,1)*Math.max(0,stage.scrollHeight-stage.clientHeight);
 requestAnimationFrame(()=>{restoring=false;update()});
}
function layoutChange(fn){window.dispatchEvent(new Event('libra-reading-jump'));const f=ready?offset():0;fn();applyStyle();try{localStorage.setItem('libra-ebook-appearance',JSON.stringify(prefs))}catch{}if(ready){jumpOffset(f);requestAnimationFrame(()=>persist())}}
function changeSize(d){layoutChange(()=>{prefs.size=clamp(prefs.size+d,14,36)})}
const nextFrame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
const jumpHistory=attachJumpHistory({
 capture:()=>ready?{chapter:current,offset:offset()}:null,
 equal:(a,b)=>a.chapter===b.chapter&&Math.abs(a.offset-b.offset)<.000002,
 restore:async p=>{openChapter(p.chapter,p.offset,false);await nextFrame();if(current!==p.chapter)return false;update();await persist();return true},
 error:e=>$('saved').textContent=e.message
});
function jumpChapter(n,f=0,after=null){
 if(!ready||!Number.isInteger(n)||n<0||n>=info.chapters.length)return Promise.resolve(false);
 return jumpHistory.jump(async()=>{
  openChapter(n,f,false);await nextFrame();if(current!==n)return false;
  if(after)after();
  update();await persist();return current===n
 })
}
function followLink(target,preview=false){
 if(!ready)return;
 function contains(v){return Array.isArray(v)&&(v[2]?.anchor===target||v[0]!=='img'&&v[1].some(contains))}
 const candidates=[];for(let i=0;i<info.chapters.length;i++){const c=info.chapters[i];if(contains(c.tree)||c.source!==undefined&&target===c.source+'#')candidates.push(i)}
 if(candidates.length!==1){$('saved').textContent='Внутренняя ссылка не найдена или неоднозначна';return}
 const n=candidates[0],go=()=>jumpChapter(n,0,()=>{const dest=[...article.querySelectorAll('[data-book-anchor]')].find(x=>x.dataset.bookAnchor===target);if(dest)stage.scrollTop+=dest.getBoundingClientRect().top-stage.getBoundingClientRect().top-90});
 if(!preview){go();return}
 function find(v){if(!Array.isArray(v)||v[0]==='img')return null;if(v[2]?.anchor===target)return v;for(const child of v[1]){const result=find(child);if(result)return result}return null}
 const value=find(info.chapters[n].tree)||info.chapters[n].tree,{body}=previewDialog('Сноска / внутренняя ссылка',go);
 body.textContent=textOf(value).replace(/\s+/g,' ').trim().slice(0,6000)||'Текст недоступен. Можно перейти к разделу.';

}
function openChapter(n,f=0,save=true){
 if(!info)return;clearSearchHit();n=clamp(Math.round(n),0,info.chapters.length-1);current=n;restoring=true;
 article.dataset.annotationUnit=String(n);article.replaceChildren(node(info.chapters[n].tree));$('message').textContent='';ready=true;
 jumpOffset(f);update();if(save)requestAnimationFrame(()=>persist());
}
function step(d){
 if(!ready||jumpHistory.busy)return;
 const max=stage.scrollHeight-stage.clientHeight;
 if(d>0&&stage.scrollTop<max-2||d<0&&stage.scrollTop>2){stage.scrollBy({top:d*stage.clientHeight*.86,behavior:'auto'});return}
 if(d>0&&current<info.chapters.length-1)openChapter(current+1,0);
 else if(d<0&&current>0)openChapter(current-1,1);
}
function showControls(v,focusStage=true){controls=v;$('readerNav').hidden=!v;document.body.classList.toggle('show-controls',v);$('toolbar').classList.toggle('off',!v);$('toolbar').inert=!v;if(!v){closePanel();panelFocus.clear();if(focusStage)stage.focus({preventScroll:true})}$('hint').classList.add('fade');workspaceMenu(v)}
function closePanel(restore=false){const wasOpen=!$('panel').hidden;panel='';$('panel').hidden=true;$('panelBody').replaceChildren();$('identity').setAttribute('aria-expanded','false');if(restore===true&&wasOpen)panelFocus.restore()}
function openPanel(name,title,left=false){
 if(panel===name){closePanel(true);return null}
 panelFocus.capture();closePanel();showControls(true);panel=name;$('panel').className='popup'+(left?' left':'');$('panelTitle').textContent=title;$('panel').hidden=false;panelFocus.enter($('close'));
 return $('panelBody');
}
function choices(parent,label,options,selected,fn){
 parent.append(element('p',label));const row=element('div','','choice');
 for(const [v,t] of options){const b=button(t,()=>{fn(v);row.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',String(x===b)))});b.setAttribute('aria-pressed',String(v===selected));row.append(b)}parent.append(row);
}
function appearance(){
 const p=openPanel('appearance','Вид чтения');if(!p)return;
 choices(p,'Тема',[['white','Белая'],['light','Бумага'],['dark','Чернила'],['black','Чёрная']],document.documentElement.dataset.theme,theme);
 choices(p,'Шрифт',[['serif','Антиква'],['sans','Гротеск'],['mono','Моно']],prefs.font,v=>layoutChange(()=>prefs.font=v));
 choices(p,'Межстрочный интервал',[[1.35,'Плотно'],[1.6,'Обычно'],[1.9,'Свободно']],prefs.leading,v=>layoutChange(()=>prefs.leading=v));
 choices(p,'Ширина строки',[[55,'Узкая'],[70,'Средняя'],[90,'Широкая']],prefs.width,v=>layoutChange(()=>prefs.width=v));
 choices(p,'Сторона панелей',[['left','Слева'],['right','Справа']],panelSide,setPanelSide);
 p.append(button('Полноэкранный режим',()=>{if(document.fullscreenElement)document.exitFullscreen?.();else document.documentElement.requestFullscreen?.().catch(()=>{});closePanel()},'result'));
}
async function planCurrentReading(){
 if(!ready||!info?.tracked)return;
 if(inWorkspace()){if(!await prepareReaderExit())return;closePanel();if(!workspacePlan({token:info.token,signature:info.sourceSignature,unit:current,label:'Раздел '+(current+1)+' · '+info.chapters[current].title}))$('saved').textContent='Не удалось открыть планировщик.';return}
 if(await prepareReaderExit())location.href='/?planReading='+encodeURIComponent(path)
}
function additionalTools(){const p=openPanel('tools','Инструменты');if(!p)return;p.append(element('h3','Обучение','reader-tool-heading'));if(ready&&info?.tracked)p.append(button('Запланировать чтение',planCurrentReading,'outline-tool'));p.append(button('Учёба',()=>annotationUI.study(),'outline-tool'),element('h3','Аннотации','reader-tool-heading'),button('Ввести формулу LaTeX',()=>annotationUI.formula(),'outline-tool'),element('h3','Просмотр документа','reader-tool-heading'),button(loupe.enabled?'Выключить лупу':'Лупа для иллюстраций',()=>{loupe.toggle();closePanel();showControls(false)},'outline-tool'));}
function toc(){if(!ready)return;const p=openPanel('toc','Оглавление',true);if(!p)return;
 // Structural headings are derived from the sanitized tree without splitting chapters or shifting annotation units.
 function headings(v,out){if(!Array.isArray(v)||v[0]==='img')return;if(/^h[1-6]$/.test(v[0]))out.push(textOf(v).replace(/\s+/g,' ').trim());for(const x of v[1])headings(x,out)}
 info.chapters.forEach((c,i)=>{
  p.append(button(c.title,()=>{jumpChapter(i);closePanel()},'result'+(i===current?' active':'')));
  const h=[];headings(c.tree,h);h.forEach((title,index)=>{if(!title||index===0&&title===c.title)return;
   const b=button(title.slice(0,250),()=>{jumpChapter(i,0,()=>{const target=article.querySelectorAll('h1,h2,h3,h4,h5,h6')[index];if(target)stage.scrollTop+=target.getBoundingClientRect().top-stage.getBoundingClientRect().top-50});closePanel()},'result ebook-subheading');p.append(b)
  })
 });
}
function currentMark(){return info?.bookmarks?.find(x=>x.chapter===current&&Math.abs(x.offset-offset())<=Math.max(.000002,1/Math.max(1,stage.scrollHeight-stage.clientHeight)))}
async function mark(){
 if(!ready||markBusy||annotationUI.blocked())return;const existing=currentMark();if(existing){await annotationUI.scheduleMarkDelete(existing);return}markBusy=true;update();const payload=position();payload.action='put';
 try{const r=await post('/api/ebook-bookmark',payload);info.bookmarks=r.bookmarks;if(panel==='marks'){closePanel();marks()}}catch(e){$('saved').textContent=e.message}finally{markBusy=false;update()}
}
function marks(){if(!ready)return;const p=openPanel('marks','Закладки',true);if(!p)return;
 if(!info.bookmarks.length)p.append(element('p','Закладок пока нет.','empty'));
 for(const b of info.bookmarks)p.append(button((info.chapters[b.chapter]?.title||'Раздел '+(b.chapter+1))+' · '+Math.round(b.offset*100)+'%',()=>{jumpChapter(b.chapter,b.offset);closePanel()},'result'));
}
function statusMenu(){if(!ready||!info.tracked)return;const p=openPanel('status','Статус');if(!p)return;
 statuses.forEach((s,i)=>{const b=button(s,()=>{persist(s);closePanel()},'status-option');b.insertAdjacentHTML('afterbegin',glyph(statusIcons[i]));b.setAttribute('aria-checked',String(info.status===s));p.append(b)});
}
function readerUrl(rel){return (/\.(epub|fb2|fb2\.zip)$/i.test(rel)?'/ebook':'/reader')+'?path='+encodeURIComponent(rel)}
async function prepareReaderExit(){
 if(annotationUI.blocked()||markBusy||jumpHistory.busy||document.querySelector('dialog[open]')){$('saved').textContent='Заверши текущую операцию.';return false}
 clearTimeout(timer);if(ready)persist();await queue;
 if(saveError){$('saved').textContent='Не удалось сохранить позицию. Повторите попытку.';return false}
 return true
}
async function navigate(rel){if(!await prepareReaderExit())return;if(inWorkspace()){if(!workspaceNavigate(rel))$('saved').textContent='Не удалось открыть книгу в рабочем пространстве.';return}location.href=rel?readerUrl(rel):'/'}
async function quick(){
 const p=openPanel('quick','Быстрый доступ',true);if(!p)return;$('identity').setAttribute('aria-expanded','true');
 const q=element('input','','searchbox');q.type='search';q.placeholder='Название или автор';q.setAttribute('aria-label','Найти книгу');const list=element('div','','quick-list');p.append(q,list);q.focus();
 try{const r=await fetch('/reader/catalog');if(!r.ok)throw Error('Каталог недоступен');const books=await r.json();if(panel!=='quick'||!p.contains(q))return;
 function draw(){list.replaceChildren();const words=q.value.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
 const found=words.length?books.filter(b=>words.every(w=>(b.title+' '+b.author).toLocaleLowerCase().includes(w))).slice(0,50):books.filter(b=>b.page||Number.isInteger(b.chapter)||b.path===path).slice(0,8);
 for(const b of found){const item=button('',()=>b.path===path?closePanel():navigate(b.path),'result'+(b.path===path?' active':''));const m=element('span','','meta');m.append(element('strong',b.title),element('small',b.author||''));item.append(m);list.append(item)}
 if(!found.length)list.append(element('p','Ничего не найдено.'))}
 q.oninput=draw;q.onkeydown=e=>{if(e.key==='Enter')list.querySelector('button')?.click()};draw();
 }catch(e){list.textContent=e.message}
}
function showSearchChapter(query){const found=revealSearchHit(article,query,stage);if(!found)$('saved').textContent='Раздел открыт; совпадение в отображаемом тексте не найдено.';return found}
function search(){if(!ready)return;const p=openPanel('search','Поиск по тексту',true);if(!p)return;
 const q=element('input','','searchbox');q.type='search';q.placeholder='Слово или фраза';q.setAttribute('aria-label','Поисковый запрос');const list=element('div'),form=element('form','','inline-find'),find=button('Найти',()=>{});find.type='submit';find.onclick=null;form.append(q,find);p.append(form,list);q.focus();
 form.onsubmit=e=>{e.preventDefault();{list.replaceChildren();const phrase=q.value.trim().toLocaleLowerCase();if(!phrase)return;let count=0;
 for(let i=0;i<info.chapters.length&&count<100;i++){const text=textOf(info.chapters[i].tree).replace(/\s+/g,' '),at=text.toLocaleLowerCase().indexOf(phrase);if(at<0)continue;count++;const b=button('',()=>{closePanel();jumpChapter(i,0,()=>showSearchChapter(phrase))},'result');const m=element('span','','meta');m.append(element('strong',info.chapters[i].title),element('small',text.slice(Math.max(0,at-45),at+phrase.length+90)));b.append(m);list.append(b)}
 if(!count)list.append(element('p','Ничего не найдено.'))}};
}
$('library').onclick=()=>navigate(null);$('identity').onclick=quick;$('appearanceBtn').onclick=appearance;$('readerTools').onclick=additionalTools;$('tocBtn').onclick=$('chapter').onclick=toc;
$('markBtn').onclick=mark;$('marksBtn').onclick=()=>annotationUI.notebook();$('statusBtn').onclick=statusMenu;$('searchBtn').onclick=search;$('close').onclick=()=>closePanel(true);
$('smaller').onclick=()=>changeSize(-2);$('larger').onclick=()=>changeSize(2);$('fontReset').onclick=()=>layoutChange(()=>prefs.size=20);
$('prev').onclick=()=>step(-1);$('next').onclick=()=>step(1);
function seekFraction(f){if(!ready)return;const value=clamp(f,0,1)*total;let i=weights.length-1;while(i>0&&weights[i]>value)i--;jumpChapter(i,(value-weights[i])/info.chapters[i].weight)}
$('menuChapter').onclick=()=>toc();$('menuPosition').onclick=()=>toc();$('menuProgress').step='0.1';$('menuProgress').onchange=e=>seekFraction(Number(e.target.value)/100);
$('progress').onclick=e=>seekFraction(e.clientX/innerWidth);
$('progress').onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();e.stopPropagation();step(e.key==='ArrowRight'?1:-1)}};
stage.addEventListener('scroll',()=>{if(!ready||restoring)return;update();dirty=true;clearTimeout(timer);timer=setTimeout(()=>persist(),450)},{passive:true});
stage.addEventListener('pointerdown',e=>pointer={x:e.clientX,y:e.clientY});
stage.addEventListener('click',e=>{if(e.button!==0||e.ctrlKey||e.altKey||e.shiftKey||e.metaKey||getSelection()?.toString().trim()||!pointer||Math.hypot(e.clientX-pointer.x,e.clientY-pointer.y)>6||e.target.closest('button,a,input'))return;showControls(!controls)});
document.addEventListener('keydown',e=>{if(e.defaultPrevented||document.querySelector('dialog[open]'))return;if(e.key==='Escape'){if(panel){e.preventDefault();closePanel(true)}else showControls(!controls);return}if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='f'){e.preventDefault();search();return}if(e.ctrlKey||e.metaKey||e.altKey||e.shiftKey||/INPUT|BUTTON|TEXTAREA|SELECT/.test(e.target.tagName)||getSelection()?.toString())return;
 if(['ArrowRight','ArrowLeft'].includes(e.key)){e.preventDefault();step(e.key==='ArrowRight'?1:-1)}
 else if(['+','=','-','0'].includes(e.key)){e.preventDefault();e.key==='0'?layoutChange(()=>prefs.size=20):changeSize(e.key==='-'?-2:2)}});
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden'&&dirty)persist()});
window.addEventListener('beforeunload',e=>{if(dirty)persist();if(pending||saveError||markBusy){e.preventDefault();e.returnValue=''}});
async function init(){
 try{const r=await fetch('/ebook/state'+qs),data=await r.json();if(!r.ok)throw Error(data.error||'Не удалось открыть книгу');info=data;info.bookmarks=info.bookmarks||[];
 $('title').textContent=info.title;$('author').textContent=info.author;document.title=info.title+' · Либра.';
 let t=info.theme;try{t=localStorage.getItem('libra-reader-theme')||t}catch{}theme(t);applyStyle();
 let sum=0;weights=info.chapters.map(c=>{const before=sum;sum+=c.weight;return before});total=Math.max(1,sum);
 const target=new URL(location.href).searchParams,at=target.get('at'),offset=target.get('offset');const jump=at!==null&&/^\d+$/.test(at);openChapter(jump?Number(at):info.position?.chapter||0,jump?(offset!==null&&Number.isFinite(Number(offset))?clamp(Number(offset),0,1):0):info.position?.offset||0);await annotationUI.load();if(target.get('annotation'))await annotationUI.openSaved(target.get('annotation'));else if(initialSearchQuery()){await nextFrame();showSearchChapter(initialSearchQuery());update();await persist()}
 }catch(e){$('message').textContent='Не удалось открыть книгу: '+e.message;$('readerRecovery').hidden=false;showControls(true)}
}
$('readerRetry').onclick=()=>location.reload();$('readerReturn').onclick=()=>navigate(null);
const annotationUI=annotations({
 path,stage,signature:()=>info?.sourceSignature,unit:()=>current,jumpUnit:n=>{closePanel();jumpChapter(n)},openStudy:()=>ready?openPanel('study','Учёба',true):null,roots:()=>ready?[article]:[],post,
 message:s=>$('saved').textContent=s,
 go:n=>openChapter(n,0),travel:fn=>jumpHistory.jump(fn),label:n=>info?.chapters[n]?.title||'Раздел '+(n+1),
 marks:()=>info?.bookmarks||[],
 markLabel:b=>(info?.chapters[b.chapter]?.title||'Раздел '+(b.chapter+1))+' · '+Math.round(b.offset*100)+'%',
 goMark:b=>jumpChapter(b.chapter,b.offset),
 removeMark:async(b,expected)=>{if(markBusy)throw Error('Закладка ещё сохраняется');markBusy=true;update();try{const r=await post('/api/ebook-bookmark',{path,chapter:b.chapter,chapters:info.chapters.length,offset:b.offset,action:'remove',expected});info.bookmarks=r.bookmarks}finally{markBusy=false;update()}},
 openPanel:()=>ready?openPanel('notebook','Блокнот',true):null,closePanel
});
const loupe=attachLoupe(stage);
const readingStats=attachReadingStats({
 post,identity:()=>info?{path,signature:info.sourceSignature}:null,
 measure:()=>ready?{fraction:progress()/100,maxStep:.035}:null,
 reading:()=>ready&&workspaceVisible()&&!jumpHistory.busy&&!restoring&&!controls&&!$('message').textContent&&!document.querySelector('.annotation-menu:not([hidden])')
});
$('readingStats').onclick=()=>{if(!ready)return;const p=openPanel('reading-stats','Статистика чтения');if(p)showReadingStats(p,readingStats,Math.round(progress())+'% · раздел '+(current+1)+' из '+info.chapters.length,{book:1-progress()/100,chapter:info.chapters[current].weight*(1-offset())/total})};
connectWorkspace(prepareReaderExit,v=>{if(controls!==v)showControls(v,false)});
applyStyle();setTimeout(()=>$('hint').classList.add('fade'),4500);init();
