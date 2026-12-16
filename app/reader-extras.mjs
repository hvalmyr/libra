// Optional reader tools. All sources stay local.
const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n};
const button=(text,fn,cls='outline-tool')=>{const n=el('button',text,cls);n.type='button';n.onclick=fn;return n};
export function previewDialog(title,open){
 const dialog=el('dialog','','reader-preview-dialog'),head=el('header','','reader-preview-head'),body=el('div','','reader-preview-body'),foot=el('footer','','reader-preview-foot');
 head.append(el('strong',title),button('×',()=>dialog.close(),'reader-preview-close'));
 foot.append(button('Перейти к разделу',()=>{dialog.close();open()}),button('Закрыть',()=>dialog.close()));
 dialog.append(head,body,foot);document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();return {dialog,body}
}
export function attachLoupe(stage){
 let enabled=false,source=null,raf=0,point=null;
 const lens=el('canvas','','reading-loupe');lens.width=lens.height=480;lens.hidden=true;document.body.append(lens);
 const ctx=lens.getContext('2d');
 function hide(){lens.hidden=true;point=null;source=null}
 function off(){enabled=false;hide();document.body.classList.remove('loupe-enabled')}
 function draw(){
  raf=0;if(!enabled||!source?.isConnected||!point){hide();return}
  const r=source.getBoundingClientRect(),w=source instanceof HTMLCanvasElement?source.width:source.naturalWidth,h=source instanceof HTMLCanvasElement?source.height:source.naturalHeight;
  if(!w||!h||r.width<=0||r.height<=0||point.x<r.left||point.x>r.right||point.y<r.top||point.y>r.bottom){hide();return}
  const sw=Math.min(w,240/2.5*w/r.width),sh=Math.min(h,240/2.5*h/r.height);
  const x=Math.max(0,Math.min(w-sw,(point.x-r.left)*w/r.width-sw/2)),y=Math.max(0,Math.min(h-sh,(point.y-r.top)*h/r.height-sh/2));
  ctx.clearRect(0,0,480,480);ctx.drawImage(source,x,y,sw,sh,0,0,480,480);
  lens.style.filter=getComputedStyle(source).filter;
  lens.style.left=Math.max(8,Math.min(innerWidth-248,point.x+18))+'px';lens.style.top=Math.max(8,Math.min(innerHeight-248,point.y+18))+'px';lens.hidden=false
 }
 stage.addEventListener('pointermove',ev=>{
  if(!enabled)return;
  source=ev.target.closest('.pdf-page')?.querySelector('canvas')||ev.target.closest('img');point={x:ev.clientX,y:ev.clientY};
  if(!source){hide();return}if(!raf)raf=requestAnimationFrame(draw)
 },{passive:true});
 stage.addEventListener('pointerleave',hide);stage.addEventListener('scroll',hide,{passive:true});window.addEventListener('blur',hide);
 document.addEventListener('keydown',ev=>{if(enabled&&ev.key==='Escape'){ev.preventDefault();ev.stopImmediatePropagation();off()}},true);
 return {get enabled(){return enabled},toggle(){if(enabled)off();else{enabled=true;document.body.classList.add('loupe-enabled')}return enabled},off}
}
export function normalizedRegion(a,b,r){
 const clamp=v=>Math.max(0,Math.min(1,v));
 if(!(r.width>0&&r.height>0))return null;
 const x=clamp((Math.min(a.x,b.x)-r.left)/r.width),y=clamp((Math.min(a.y,b.y)-r.top)/r.height);
 const w=clamp((Math.max(a.x,b.x)-r.left)/r.width)-x,h=clamp((Math.max(a.y,b.y)-r.top)/r.height)-y;
 return w*r.width>=8&&h*r.height>=8?{x,y,w,h}:null
}
export function attachRegions({stage,identity,post,openPanel,closePanel,go,status}){
 let armed=false,drag=null,items=[],busy=false;
 const hint=el('div','Выдели область на странице · Esc — отмена','region-hint');hint.hidden=true;document.body.append(hint);
 function clear(){if(drag){drag.overlay.remove();drag=null}armed=false;hint.hidden=true;document.body.classList.remove('region-selecting')}
 function arm(){closePanel();armed=true;hint.hidden=false;document.body.classList.add('region-selecting')}
 function request(action,extra={}){return post('/api/reader-regions',{...identity(),action,...extra},false)}
 async function load(){items=(await request('get')).regions;return items}
 function paint(root,r,cls='region-preview'){
  const n=el('div','',cls);Object.assign(n.style,{left:r.x*100+'%',top:r.y*100+'%',width:r.w*100+'%',height:r.h*100+'%'});root.append(n);return n
 }
 function list(){
  const p=openPanel();if(!p)return;
  const content=el('div','','region-list');p.append(button('Выделить область',arm),content);
  async function draw(){
   try{await load();if(!content.isConnected)return;content.replaceChildren();
    if(!items.length)content.append(el('p','Нет закладок областей','empty'));
    for(const item of items){
     const row=el('div','','region-row'),caption=el('span',item.label||'Область на странице '+item.page);
     const open=button('PDF '+item.page,async()=>{closePanel();await go(item.page,root=>{const box=paint(root,item);const rr=box.getBoundingClientRect(),sr=stage.getBoundingClientRect();stage.scrollTop+=rr.top-sr.top-stage.clientHeight*.25;stage.scrollLeft+=rr.left-sr.left-stage.clientWidth*.25;setTimeout(()=>box.remove(),4500)})});
     const del=button('×',async()=>{if(busy||!confirm('Удалить закладку области?'))return;busy=true;try{await request('remove',{id:item.id});await draw()}catch(e){status(e.message)}finally{busy=false}});del.setAttribute('aria-label','Удалить '+caption.textContent);
     row.append(caption,open,del);content.append(row)
    }
   }catch(e){content.textContent=e.message}
  }draw()
 }
 function saveRegion(page,r){
  const dialog=el('dialog','','reader-preview-dialog'),label=el('input');label.placeholder='Например, формула 4.2';label.maxLength=200;label.setAttribute('aria-label','Название области');
  const err=el('p','','empty'),save=button('Сохранить',async()=>{if(busy)return;busy=true;save.disabled=true;try{await request('put',{id:crypto.randomUUID(),page,...r,label:label.value});dialog.close();status('Область сохранена')}catch(e){err.textContent=e.message}finally{busy=false;save.disabled=false}});
  dialog.append(el('strong','Закладка области · PDF '+page),label,err,save,button('Отмена',()=>{if(!busy)dialog.close()}));document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();label.focus()
 }
 stage.addEventListener('pointerdown',ev=>{
  if(!armed||ev.button!==0)return;const root=ev.target.closest('.pdf-page'),page=Number(root?.querySelector('.textLayer')?.dataset.annotationUnit);
  if(!root||!Number.isInteger(page))return;
  ev.preventDefault();ev.stopImmediatePropagation();getSelection()?.removeAllRanges();
  const a={x:ev.clientX,y:ev.clientY},overlay=paint(root,{x:0,y:0,w:0,h:0},'region-preview region-drag');
  drag={root,page,a,overlay,id:ev.pointerId};stage.setPointerCapture?.(ev.pointerId)
 },true);
 stage.addEventListener('pointermove',ev=>{
  if(!drag||ev.pointerId!==drag.id)return;ev.preventDefault();ev.stopImmediatePropagation();
  const r=normalizedRegion(drag.a,{x:ev.clientX,y:ev.clientY},drag.root.getBoundingClientRect());if(r)Object.assign(drag.overlay.style,{left:r.x*100+'%',top:r.y*100+'%',width:r.w*100+'%',height:r.h*100+'%'})
 },true);
 let suppressClick=false;
 stage.addEventListener('pointerup',ev=>{
  if(!drag||ev.pointerId!==drag.id)return;ev.preventDefault();ev.stopImmediatePropagation();
  const {root,page,a}=drag,r=normalizedRegion(a,{x:ev.clientX,y:ev.clientY},root.getBoundingClientRect());
  suppressClick=true;setTimeout(()=>suppressClick=false,250);clear();if(r)saveRegion(page,r)
 },true);
 stage.addEventListener('click',ev=>{if(suppressClick){ev.preventDefault();ev.stopImmediatePropagation();suppressClick=false}},true);
 stage.addEventListener('pointercancel',clear);window.addEventListener('blur',()=>{if(armed)clear()});
 document.addEventListener('keydown',ev=>{if(armed&&ev.key==='Escape'){ev.preventDefault();ev.stopImmediatePropagation();clear()}},true);
 return {list,arm,clear}
}


// Internal same-origin reader shell; no visible transition to a separate workspace.
export function inWorkspace(){return window.parent!==window&&new URL(location.href).searchParams.get('workspace')==='1'}
export function workspaceVisible(){if(!inWorkspace())return true;try{return window.parent.libraWorkspaceVisible(window)===true}catch{return false}}
export function workspaceNavigate(rel){if(!inWorkspace())return false;try{return window.parent.libraWorkspaceNavigate(window,rel)===true}catch{return false}}
export function workspacePlan(context){if(!inWorkspace())return false;try{return window.parent.libraWorkspacePlan(window,context)===true}catch{return false}}
export function workspaceMenu(value){if(inWorkspace())try{window.parent.libraWorkspaceMenu(window,value)}catch{}}
export function connectWorkspace(prepare,setMenu){
 if(!inWorkspace())return;
 document.body.classList.add('in-workspace');
 const header=document.getElementById('toolbar');if(header){header.hidden=true;header.setAttribute('aria-hidden','true')}
 const themeObserver=new MutationObserver(()=>{try{window.parent.libraWorkspaceTheme(window)}catch{}});themeObserver.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
 window.libraReaderPrepareExit=prepare;
 window.libraReaderSetMenu=setMenu;
 const focus=()=>{try{window.parent.libraWorkspaceFocus(window)}catch{}};
 window.addEventListener('focus',focus);document.addEventListener('pointerdown',focus,true)
}

// Non-modal reader panels must support keyboard entry and a predictable way back.
// The visible toolbar may live in the parent workspace, rather than in this frame.
export function readerPanelFocus(stage){
 let origin=null;
 const usable=node=>!!node?.isConnected&&!node.disabled&&!node.closest('[hidden],[inert]')&&node.getClientRects().length>0;
 function capture(){
  let node=document.activeElement;
  if(inWorkspace()){
   try{const parentNode=window.parent.document.activeElement;if(parentNode?.matches('[data-reader-control],#workspaceMore'))node=parentNode}catch{}
  }
  if(node?.closest('.popup'))return;
  origin=usable(node)&&node!==document.body?node:stage
 }
 function enter(node){if(usable(node))node.focus({preventScroll:true})}
 function restore(){
  const target=origin;origin=null;
  if(target?.ownerDocument!==document&&inWorkspace()){
   try{if(window.parent.libraWorkspaceVisible(window)&&usable(target)){target.focus({preventScroll:true});return}}catch{}
  }else if(usable(target)){target.focus({preventScroll:true});return}
  if(workspaceVisible())stage.focus({preventScroll:true})
 }
 function clear(){origin=null}
 return {capture,enter,restore,clear}
}

/* Search ranges are ephemeral and never modify the selectable publication DOM. */
export function clearSearchHit(){globalThis.CSS?.highlights?.delete('libra-search-hit')}
export function initialSearchQuery(){const q=new URLSearchParams(location.hash.slice(1)).get('find')||'';return q.length<=300?q:''}
function searchFold(s){return s.normalize('NFKC').toLowerCase().replace(/ё/g,'е').replace(/ß/g,'ss').replace(/ς/g,'σ')}
export function revealSearchHit(root,query,stage){
 clearSearchHit();if(!root?.isConnected||!query||query.length>300||!globalThis.CSS?.highlights||!globalThis.Highlight)return false;
 const needle=searchFold(query).replace(/\s+/gu,' ').trim();if(!needle)return false;
 // Preserve real inline adjacency first; a second pass models extraction with spaces
 // between PDF spans or ebook text nodes. Each normalized character maps to a DOM offset.
 const nodes=[],walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);let node,total=0;
 while(node=walker.nextNode()){if(!node.length)continue;total+=node.length;if(total>250000||nodes.length>=25000)return false;nodes.push(node)}
 const pdf=root.classList.contains('textLayer'),block=n=>n.parentElement?.closest('p,h1,h2,h3,h4,h5,h6,li,dt,dd,td,th,div,section,blockquote,pre,figcaption');
 for(const separated of pdf?[true]:[false,true]){
  let body='',pendingSpace=null;const starts=[],ends=[];
  function append(value,start,end){
   if(/\s/u.test(value)){if(body.length&&!pendingSpace)pendingSpace={start,end};return}
   if(pendingSpace){body+=' ';starts.push(pendingSpace.start);ends.push(pendingSpace.end);pendingSpace=null}
   body+=value;for(let i=0;i<value.length;i++){starts.push(start);ends.push(end)}
  }
  for(const [index,n] of nodes.entries()){
   if(index&&(separated||block(n)!==block(nodes[index-1])))append(' ',[nodes[index-1],nodes[index-1].length],[n,0]);
   // Combining marks are folded together with their base character.
   for(const part of n.data.matchAll(/\P{M}\p{M}*|\p{M}+/gu)){
    const start=[n,part.index],end=[n,part.index+part[0].length];
    for(const c of searchFold(part[0]))append(c,start,end)
   }
  }
  const i=body.indexOf(needle);if(i<0)continue;
  const range=new Range();range.setStart(...starts[i]);range.setEnd(...ends[i+needle.length-1]);
  const rect=range.getBoundingClientRect();if(range.collapsed||(!rect.width&&!rect.height))continue;
  const highlight=new Highlight(range);highlight.priority=5;CSS.highlights.set('libra-search-hit',highlight);
  const r=stage.getBoundingClientRect();stage.scrollTop+=rect.top-r.top-stage.clientHeight*.35;
  if(rect.left<r.left||rect.right>r.right)stage.scrollLeft+=rect.left-r.left-stage.clientWidth*.2;
  return true
 }
 return false
}
