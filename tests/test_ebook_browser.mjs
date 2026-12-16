// Real browser integration without a runtime or npm dependency.
// EPUB/FB2 is parsed by the real server; PDF.js is explicitly a deterministic fixture.
import {spawn,spawnSync} from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';

const root=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const tmp=await fs.mkdtemp(path.join(os.tmpdir(),'libra-browser-'));
const children=[];
let ws,diagnose=async()=>{};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function waitFor(fn,label,timeout=15000){
 const end=Date.now()+timeout;let error;
 while(Date.now()<end){try{const result=await fn();if(result)return result}catch(e){error=e}await sleep(100)}
 throw Error('Timed out: '+label+(error?' ('+error.message+')':''));
}
function launch(bin,args,opts={}){
 const p=spawn(bin,args,{...opts,stdio:['ignore','pipe','pipe']});children.push(p);
 let log='';p.stdout.on('data',x=>log+=x);p.stderr.on('data',x=>log+=x);p.on('error',e=>log+=e.message);
 p.log=()=>log;return p;
}
const chrome=process.env.CHROME_BIN||['google-chrome','chromium','chromium-browser'].find(x=>spawnSync('which',[x]).status===0);
assert(chrome,'A Chromium browser is required for the browser test');
try{
 const app=path.join(tmp,'app'),library=path.join(tmp,'library');
 await fs.cp(path.join(root,'app'),app,{recursive:true});
 await fs.mkdir(path.join(library,'Books'),{recursive:true});await fs.mkdir(path.join(library,'Courses'));
 const paragraph='<p>'+('A long test paragraph with selectable text and stable layout. '.repeat(24))+'</p>';
 const fb2='<FictionBook><description><title-info><book-title>Browser fixture</book-title></title-info></description><body><section><title><p>Chapter one</p></title><p><a href="#n">Read note</a></p>'+paragraph.repeat(18)+'</section><section id="n"><title><p>Chapter two</p></title><p>Second section.</p></section></body></FictionBook>';
 await fs.writeFile(path.join(library,'Books','long.fb2'),fb2);
 await fs.writeFile(path.join(library,'Books','sample.pdf'),'%PDF-1.4 fixture');
 const courseDir=path.join(library,'Courses','Fixture','Example course');await fs.mkdir(path.join(courseDir,'Lessons'),{recursive:true});await fs.writeFile(path.join(courseDir,'Lessons','Lesson 1.fb2'),fb2.replace('Second section.','Course-specific exercise.').replace('Chapter one','Course lesson heading').replace('Browser fixture','Course fixture'));await fs.writeFile(path.join(courseDir,'Guide.txt'),'Course fixture');
 await fs.mkdir(path.join(app,'pdfjs','build'),{recursive:true});await fs.mkdir(path.join(app,'pdfjs','web'));
 await fs.writeFile(path.join(app,'pdfjs','web','pdf_viewer.css'),'.textLayer{position:absolute}');
 await fs.writeFile(path.join(app,'pdfjs','build','pdf.worker.mjs'),'');
 await fs.writeFile(path.join(app,'pdfjs','build','pdf.mjs'),`
export const GlobalWorkerOptions={};
export class TextLayer{constructor(opts){this.container=opts.container}async render(){this.container.textContent='Selectable PDF fixture'}cancel(){}}
const page={userUnit:1,getViewport({scale}){return {width:600*scale,height:800*scale,convertToViewportRectangle:r=>r.map(x=>x*scale)}},getAnnotations:async()=>[{subtype:'Link',dest:[2,{name:'Fit'}],rect:[40,40,120,60]}],streamTextContent(){return {}},render({canvas}){const c=canvas.getContext('2d');c.fillStyle='white';c.fillRect(0,0,canvas.width,canvas.height);return {promise:Promise.resolve(),cancel(){}}}};
const contentsItem=(str,x,y,width)=>({str,transform:[1,0,0,11,x,y],width,hasEOL:true});
const doc={numPages:12,getPage:async n=>({...page,getTextContent:async()=>({items:n===2?[contentsItem('Contents',30,750,90),contentsItem('Opening remarks',30,700,110),contentsItem('II',540,700,10),contentsItem('Main topic',30,675,80),contentsItem('3',540,675,10)]:[{str:n===1?'Chapter 1 Introduction':n===7?'Chapter 2 Results':'Regular body line',transform:[1,0,0,n===1||n===7?20:11,20,700],width:200,hasEOL:true},{str:'This is a body sentence with enough text to establish the normal size.',transform:[1,0,0,11,20,650],width:400,hasEOL:true}]})}),getOutline:async()=>[],getPageLabels:async()=>null};
export function getDocument(){return {promise:Promise.resolve(doc)}}
`);
 const env={...process.env,PYTHONPATH:app,XDG_STATE_HOME:path.join(tmp,'state'),XDG_CONFIG_HOME:path.join(tmp,'config'),LIBRA_TEST_ROOT:library,LIBRA_TEST_PORT:path.join(tmp,'port')};
 const py=launch('python3',['-c',`import os,json,server
from pathlib import Path
from http.server import ThreadingHTTPServer
http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
port=http.server_address[1]
server.CONFIG.parent.mkdir(parents=True)
server.CONFIG.write_text(json.dumps({'base':os.environ['LIBRA_TEST_ROOT'],'port':port,'instance':'browser-fixture'}))
server.refresh()
# No actual model calls: deterministic provider fixture exercises reader transport.
def fake_ai(obj):
    if obj.get('action')=='start':
        assert obj['confirmed'] is True and obj['selected']==[2]
        return dict(job_id='fixture',status='running',phase='Codex fixture',seconds=0)
    assert obj['job_id']=='fixture'
    if obj['action']=='cancel':return dict(job_id='fixture',status='cancelled',phase='Остановлено',seconds=1)
    return dict(job_id='fixture',status='ready',phase='Черновик готов',seconds=1,entries=[dict(title='AI fixture heading',printed='3',level=0)],usage=dict(input_tokens=42,output_tokens=11))
server.AI_OUTLINES.request=fake_ai
Path(os.environ['LIBRA_TEST_PORT']).write_text(str(port))
http.serve_forever()`],{env,cwd:app});
 const port=await waitFor(async()=>Number(await fs.readFile(path.join(tmp,'port'),'utf8')),'fixture server');
 const url='http://127.0.0.1:'+port;
 const browser=launch(chrome,['--headless=new','--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--no-proxy-server','--remote-debugging-port=0','--user-data-dir='+path.join(tmp,'chrome'),'--window-size=1280,900','about:blank']);
 const debug=await waitFor(async()=>Number((await fs.readFile(path.join(tmp,'chrome','DevToolsActivePort'),'utf8')).split('\n')[0]),'Chromium startup',45000);
 const target=await waitFor(async()=>{const r=await fetch('http://127.0.0.1:'+debug+'/json/list');return (await r.json()).find(t=>t.type==='page')},'page target');
 ws=new WebSocket(target.webSocketDebuggerUrl);
 await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true})});
 let seq=0;const inflight=new Map(),errors=[],contexts=new Map(),networkIssues=[],requests=new Map();let shellAssertions=false;
 function noteNetwork(value){networkIssues.push(value);if(networkIssues.length>80)networkIssues.shift()}
 function localRequest(u){try{return new URL(u).hostname==='127.0.0.1'}catch{return false}}
 ws.addEventListener('message',e=>{
   const m=JSON.parse(e.data);if(m.id){const p=inflight.get(m.id);if(p){inflight.delete(m.id);m.error?p.reject(Error(m.error.message)):p.resolve(m.result)}}
   if(m.method==='Runtime.executionContextCreated'&&m.params.context.auxData?.isDefault)contexts.set(m.params.context.auxData.frameId,m.params.context.id);
   if(m.method==='Runtime.executionContextDestroyed')for(const [id,value] of contexts)if(value===m.params.executionContextId)contexts.delete(id);
   if(m.method==='Runtime.executionContextsCleared')contexts.clear();
   if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);
   if(m.method==='Network.requestWillBeSent'&&localRequest(m.params.request.url))requests.set(m.params.requestId,m.params.request.url);
   if(m.method==='Network.responseReceived'&&localRequest(m.params.response.url)&&m.params.response.status>=400&&!(
      m.params.response.status===404&&new URL(m.params.response.url).pathname.startsWith('/cover/')))
    noteNetwork({type:'http',status:m.params.response.status,url:m.params.response.url,resource:m.params.type});
   if(m.method==='Network.loadingFailed'&&requests.has(m.params.requestId)){
    noteNetwork({type:'failed',url:requests.get(m.params.requestId),error:m.params.errorText,canceled:!!m.params.canceled});requests.delete(m.params.requestId);
   }
   if(m.method==='Network.loadingFinished')requests.delete(m.params.requestId);
 });
 function cdp(method,params={}){return new Promise((resolve,reject)=>{const id=++seq;inflight.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}))})}
 await cdp('Runtime.enable');await cdp('Network.enable');await cdp('Page.enable');await cdp('Page.bringToFront');await cdp('Emulation.setFocusEmulationEnabled',{enabled:true});
 diagnose=async()=>{
  console.error('Browser diagnostic network failures:',JSON.stringify(networkIssues));
  console.error('Browser diagnostic exceptions:',JSON.stringify(errors));
  console.error('Browser diagnostic execution contexts:',JSON.stringify([...contexts]));
  try{
   const frames=await Promise.race([cdp('Page.getFrameTree'),sleep(3000).then(()=>null)]);
   console.error('Browser diagnostic frames:',JSON.stringify(frames));
   const snapshot=await Promise.race([cdp('Runtime.evaluate',{returnByValue:true,expression:`(()=>{
     function storage(key,store){try{return JSON.parse(store.getItem(key))}catch{return null}}
     return {url:location.href,ready:document.readyState,workspaceStatus:document.getElementById('workspaceStatus')?.textContent,
     tabs:[...document.querySelectorAll('#workspaceTabs [role=tab]')].map(t=>({selected:t.getAttribute('aria-selected'),title:t.textContent})),
     frames:[...document.querySelectorAll('#workspacePanes iframe')].map(f=>{try{const d=f.contentDocument,w=f.contentWindow;return {src:f.src,url:w.location.href,hidden:f.hidden,ready:d?.readyState,text:!!d?.querySelector('#text p'),canvas:!!d?.querySelector('.pdf-page canvas'),error:d?.body?.innerText?.slice(0,200)}}catch(e){return {src:f.src,hidden:f.hidden,error:e.message}}}),
     session:storage('libra-reader-session-v1',sessionStorage),persistent:storage('libra-reader-session-persistent-v1',localStorage)}
   })()`}),sleep(3000).then(()=>null)]);
   console.error('Browser diagnostic DOM:',JSON.stringify(snapshot?.result?.value??snapshot?.exceptionDetails??null));
  }catch(e){console.error('Browser diagnostic unavailable:',e.message)}
 };
 async function evaluate(expression){
   const tree=(await cdp('Page.getFrameTree')).frameTree;
   let contextId;
   if(!shellAssertions&&/^\/(?:reader|ebook)$/.test(new URL(tree.frame.url).pathname)){
    const child=tree.childFrames?.find(f=>new URL(f.frame.url).searchParams.get('workspace')==='1');
    if(!child||!contexts.has(child.frame.id))throw Error('Reader frame not ready');
    contextId=contexts.get(child.frame.id);
   }
   const r=await cdp('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true,...(contextId===undefined?{}:{contextId})});
   if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);
   return r.result.value;
 }
 async function go(route){await cdp('Page.navigate',{url:url+route})}
 async function expect(expr,label){return waitFor(()=>evaluate(expr),label)}
 async function checkPalette(reader=false){
  const report=await evaluate(`(()=>{
   const root=document.documentElement,old=root.getAttribute('data-theme'),probe=document.createElement('span'),report=[];
   probe.style.cssText='position:fixed;left:-10000px;top:0';document.body.append(probe);
   function lum(value){const m=value.match(/\\d+(?:\\.\\d+)?/g);if(!m||m.length!==3)throw Error('Non-opaque palette color: '+value);return m.map(Number).map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0)}
   function ratio(fg,bg){probe.style.color='var('+fg+')';probe.style.backgroundColor='var('+bg+')';const style=getComputedStyle(probe),a=lum(style.color),b=lum(style.backgroundColor);return (Math.max(a,b)+.05)/(Math.min(a,b)+.05)}
   try{for(const theme of ['white','light','dark','black']){
    root.dataset.theme=theme;
    const brand=document.querySelector('.brand strong');if(!brand||brand.textContent.trim()!=='Либра.'||getComputedStyle(brand).fontStyle!=='normal'||getComputedStyle(brand,'::after').fontStyle!=='normal')throw Error('Wordmark must be upright in '+theme);
    for(const bg of ${JSON.stringify(reader?['--bg','--panel','--hover']:['--bg','--panel','--hover','--active'])})
     for(const fg of ${JSON.stringify(reader?['--fg','--sub','--accent','--green','--ui-focus']:['--text','--muted','--accent','--green','--ui-focus'])})
      report.push({theme,fg,bg,ratio:ratio(fg,bg)})
   }}finally{if(old===null)root.removeAttribute('data-theme');else root.setAttribute('data-theme',old);probe.remove()}
   return report
  })()`);
  assert.equal(report.length,reader?60:80,'all theme/token pairs checked');
  for(const entry of report)assert(entry.ratio>=(entry.fg==='--ui-focus'?3:4.5),JSON.stringify(entry));
  console.log((reader?'Reader':'Catalog')+' palette: '+report.length+' pairs; min '+Math.min(...report.map(x=>x.ratio)).toFixed(2));
 }
 async function click(id){await evaluate("document.getElementById("+JSON.stringify(id)+").click()")}
 async function show(){await evaluate(`(()=>{const s=document.getElementById('stage');s.dispatchEvent(new PointerEvent('pointerdown',{clientX:400,clientY:300}));s.dispatchEvent(new MouseEvent('click',{button:0,clientX:400,clientY:300,bubbles:true}));return true})()`)}
 async function state(route){return (await fetch(url+route)).json()}
 const ebookState='/ebook/state?path=Books%2Flong.fb2',pdfState='/reader/state?path=Books%2Fsample.pdf';
 await go('/');
 await expect("document.querySelector('#nav button')!==null",'library initialized');
  await expect("[...document.querySelectorAll('#nav button')].map(b=>b.getAttribute('aria-label')).join('|')==='Главная|Библиотека|Блокнот|Обучение'","four main sections");
 // Dashboard and heading share a centered reading-width column in both sidebar states.
 const centered="(()=>{const s=document.querySelector('.sidebar').getBoundingClientRect(),sh=document.querySelector('.shell').getBoundingClientRect(),d=document.querySelector('.dashboard').getBoundingClientRect(),h=document.querySelector('.top').getBoundingClientRect();return Math.abs((d.left+d.right)/2-(s.right+sh.right)/2)<1 && Math.abs(h.left-d.left)<1 && Math.abs(h.right-d.right)<1})()";
 await expect(centered,'expanded dashboard centered');
 // Capture and sample the CSS transition synchronously rather than waiting
 // for animation frames that a busy CI runner may deliver after it ends.
 const motion=await evaluate(`(()=>{const shell=document.querySelector('.shell'),side=document.querySelector('.sidebar'),before=side.getBoundingClientRect().width;document.getElementById('menu').click();getComputedStyle(shell).gridTemplateColumns;const animation=shell.getAnimations().find(a=>a.transitionProperty==='grid-template-columns');if(!animation)return {before,width:side.getBoundingClientRect().width,transition:false};try{animation.pause();animation.currentTime=animation.effect.getTiming().duration/2;return {before,width:side.getBoundingClientRect().width,transition:true}}finally{animation.finish()}})()`);
 assert(motion.transition,'sidebar width transition is running');
 assert(motion.width>48&&motion.width<motion.before,'intermediate sidebar width');
 await expect("document.querySelector('.shell').classList.contains('sidebar-hidden') && Math.abs(document.querySelector('.sidebar').getBoundingClientRect().width-48)<.1",'collapsed sidebar');
 await expect(centered,'collapsed dashboard centered');
 await click('menu');
 await expect("!document.querySelector('.shell').classList.contains('sidebar-hidden') && Math.abs(document.querySelector('.sidebar').getBoundingClientRect().width-208)<.1",'reopened sidebar');
 await expect(centered,'reopened dashboard centered');
 await click('menu');
 await expect("document.querySelector('.shell').classList.contains('sidebar-hidden') && Math.abs(document.querySelector('.sidebar').getBoundingClientRect().width-48)<.1",'collapse again');
 // Narrow screens use an animated overlay instead of squeezing the workspace.
 await cdp('Emulation.setDeviceMetricsOverride',{width:600,height:850,deviceScaleFactor:1,mobile:false});
 await expect("innerWidth===600 && getComputedStyle(document.querySelector('.sidebar')).position==='fixed'",'mobile layout');
 const mobileLeft=await evaluate("document.querySelector('.workspace').getBoundingClientRect().left");
 await click('menu');
 await expect("document.querySelector('.sidebar').classList.contains('open') && Math.abs(document.querySelector('.sidebar').getBoundingClientRect().width-208)<.1",'mobile overlay opened');
 assert.equal(await evaluate("document.querySelector('.workspace').getBoundingClientRect().left"),mobileLeft,'mobile content stays put');
 await click('menu');
 await expect("!document.querySelector('.sidebar').classList.contains('open') && Math.abs(document.querySelector('.sidebar').getBoundingClientRect().width-48)<.1",'mobile overlay closed');
 await cdp('Emulation.clearDeviceMetricsOverride');
 await expect("innerWidth>850 && getComputedStyle(document.querySelector('.sidebar')).position==='sticky'",'desktop restored');
 await expect(centered,'restored dashboard centered');
 await checkPalette();
 await cdp('Emulation.setEmulatedMedia',{features:[{name:'forced-colors',value:'active'},{name:'prefers-reduced-motion',value:'reduce'}]});
 await expect("matchMedia('(forced-colors: active)').matches && matchMedia('(prefers-reduced-motion: reduce)').matches && getComputedStyle(document.querySelector('.shell')).transitionDuration==='0s'","system accessibility preferences");
 await evaluate("document.getElementById('globalSearchBtn').click()");
 await expect("document.activeElement.id==='globalSearchQuery' && getComputedStyle(document.activeElement).outlineStyle==='solid' && parseFloat(getComputedStyle(document.activeElement).outlineWidth)>=2","search input visible focus in forced colors");
 await evaluate("document.getElementById('globalSearchClose').click()");
 await cdp('Emulation.setEmulatedMedia',{features:[]});
 await expect("!matchMedia('(forced-colors: active)').matches","normal colors restored");
 const rect=await evaluate("(()=>{const r=document.getElementById('themeTop').getBoundingClientRect();return [r.width,r.height]})()");
 assert.equal(rect[0],rect[1],'collapsed buttons must be square');
 await evaluate("document.querySelector('#nav button[aria-label=\"Библиотека\"]').click()");
  await evaluate("document.getElementById('gridBtn').click()");
 await evaluate("(()=>{const q=document.getElementById('q');q.value='long';q.dispatchEvent(new Event('input',{bubbles:true}))})()");
  await expect("document.getElementById('items').classList.contains('gridview') && document.getElementById('gridBtn').getAttribute('aria-pressed')==='true' && document.querySelector('#items a.name')","search preserves shelf view");
  await evaluate("document.getElementById('tableBtn').click()");
  await expect("document.getElementById('items').classList.contains('tableview')","search preserves table view");
  await expect("document.querySelector('#items[role=table][aria-colcount=\"5\"] [role=row] [role=columnheader][aria-colindex=\"5\"]')?.getAttribute('aria-label')==='Действия' && document.querySelector('#items .tablerow[role=row] [role=rowheader][aria-colindex=\"1\"] a.name')","catalog table exposes row and column semantics");
  await evaluate("document.getElementById('listBtn').click()");
  await expect("document.getElementById('items').classList.contains('tree') && document.querySelector('#items a.name')","search expands tree without replacing view");
  await evaluate("document.getElementById('favoriteFilter').click()");
  await expect("document.getElementById('favoriteFilter').getAttribute('aria-pressed')==='true' && document.querySelector('#items .empty')","independent favorites filter");
  await evaluate("document.getElementById('favoriteFilter').click()");
  await expect("document.querySelector('#items a.name')","favorite filter reverses without losing query");
  await expect("!document.getElementById('items').hasAttribute('role')","non-table catalog resets semantics");
  await evaluate("(()=>{const b=document.querySelector('#nav [data-section=all]');b.focus();render()})()");
  await expect("document.activeElement===document.querySelector('#nav [data-section=all]')","library navigation keeps focus across render");
  await expect("getComputedStyle(document.documentElement).getPropertyValue('--ui-control-radius').trim()==='6px'","shared design tokens loaded in catalog");
 await expect("document.querySelector('#items a.name')!==null",'book card');
 await evaluate("document.querySelector('#items a.name').click()");
 await expect("location.pathname==='/ebook' && document.querySelector('#text p')!==null",'direct FB2 reading');
 await show();
 await expect("!document.getElementById('toolbar').classList.contains('off')",'reader controls');
 await expect("!document.getElementById('readerNav').hidden && getComputedStyle(document.getElementById('progress')).visibility==='hidden'",'expanded reading navigation');
 await expect("document.body.dataset.readingTime==='paused'",'ebook reading paused in menu');
 await click('readingStats');
 await expect("document.querySelector('.reading-stats-metrics') && document.querySelectorAll('.reading-stats-day').length===7",'ebook statistics panel');
 await evaluate("document.querySelector('.reading-stats-period [data-days=\"28\"]').click()");
 await expect("document.querySelectorAll('.reading-stats-day').length===28",'28-day history');
 await click('close');
 await show();
 await expect("document.hasFocus() && document.visibilityState==='visible'",'headless reader focused');
 await expect("document.getElementById('readerNav').hidden && document.body.dataset.readingTime==='reading'",'ebook time resumes in text');
 await show();
 const geometry=await evaluate("(()=>{const b=document.getElementById('next'),r=b.getBoundingClientRect(),s=b.querySelector('svg').getBoundingClientRect();return [r.width,r.height,(r.left+r.right-s.left-s.right)/2,(r.top+r.bottom-s.top-s.bottom)/2]})()");
 assert.equal(geometry[0],geometry[1]);assert(Math.abs(geometry[2])<.6&&Math.abs(geometry[3])<.6,'centered square edge button');
 await click('appearanceBtn');
 await evaluate("[...document.querySelectorAll('#panelBody button')].find(x=>x.textContent==='Слева').click()");
 await expect("document.documentElement.dataset.panelSide==='left' && Math.abs(document.getElementById('panel').getBoundingClientRect().left-18)<1",'ebook panel on left');
 await click('close');
 await click('searchBtn');
 await expect("document.querySelector('#panelBody .inline-find button')!==null",'integrated ebook search');
 await evaluate("(()=>{const f=document.querySelector('#panelBody .inline-find');f.querySelector('input').value='Second section.';f.requestSubmit()})()");
 await expect("[...document.querySelectorAll('#panelBody .result')].some(x=>x.textContent.includes('Chapter two'))",'ebook search submission');
 await click('close');
 await show();
 await expect("document.getElementById('readerNav').hidden && getComputedStyle(document.getElementById('progress')).visibility==='visible'",'minimal reading navigation');
 await show();
 await click('larger');
 await expect("getComputedStyle(document.getElementById('text')).fontSize==='22px'",'direct font size');
 await click('fontReset');
 await expect("getComputedStyle(document.getElementById('text')).fontSize==='20px'",'font reset');
 const before=await evaluate("parseFloat(document.getElementById('fill').style.width)");
 await evaluate("document.getElementById('stage').scrollTop=800");
 await expect("parseFloat(document.getElementById('fill').style.width)>"+before,'continuous progress');
 await click('markBtn');
 await expect("document.getElementById('markBtn').getAttribute('aria-pressed')==='true'",'bookmark');
 await waitFor(async()=>{const b=await state(ebookState);return b.bookmarks.length===1&&b.position.offset>0},'persisted reflow position');
 await evaluate("document.getElementById('stage').scrollTop=1600");
 await expect("document.getElementById('markBtn').getAttribute('aria-pressed')==='false'",'new location in same chapter');
 await click('markBtn');
 await waitFor(async()=> (await state(ebookState)).bookmarks.length===2,'two bookmarks in one chapter');
 await click('markBtn');
 await expect("!document.querySelector('.annotation-delete-notice').hidden && document.querySelector('.annotation-delete-notice').textContent.includes('Закладка')","toolbar bookmark removal offers undo");
 await evaluate("document.querySelector('.annotation-delete-notice button').click()");
 assert.equal((await state(ebookState)).bookmarks.length,2,'toolbar cancellation preserves bookmarks');
 await evaluate("document.querySelector('#text a').dispatchEvent(new MouseEvent('click',{bubbles:true,shiftKey:true}))");
 await expect("document.querySelector('.reader-preview-dialog[open]')?.textContent.includes('Second section.') && document.getElementById('text').dataset.annotationUnit==='0'",'footnote preview does not move book');
 await evaluate("[...document.querySelectorAll('.reader-preview-dialog button')].find(x=>x.textContent==='Закрыть').click()");
 await expect("!document.querySelector('.reader-preview-dialog[open]')",'footnote preview closed');
 await evaluate("document.querySelector('#text a').click()");
 await expect("document.getElementById('text').textContent.includes('Second section.') && !document.querySelector('.book-return-link').hidden && !document.querySelector('.book-return-link').disabled",'internal FB2 footnote');
 await evaluate("document.querySelector('.book-return-link').click()");
 await expect("document.getElementById('text').dataset.annotationUnit==='0' && !document.querySelector('.book-forward-link').hidden && !document.querySelector('.book-forward-link').disabled",'return from footnote');
 await evaluate("document.querySelector('.book-forward-link').click()");
 await expect("document.getElementById('text').dataset.annotationUnit==='1' && !document.querySelector('.book-return-link').disabled",'forward to footnote');
 await evaluate("document.querySelector('.book-return-link').click()");
 await expect("document.getElementById('text').dataset.annotationUnit==='0' && !document.querySelector('.book-forward-link').disabled",'return again');
 await evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))");
 // Select a real FB2 text range, save a quote, then verify the same anchor after reflow.
 await expect("document.body.dataset.annotationsReady==='true' && CSS.highlights.has('libra-quote-yellow')",'annotation loaded');
 await evaluate(`(()=>{const n=document.querySelector('#text p').firstChild;const r=new Range();r.setStart(n,0);r.setEnd(n,Math.min(12,n.length));const s=getSelection();s.removeAllRanges();s.addRange(r);document.getElementById('stage').dispatchEvent(new PointerEvent('pointerup',{button:0,bubbles:true}));})()`);
 await expect("!document.querySelector('.annotation-menu').hidden",'selection menu');
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'F2',bubbles:true}))");
  await expect("document.activeElement===document.querySelector('.annotation-menu button')","F2 enters annotation actions");
  await evaluate("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}))");
  await expect("document.activeElement.matches('.annotation-menu [data-color=yellow]')","keyboard moves among annotation actions");
  await evaluate("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Home',bubbles:true}))");
  await expect("document.activeElement.textContent==='Цитата'","Home returns to quote action");
  await evaluate("document.getElementById('stage').dispatchEvent(new Event('scroll'));document.getElementById('stage').dispatchEvent(new PointerEvent('pointerup',{button:0,bubbles:true}));new Promise(r=>setTimeout(r,20))");
  await expect("!document.querySelector('.annotation-menu').hidden && document.activeElement.textContent==='Цитата'","delayed scroll and selection callbacks preserve focused quote action");
  await expect("document.querySelector('.annotation-menu button')===document.activeElement","focused quote button remains the active action before commit");
 await evaluate("[...document.querySelectorAll('.annotation-menu button')].find(x=>x.textContent==='Цитата').click()");
 const annotationState='/annotations/state?path=Books%2Flong.fb2';
 await waitFor(async()=> (await state(annotationState)).annotations.length===1,'quote persisted');
 await expect("CSS.highlights.get('libra-quote-yellow').size===1",'quote highlighted');
 await click('larger');
 await expect("CSS.highlights.get('libra-quote-yellow').size===1",'quote retained after reflow');
 await click('fontReset');
 await click('marksBtn');
 await expect("document.querySelector('.notebook-tabs')!==null",'unified notebook');
 await evaluate("[...document.querySelectorAll('.notebook-card button')].find(x=>x.textContent==='Изменить').click()");
 await expect("document.querySelector('.annotation-editor[open]')!==null",'note editor');
 await evaluate("document.querySelector('.annotation-editor textarea').value='Test note'");
 await evaluate("document.querySelector('.annotation-editor [data-color=mint]').click()");
 await evaluate("document.querySelector('.annotation-editor .annotation-close').click()");
 await waitFor(async()=> (await state(annotationState)).annotations[0]?.note==='Test note','note autosaved');
 await expect("CSS.highlights.get('libra-note-mint').size===1",'note underline registered');
 await evaluate("[...document.querySelectorAll('.notebook-tabs button')].find(b=>b.textContent.startsWith('Заметки')).click()");
 await expect("document.querySelector('.notebook-card')?.textContent.includes('Test note')",'note visible for deletion');
 await evaluate("[...document.querySelectorAll('.notebook-card button')].find(b=>b.textContent==='Удалить').click()");
 await expect("!document.querySelector('.annotation-delete-notice').hidden && document.activeElement.textContent==='Отменить'",'staged deletion offers focused undo');
 assert.equal((await state(annotationState)).annotations[0].note,'Test note','staged deletion leaves stored annotation intact');
 await evaluate("document.querySelector('.annotation-delete-notice button').click()");
 await expect("document.querySelector('.annotation-delete-notice').hidden && document.querySelector('.notebook-card')?.textContent.includes('Test note')",'undo returns unchanged annotation');
 assert.equal((await state(annotationState)).annotations[0].note,'Test note','cancel preserves persisted note');
 await evaluate("[...document.querySelectorAll('.notebook-tabs button')].find(b=>b.textContent.startsWith('Закладки')).click()");
 await expect("document.querySelectorAll('.notebook-card[data-mark-key]').length===2","bookmark cards are available for undo");
 await evaluate("[...document.querySelectorAll('.notebook-card button')].find(b=>b.textContent==='Удалить').click()");
 await expect("!document.querySelector('.annotation-delete-notice').hidden && document.activeElement.textContent==='Отменить' && document.querySelector('.annotation-delete-notice').textContent.includes('Закладка')","bookmark deletion is staged");
 assert.equal((await state(ebookState)).bookmarks.length,2,'staging does not delete bookmarks');
 await evaluate("document.querySelector('.annotation-delete-notice button').click()");
 await expect("document.querySelector('.annotation-delete-notice').hidden && document.querySelectorAll('.notebook-card[data-mark-key]').length===2","undo restores bookmark card controls");
 assert.equal((await state(ebookState)).bookmarks.length,2,'cancel preserves stored bookmarks');
 await click('close');
 await click('appearanceBtn');
 await evaluate("[...document.querySelectorAll('#panelBody button')].find(x=>x.textContent==='Белая').click()");
 await expect("document.documentElement.dataset.theme==='white'",'theme switch');
 await checkPalette(true);
 await click('close');
 await click('tocBtn');
 await evaluate("[...document.querySelectorAll('#panelBody button')].find(x=>x.textContent==='Chapter two').click()");
 await expect("document.getElementById('text').textContent.includes('Second section.')",'chapter navigation');
 await waitFor(async()=> (await state(ebookState)).position.chapter===1,'chapter saved');
 await click('library');
 await expect("location.pathname==='/' && document.getElementById('nav').childElementCount>0",'return to library');
 await go('/ebook?path=Books%2Flong.fb2');
 await expect("document.getElementById('text').textContent.includes('Second section.')",'ebook reopened at saved chapter');
 await show();
 await click('marksBtn');
 await expect("document.querySelector('.notebook-card')?.textContent.includes('Test note')",'note retained after reopening');
 await evaluate("document.querySelector('.notebook-open.annotation-quote').click()");
 await expect("document.getElementById('text').dataset.annotationUnit==='0' && CSS.highlights.get('libra-note-mint')?.size===1",'notebook jump restores exact text range');
 await expect("[...CSS.highlights.get('libra-note-mint')][0].toString()==='Chapter one'",'exact note quote after jump');
 await waitFor(async()=> (await state(ebookState)).position.chapter===0,'jump saved');
 await click('library');
 await expect("location.pathname==='/' && document.getElementById('nav').childElementCount>0",'return after annotation jump');
 await go('/reader?path=Books%2Fsample.pdf');
 await expect("document.querySelector('.pdf-page canvas')!==null && !document.getElementById('zoomPlus').disabled",'PDF fixture');
 await evaluate("(()=>{const root=document.querySelector('.textLayer');root.style.fontSize='16px';return import('/reader-extras.mjs').then(m=>{const old=root.textContent;root.replaceChildren(document.createTextNode('Selectable '),Object.assign(document.createElement('span'),{textContent:'PDF fixture'}));const found=m.revealSearchHit(root,'selectable PDF fixture',document.getElementById('stage'));const hit=[...CSS.highlights.get('libra-search-hit')||[]][0]?.toString();m.clearSearchHit();root.textContent=old;root.style.removeProperty('font-size');if(!found||hit!=='Selectable PDF fixture')throw Error('PDF range mapping failed')})})()");
 await checkPalette(true);
 await click('chapter');
 await expect("[...document.querySelectorAll('#toc button')].some(b=>b.textContent==='Сгенерировать оглавление')",'generate outline action');
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Сгенерировать оглавление').click()");
 await expect("document.querySelector('input[name=outline-mode]').checked && document.querySelectorAll('input[name=outline-mode]').length===2",'local outline default');
 await evaluate("(()=>{window.__aiCalls=[];window.__ocrCalls=[];const original=window.fetch;window.fetch=(url,options)=>{if(url==='/api/outline-ai')window.__aiCalls.push(JSON.parse(options.body));if(url==='/api/ocr-page')window.__ocrCalls.push(JSON.parse(options.body));return original(url,options)}})()");
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Найти оглавление').click()");
 await expect("document.querySelector('[aria-label=\"Выбрать страницу 2\"]')?.checked && window.__aiCalls.length===0 && window.__ocrCalls.length===0",'local contents finder without AI or OCR');
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Использовать выбранные страницы').click()");
 await expect("document.querySelector('[aria-label=\"Страницы оглавления PDF\"]').value==='2'",'candidate selection fills physical range');
 await evaluate("document.querySelectorAll('input[name=outline-mode]')[1].click()");
 await expect("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Запустить Codex').disabled && window.__aiCalls.length===0",'AI consent required');
 await evaluate("[...document.querySelectorAll('#toc label')].find(l=>l.textContent.includes('Разрешаю отправку')).querySelector('input').click()");
 await expect("![...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Запустить Codex').disabled && window.__aiCalls.length===0",'checkbox alone does not start AI');
 await evaluate("(()=>{const range=document.querySelector('[aria-label=\"Страницы оглавления PDF\"]');range.value='2, 3';range.dispatchEvent(new Event('input'))})()");
 await expect("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Запустить Codex').disabled",'editing selection revokes consent');
 await evaluate("(()=>{const range=document.querySelector('[aria-label=\"Страницы оглавления PDF\"]');range.value='2';range.dispatchEvent(new Event('input'))})()");
 await evaluate("[...document.querySelectorAll('#toc label')].find(l=>l.textContent.includes('Разрешаю отправку')).querySelector('input').click();[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Запустить Codex').click()");
 await expect("document.querySelector('[aria-label=\"Номер этой страницы PDF\"]')!==null && document.getElementById('toc').textContent.includes('токены: вход 42')",'AI draft mapping and usage (mocked provider)');
 await expect("window.__aiCalls.filter(r=>r.action==='start').length===1 && window.__aiCalls[0].confirmed===true",'one explicit start');
 await expect("!document.querySelector('[aria-label=\"Номер на странице книги (римский)\"]')",'roman inputs hidden for Arabic-only TOC');
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Номера книги и PDF совпадают').click()");
 await expect("document.querySelector('[aria-label=\"Номер на странице книги\"]').value==='1' && document.querySelector('[aria-label=\"Номер этой страницы PDF\"]').value==='1'",'explicit identity mapping');
 await evaluate("document.querySelector('[aria-label=\"Номер на странице книги\"]').value='3';document.querySelector('[aria-label=\"Номер этой страницы PDF\"]').value='6';[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Проверить разделы').click()");
 await expect("document.querySelector('.generated-outline-row input').value==='AI fixture heading' && document.querySelector('.generated-outline-row').children[1].value==='6'",'AI draft editable');
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Отмена').click()");
 await expect("[...document.querySelectorAll('#toc button')].some(b=>b.textContent==='Продолжить черновик')",'cancel keeps draft');
 await expect("document.querySelector('.outline-draft-status')?.textContent==='Черновик сохранён на устройстве'",'draft persisted');
 await go('/reader?path=Books%2Fsample.pdf');
 await expect("document.querySelector('.pdf-page canvas')!==null",'PDF reopen with draft');
 await click('chapter');
 await expect("[...document.querySelectorAll('#toc button')].some(b=>b.textContent==='Продолжить черновик')",'draft restored after reload');
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Продолжить черновик').click()");
 await expect("document.querySelector('.generated-outline-row input')?.value==='AI fixture heading' && document.querySelector('.generated-outline-row').children[1].value==='6'",'saved AI draft restored without model');
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Отмена').click()");
 await expect("document.querySelector('.outline-draft-status')?.textContent==='Черновик сохранён на устройстве'",'draft stable');
 await evaluate("window.confirm=()=>true;[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Удалить черновик').click()");
 await expect("[...document.querySelectorAll('#toc button')].some(b=>b.textContent==='Сгенерировать оглавление')",'explicit discard restores generation');
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Сгенерировать оглавление').click()");
 await expect("document.querySelector('input[name=outline-mode]').checked",'new task defaults to local');

 await evaluate("(()=>{const s=document.querySelector('[aria-label=\"Способ генерации\"]');s.value='auto';s.dispatchEvent(new Event('change'))})()");
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Распознать и проверить').click()");
 await expect("document.querySelectorAll('.generated-outline-row').length===2",'outline preview before saving');
 await evaluate("(()=>{const row=document.querySelector('.generated-outline-row');row.children[1].value='2';row.children[1].dispatchEvent(new Event('input',{bubbles:true}));window.__verifyCalls=[];const original=window.fetch;window.fetch=(url,options)=>{if(url==='/api/outline-ai'||url==='/api/ocr-page')window.__verifyCalls.push(url);return original(url,options)}})()");
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Проверить переходы').click()");
 await expect("document.querySelector('.generated-outline-row').dataset.destinationCheck==='near' && document.querySelectorAll('.generated-outline-row')[1].dataset.destinationCheck==='match' && [...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Проверить заново')?.disabled===false",'local destination verification');
 await expect("document.querySelector('.generated-outline-row').children[1].value==='2' && window.__verifyCalls.length===0",'verification never changes draft automatically or calls provider');
 await evaluate("document.querySelector('.destination-use').click()");
 await expect("document.querySelector('.generated-outline-row').children[1].value==='1' && !document.querySelector('.generated-outline-row').dataset.destinationCheck",'explicit nearby correction invalidates result');
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Сохранить').click()");
 await expect("document.querySelectorAll('#toc .toc-link').length===2",'generated PDF outline');
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Редактировать').click()");
 await evaluate("document.querySelector('.generated-outline-row input').value='Edited chapter';[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Сохранить').click()");
 await expect("document.querySelector('#toc .toc-label')?.textContent==='Edited chapter'",'editable generated outline');
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Сгенерировать заново').click()");
 await evaluate("document.querySelector('[aria-label=\"Страницы оглавления PDF\"]').value='2';[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Распознать и проверить').click()");
 await expect("document.querySelector('[aria-label=\"Номер этой страницы PDF\"]')!==null",'printed contents page mapping');
 await expect("document.querySelector('[aria-label=\"Номер на странице книги (римский)\"]')!==null",'Roman fields shown for mixed TOC');
 await evaluate("document.querySelector('[aria-label=\"Номер на странице книги\"]').value='3';document.querySelector('[aria-label=\"Номер этой страницы PDF\"]').value='6';document.querySelector('[aria-label=\"Номер на странице книги (римский)\"]').value='II';document.querySelector('[aria-label=\"Номер этой страницы PDF (римский)\"]').value='2';[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Проверить разделы').click()");
 await expect("[...document.querySelectorAll('.generated-outline-row')].map(r=>r.children[1].value).join(',')==='2,6'",'roman and arabic mapping');
 await evaluate("[...document.querySelectorAll('#toc button')].find(b=>b.textContent==='Сохранить').click()");
 await expect("[...document.querySelectorAll('#toc .toc-number')].map(e=>e.textContent).join(',')==='II,3'",'printed numbers preserved');
 await click('closeOutline');
 await expect("document.body.dataset.readingTime==='paused'",'PDF menu paused');
 await click('readingStats');
 await expect("document.querySelector('.reading-stats-metrics') && document.querySelectorAll('.reading-stats-day').length===7",'PDF statistics panel');
 await show();
 await expect("document.body.dataset.readingTime==='reading'",'PDF reading resumes when controls hidden');
 await expect("document.body.dataset.annotationsReady==='true' && CSS.highlights.has('libra-quote-yellow')",'PDF annotation loaded');
 await evaluate(`(()=>{const n=document.querySelector('.textLayer').firstChild;const r=new Range();r.setStart(n,0);r.setEnd(n,10);const s=getSelection();s.removeAllRanges();s.addRange(r);document.getElementById('stage').dispatchEvent(new PointerEvent('pointerup',{button:0,bubbles:true}));})()`);
 await expect("!document.querySelector('.annotation-menu').hidden",'PDF selection menu');
 await evaluate("[...document.querySelectorAll('.annotation-menu button')].find(x=>x.textContent==='Цитата').click()");
 await waitFor(async()=> (await state('/annotations/state?path=Books%2Fsample.pdf')).annotations.length===1,'PDF quote persisted');
 await expect("CSS.highlights.get('libra-quote-yellow').size===1",'PDF quote highlighted');
 await click('zoomPlus');
 await expect("document.getElementById('zoomFit').textContent.endsWith('%')",'direct PDF zoom');
 await waitFor(async()=> /^\d+$/.test((await state(pdfState)).zoom),'PDF zoom persisted');
 await expect("CSS.highlights.get('libra-quote-yellow').size===1",'PDF quote restored after zoom');
 await click('appearance');
 await evaluate("[...document.querySelectorAll('#popup button')].find(x=>x.textContent==='Разворот').click()");
 await expect("document.querySelectorAll('#sheet .textLayer').length===2",'spread ready');
 await evaluate("document.querySelector('#popup .pophead button').click()");
 await evaluate("(()=>{const roots=document.querySelectorAll('#sheet .textLayer'),a=roots[0].firstChild,b=roots[1].firstChild,r=new Range();r.setStart(a,14);r.setEnd(b,10);const s=getSelection();s.removeAllRanges();s.addRange(r);document.getElementById('stage').dispatchEvent(new PointerEvent('pointerup',{button:0,bubbles:true}))})()");
 await expect("!document.querySelector('.annotation-menu').hidden",'cross-page selection');
 await evaluate("document.querySelector('.annotation-menu [data-color=coral]').click()");
 await waitFor(async()=> (await state('/annotations/state?path=Books%2Fsample.pdf')).annotations.some(a=>a.segments?.length===2),'one cross-page annotation saved');
 await expect("CSS.highlights.get('libra-quote-coral').size===2",'both pages highlighted');
 await click('appearance');
 await evaluate("[...document.querySelectorAll('#popup button')].find(x=>x.textContent==='Страница').click()");
 await expect("document.querySelectorAll('#sheet .textLayer').length===1",'single page restored');
 await evaluate("document.querySelector('#popup .pophead button').click()");
 await click('zoomMinus');
 await expect("document.getElementById('zoomFit').textContent.endsWith('%')",'PDF zoom down');
 await click('zoomFit');
 await expect("document.getElementById('zoomFit').textContent==='Вся'",'fit page reset');
 await waitFor(async()=> (await state(pdfState)).zoom==='page','fit page persisted');
 await expect("document.documentElement.dataset.panelSide==='left'",'shared reader panel side persisted');
 await click('find');
 await expect("!document.getElementById('outline').hidden && Math.abs(document.getElementById('outline').getBoundingClientRect().left-18)<1 && document.querySelector('#searchForm.inline-find button')!==null",'PDF search on preferred side');
 await click('closeOutline');
 await click('appearance');
 await evaluate("[...document.querySelectorAll('#popup button')].find(x=>x.textContent==='Справа').click()");
 await expect("document.documentElement.dataset.panelSide==='right' && Math.abs(innerWidth-document.getElementById('popup').getBoundingClientRect().right-18)<1",'PDF panel switched right');
 await evaluate("document.querySelector('#popup .pophead button').click()");
 await evaluate("(()=>{const x=document.getElementById('menuProgress');x.value='7';x.dispatchEvent(new Event('input',{bubbles:true}));x.dispatchEvent(new Event('change',{bubbles:true}))})()");
 await waitFor(async()=> (await state(pdfState)).page===7,'expanded slider seeks and persists PDF page');
 await expect("document.getElementById('menuPosition').textContent==='7 из 12 стр.'",'expanded page position');
 await evaluate("document.querySelector('#sheet .pdf-internal-link').dispatchEvent(new MouseEvent('click',{bubbles:true,shiftKey:true}))");
 await expect("document.querySelector('.reader-preview-dialog[open] canvas')!==null",'PDF destination preview');
 assert.equal((await state(pdfState)).page,7,'preview must not move PDF');
 await evaluate("[...document.querySelectorAll('.reader-preview-dialog button')].find(x=>x.textContent==='Закрыть').click()");
 await evaluate("document.querySelector('#sheet .pdf-internal-link').click()");
 await waitFor(async()=> (await state(pdfState)).page===3,'PDF internal destination');
 await expect("!document.querySelector('.book-return-link').hidden && !document.querySelector('.book-return-link').disabled",'PDF return ready');
 await evaluate("document.querySelector('.book-return-link').click()");
 await waitFor(async()=> (await state(pdfState)).page===7,'return from PDF internal link');
 await expect("!document.querySelector('.book-forward-link').hidden && !document.querySelector('.book-forward-link').disabled",'PDF history forward available');
 await evaluate("document.querySelector('.book-forward-link').click()");
 await waitFor(async()=> (await state(pdfState)).page===3,'PDF forward history');
 await expect("!document.querySelector('.book-return-link').disabled",'PDF history ready');
 await evaluate("document.querySelector('.book-return-link').click()");
 await waitFor(async()=> (await state(pdfState)).page===7,'PDF history back again');
 await click('library');
 await expect("location.pathname==='/' && document.getElementById('nav').childElementCount>0",'return before discovery');
  async function section(label){
    const name=({Дашборд:'Главная',Планы:'Обучение'})[label]||label;
    await evaluate("(()=>{const label="+JSON.stringify(name)+";const nav=[...document.querySelectorAll('#nav button')],tab=[...document.querySelectorAll('#libraryTabs button')].find(x=>x.getAttribute('aria-label')===label);const b=nav.find(x=>x.getAttribute('aria-label')===label);if(b){b.click();return}if(!tab)throw Error('Missing section '+label);if(document.getElementById('libraryTabs').hidden)nav.find(x=>x.dataset.section==='all').click();tab.click()})()");
  }
 await section('Дашборд');
 await expect("document.querySelector('details.dashsection[open]')!==null",'dashboard categories');
 await evaluate("document.querySelector('details.dashsection summary').click()");
 await expect("!document.querySelector('details.dashsection').open && localStorage.getItem('libra-dashboard:Продолжить')==='closed'",'dashboard collapsed and persisted');
 await section('Коллекции');
 await expect("document.querySelector('input[aria-label=\"Название коллекции\"]')!==null",'collection view');
 await evaluate("location.reload()");
 await expect("document.querySelector('input[aria-label=\"Название коллекции\"]')!==null",'last section restored after reload');
 await evaluate("(()=>{document.querySelector('input[aria-label=\"Название коллекции\"]').value='Учёба';[...document.querySelectorAll('#items button')].find(x=>x.textContent==='Создать').click()})()");
 await expect("[...document.querySelectorAll('.feature-filters button')].some(x=>x.textContent==='Учёба · 0')",'collection created');
 await evaluate("[...document.querySelectorAll('.feature-filters button')].find(x=>x.textContent==='Все материалы').click()");
 await evaluate("[...document.querySelectorAll('#items article')].find(x=>x.querySelector('.name')?.textContent==='long').querySelector('[aria-label=\"Подробности\"]').click()");
 await expect("document.getElementById('detail').open && !document.getElementById('editMetadata') && document.querySelector('#metadataHost .inline-edit')",'direct metadata fields');
  await expect("!$('detail').matches(':modal') && document.body.classList.contains('detail-panel-open') && $('detail').getBoundingClientRect().right<=innerWidth+.5","desktop details use non-modal right inspector");
 await evaluate("document.getElementById('note').value='Automatically saved book note';document.getElementById('note').dispatchEvent(new Event('input',{bubbles:true}));document.getElementById('detailTitle').click()");
 await evaluate("(()=>{const i=document.querySelector('#detailTitle input');i.value='Edited fixture';i.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))})()");
 await expect("document.getElementById('detailTitle').textContent==='Edited fixture'",'title saved directly');
 await expect("$('detailTitle').closest('h2') && $('detailTitle').getAttribute('role')==='button'","editable title preserves heading semantics");
 await evaluate("(()=>{const original=window.fetch;window.libraMetadataFetch=original;window.fetch=(url,options)=>url==='/api/metadata'?Promise.resolve(new Response(JSON.stringify({error:'simulated metadata failure'}),{status:400,headers:{'Content-Type':'application/json'}})):original(url,options);$('detailTitle').click();const i=$('detailTitle').querySelector('input');i.value='Unsaved fixture';i.dispatchEvent(new Event('input',{bubbles:true}));i.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));return metadataQueue})()");
 await expect("metadataDrafts.size===1 && !$('metadataRecovery').hidden","failed inline metadata keeps a recoverable draft");
 await click('detailClose');
 await evaluate("window.fetch=window.libraMetadataFetch;$('metadataDraftOpen').click()");
 await expect("$('detailTitle').querySelector('input')?.value==='Unsaved fixture'","metadata draft survives closing and reopening inspector");
 await evaluate("$('detailTitle').querySelector('input').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
 await expect("metadataDrafts.size===0 && $('metadataRecovery').hidden && $('detailTitle').textContent==='Edited fixture'","explicit cancellation discards draft only");
 const tagBox=await evaluate("(()=>{const r=document.querySelector('[aria-label=\"Изменить Теги\"]').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()");
 await evaluate("document.querySelector('[aria-label=\"Изменить Теги\"]').click()");
 const editBox=await evaluate("(()=>{const r=document.querySelector('[aria-label=\"Изменить Теги\"]').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()");
 assert(tagBox.every((v,i)=>Math.abs(v-editBox[i])<1),'metadata box does not jump');
 assert.equal(await evaluate("getComputedStyle(document.querySelector('[aria-label=\"Теги\"]')).borderTopWidth"),'0px','no nested border');
 await expect("document.activeElement?.getAttribute('aria-label')==='Теги'",'tag editor receives focus');
 await cdp('Emulation.setFocusEmulationEnabled',{enabled:true});
 await evaluate("document.activeElement.select()");
 await cdp('Input.insertText',{text:'math, study'});
 assert.equal(await evaluate("document.activeElement.value"),'math, study');
 await cdp('Input.dispatchKeyEvent',{type:'keyDown',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});
 await cdp('Input.dispatchKeyEvent',{type:'keyUp',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});
 assert.notEqual(await evaluate("document.activeElement?.getAttribute('aria-label')"),'Теги','tag editor loses focus');
 assert.equal(await evaluate("metadataQueue"),true,'tag metadata request succeeded');
 await cdp('Emulation.setFocusEmulationEnabled',{enabled:false});
 await expect("document.querySelector('[aria-label=\"Изменить Теги\"]').textContent==='math, study'",'tags saved on blur');
 await evaluate("document.querySelector('#metadataHost input[type=checkbox]').click()");
 await evaluate("metadataQueue");
 await expect("document.getElementById('note').value==='Automatically saved book note' && !document.getElementById('saveDetail')",'metadata preserves automatic note');
 await click('detailClose');
 await evaluate("saveQueue");
 await evaluate("[...document.querySelectorAll('#items article')].find(x=>x.querySelector('.name')?.textContent==='Edited fixture').querySelector('[aria-label=\"Подробности\"]').click()");
 await expect("document.getElementById('note').value==='Automatically saved book note'",'note saved on close');
 await click('detailClose');
 await expect("[...document.querySelectorAll('.feature-filters button')].some(x=>x.textContent==='Учёба · 1')",'collection membership saved');
 await evaluate("[...document.querySelectorAll('.feature-filters button')].find(x=>x.textContent==='Учёба · 1').click()");
 await expect("document.querySelector('#items .name')?.textContent==='Edited fixture' && document.querySelector('.book-tags')?.textContent.includes('math')",'collection filtering and tags');
  await expect("document.querySelector('#items article .actions').children.length===3","card has three essential actions");
 await evaluate("document.querySelector('#items .favorite-action').click()");
 await evaluate("saveQueue");
 await section('Дашборд');
 await expect("[...document.querySelectorAll('.dashsection')].find(x=>x.querySelector('h2')?.textContent==='Избранное')?.querySelector('.name')?.textContent==='Edited fixture'",'dashboard favorites');
 await evaluate("[...document.querySelectorAll('.dashsection')].find(x=>x.querySelector('h2')?.textContent==='Избранное').querySelector('.favorite-action').click()");
 await evaluate("saveQueue");
 await expect("[...document.querySelectorAll('.dashsection')].find(x=>x.querySelector('h2')?.textContent==='Избранное')?.querySelector('.empty')!==null",'dashboard favorite removal');
  await section('Библиотека');
  await evaluate("document.getElementById('extraFilters').open=true;document.getElementById('formatFilter').value='fb2';document.getElementById('formatFilter').dispatchEvent(new Event('change',{bubbles:true}));document.getElementById('tagFilter').value='math';document.getElementById('tagFilter').dispatchEvent(new Event('change',{bubbles:true}))");
  await expect("document.querySelectorAll('#items article').length===1 && document.querySelector('#items .name')?.textContent==='Edited fixture'","format and tag filters combine");
  await evaluate("location.reload()");
  await expect("document.getElementById('formatFilter').value==='fb2' && document.getElementById('tagFilter').value==='math' && document.getElementById('extraFilters').open && document.querySelectorAll('#items article').length===1","catalog filters survive reload");
  await evaluate("(()=>{const original=JSON.stringify([state,extra,prefs]);window.libraImportBefore=original;const id=data[0].id;const dt=new DataTransfer();dt.items.add(new File([JSON.stringify({version:3,statuses:{[id]:'Завершено'},details:{},preferences:{theme:'black',cycleCalendar:{enabled:true,start:'bad'}}})],'invalid.json',{type:'application/json'}));$('importfile').files=dt.files;$('importfile').dispatchEvent(new Event('change'))})()");
  await expect("$('notice').textContent.includes('Не удалось импортировать JSON') && JSON.stringify([state,extra,prefs])===window.libraImportBefore","invalid JSON import leaves all live data unchanged");
  await evaluate("(()=>{const id=data[0].id;const old=window.confirm;window.confirm=()=>false;const dt=new DataTransfer();dt.items.add(new File([JSON.stringify({version:3,statuses:{[id]:'Завершено'},details:{}})],'cancel.json',{type:'application/json'}));$('importfile').files=dt.files;return $('importfile').onchange().finally(()=>window.confirm=old)})()");
  await expect("JSON.stringify([state,extra,prefs])===window.libraImportBefore","cancelled JSON import leaves live data unchanged");
  await evaluate("(()=>{const original=window.fetch;window.libraImportCalls=0;window.fetch=(url,options)=>{if(url==='/api/save')window.libraImportCalls++;return original(url,options)};const dt=new DataTransfer();dt.items.add(new File([JSON.stringify({version:1,kind:'libra-metadata-drafts',drafts:[]})],'libra-metadata-drafts.json',{type:'application/json'}));$('importfile').files=dt.files;return $('importfile').onchange().finally(()=>window.fetch=original)})()");
  await expect("window.libraImportCalls===0 && JSON.stringify([state,extra,prefs])===window.libraImportBefore && $('notice').textContent.includes('черновиков метаданных')","metadata recovery file rejected before save");
  await expect("(()=>{for(const x of [{version:99,statuses:{},details:{}},{random:'not status'},{version:3,statuses:[],details:{}}]){try{progressImportFormat(x);return false}catch{}}return progressImportFormat({[data[0].id]:statuses[0]})===false&&progressImportFormat({version:2,statuses:{},details:{}})===true&&progressImportFormat({version:3,statuses:{},details:{}})===true})()","strict formats preserve supported legacy imports");
  await evaluate("(()=>{const old=window.confirm,original=window.fetch;window.confirm=()=>true;window.fetch=(url,options)=>url==='/api/save'?Promise.resolve(new Response(JSON.stringify({error:'server rejected import'}),{status:400,headers:{'Content-Type':'application/json'}})):original(url,options);const dt=new DataTransfer();dt.items.add(new File([JSON.stringify({version:3,statuses:{[data[0].id]:'Завершено'},details:{},preferences:{theme:'black'}})],'rejected.json',{type:'application/json'}));$('importfile').files=dt.files;return $('importfile').onchange().finally(()=>{window.confirm=old;window.fetch=original})})()");
  await expect("JSON.stringify([state,extra,prefs])===window.libraImportBefore && !importBusy && !saveBlocked && $('notice').textContent.includes('server rejected import')","server-rejected import leaves live data unchanged");
  await evaluate("(()=>{const original=window.fetch;window.libraFetch=original;window.fetch=(url,options)=>url==='/api/save'?Promise.reject(new Error('simulated network error')):original(url,options);return save()})()");
  await expect("saveBlocked && !$('saveRecovery').hidden && !$('saveRetry').hidden && !$('saveDownload').disabled","temporary save failure exposes retry and download");
  await evaluate("window.fetch=window.libraFetch;$('saveRetry').click();saveQueue");
  await expect("!saveBlocked && $('saveRecovery').hidden && $('saveState').textContent==='Сохранено'","explicit save retry succeeds");
  await evaluate("(()=>{const original=window.fetch;window.libraFetch=original;window.fetch=(url,options)=>url==='/api/save'?Promise.resolve(new Response(JSON.stringify({error:'conflict'}),{status:409,headers:{'Content-Type':'application/json'}})):original(url,options);return save()})()");
  await expect("saveBlocked && $('saveRetry').hidden && !$('saveRecovery').hidden && $('saveState').textContent.includes('другом окне')","revision conflict does not offer blind retry");
  await evaluate("window.fetch=window.libraFetch;saveBlocked=false;showSaveState('Сохранено')");
  await evaluate("setMode('notebook');setMode('all')");
  await expect("$('formatFilter').value==='fb2' && $('tagFilter').value==='math' && $('extraFilters').open","catalog filters survive section switch");
  await expect("$('activeFilters').querySelectorAll('.filter-chip').length===2 && $('activeFilters').textContent.includes('FB2')","active filters visible outside collapsed filter panel");
  await evaluate("document.getElementById('bulkToggle').click();document.getElementById('bulkAll').click()");
  await expect("document.getElementById('bulkCount').textContent==='Выбрано: 1' && document.querySelector('#items .bulk-check').checked","select filtered material");
  await evaluate("document.getElementById('bulkEdit').click()");
  await expect("document.querySelector('.bulk-editor[open]')?.textContent.includes('Edited fixture')","bulk editor previews chosen material");
  await evaluate("(()=>{const d=document.querySelector('.bulk-editor');d.querySelector('[aria-label=\"Изменить Издательство\"]').click();d.querySelector('[aria-label=\"Издательство\"]').value='Batch press';d.querySelector('[aria-label=\"Добавить теги\"]').value='batch';d.querySelector('form').requestSubmit()})()");
  await expect("!document.querySelector('.bulk-editor') && document.getElementById('bulkBar').hidden && document.querySelector('#items .book-tags')?.textContent.includes('batch') && document.getElementById('notice').textContent.includes('Метаданные сохранены: 1')","bulk update applies and exits selection");
  await evaluate("document.querySelector('#items [aria-label=\"Подробности\"]').click()");
  await expect("document.querySelector('[aria-label=\"Изменить Издательство\"]').textContent==='Batch press' && document.getElementById('note').value==='Automatically saved book note'","bulk editing preserves note and updates publisher");
  await click('detailClose');
  await evaluate("document.getElementById('formatFilter').value='pdf';document.getElementById('formatFilter').dispatchEvent(new Event('change',{bubbles:true}))");
  await expect("document.querySelector('#items .empty')","conflicting filters yield empty state");
  await evaluate("document.getElementById('resetExtraFilters').click()");
 await section('Поиск по тексту');
 await expect("[...document.querySelectorAll('#items button')].some(x=>x.textContent==='Обновить индекс'&&!x.disabled)",'index available');
 await evaluate("[...document.querySelectorAll('#items button')].find(x=>x.textContent==='Обновить индекс').click()");
 await expect("[...document.querySelectorAll('#items .meta')].some(x=>x.textContent.includes('3 / 3 обработано'))",'text index completed');
 await evaluate("(()=>{document.querySelector('input[aria-label=\"Поиск по содержимому\"]').value='Second section.';[...document.querySelectorAll('#items button')].find(x=>x.textContent==='Найти').click()})()");
 await expect("document.querySelector('.search-hit .name')?.textContent==='Edited fixture'",'full text result');
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true}))");
  await expect("document.getElementById('globalSearchDialog').open && document.activeElement.id==='globalSearchQuery'","global shortcut opens modal from discovery");
  await evaluate("(()=>{const q=document.getElementById('globalSearchQuery');q.value='Second section.';document.getElementById('globalSearchForm').requestSubmit()})()");
  await expect("document.querySelector('#globalSearchResults .global-search-hit')?.textContent.includes('Edited fixture') && document.getElementById('globalSearchStatus').textContent.includes('проиндексированные')","global search finds indexed content");
  await evaluate("document.getElementById('globalSearchClose').click()");
  await expect("!document.getElementById('globalSearchDialog').open && document.querySelector('.search-hit .name')?.textContent==='Edited fixture'","global search keeps current section");
  await click('globalSearchBtn');
  await expect("$('globalSearchQuery').value==='Second section.' && document.querySelector('#globalSearchResults .global-search-hit')?.textContent.includes('Edited fixture')","global search restores submitted query");
  await evaluate("document.querySelector('#globalSearchResults .global-search-hit').click()");
 await expect("location.pathname==='/ebook' && document.getElementById('text').textContent.includes('Second section.')",'search opens chapter');
 await expect("[...CSS.highlights.get('libra-search-hit')||[]][0]?.toString()==='Second section.'",'indexed search highlights exact ebook text');
 await waitFor(async()=> (await state(ebookState)).position.chapter===1,'search target saved');
 await click('library');
 await expect("location.pathname==='/' && document.getElementById('globalSearchBtn')","return from global search hit");
 await click('globalSearchBtn');
 await expect("document.querySelector('.global-search-hit.last-search-hit')?.textContent.includes('Edited fixture') && document.activeElement.matches('.last-search-hit')","global search restores exact last opened hit and focus");
 await click('globalSearchClose');
 await evaluate("document.querySelector('.search-hit .name').click()");
 await expect("location.pathname==='/ebook' && document.getElementById('text').textContent.includes('Second section.')","indexed search context survives global search return");
 await click('library');
 await expect("location.pathname==='/' && document.getElementById('nav').childElementCount>0",'return before global notebook');
 await expect("document.querySelector('[aria-label=\"Поиск по содержимому\"]')?.value==='Second section.' && document.querySelector('.search-hit .name')?.textContent==='Edited fixture'","return restores submitted text search");
 await evaluate("(()=>{const q=document.querySelector('[aria-label=\"Поиск по содержимому\"]');q.value='unsubmitted query';q.dispatchEvent(new Event('input',{bubbles:true}))})()");
 await expect("!document.querySelector('.search-hit')","changing query invalidates old results");
 await evaluate("location.reload()");
 await expect("document.querySelector('[aria-label=\"Поиск по содержимому\"]')?.value==='unsubmitted query' && !document.querySelector('.search-hit')","unsubmitted draft restored without searching");
 await section('Блокнот');
 await expect("[...document.querySelectorAll('.global-note')].some(x=>x.textContent.includes('Test note'))",'global notebook loaded');
  await evaluate("[...document.querySelectorAll('.global-note')].find(x=>x.textContent.includes('Test note')).querySelector('.global-note-edit').click()");
  await expect("document.querySelector('.global-note-editor[open] textarea')?.value==='Test note'","global note opens editor");
  await evaluate("(()=>{const d=document.querySelector('.global-note-editor[open]');d.querySelector('textarea').value='Test note edited';[...d.querySelectorAll('button')].find(x=>x.textContent==='Сохранить').click()})()");
  await expect("[...document.querySelectorAll('.global-note')].some(x=>x.textContent.includes('Test note edited')) && !document.querySelector('.global-note-editor[open]')","global note edits without opening book");
  await waitFor(async()=> (await state('/annotations/state?path=Books%2Flong.fb2')).annotations.some(a=>a.note==='Test note edited'&&a.quote==='Chapter one'&&a.color==='mint'),'global note edit preserves anchor');
  await evaluate("document.getElementById('globalSearchBtn').click();document.getElementById('globalSearchQuery').value='Test note';document.getElementById('globalSearchScope').value='notes';document.getElementById('globalSearchForm').requestSubmit()");
  await expect("document.querySelector('#globalSearchResults .global-search-hit')?.textContent.includes('Test note')","global search finds notebook notes");
  await evaluate("document.getElementById('globalSearchClose').click()");
 await evaluate("document.querySelector('.global-color-dot[data-color=mint]').click()");
 await expect("document.querySelector('.global-color-dot[data-color=mint]').getAttribute('aria-pressed')==='true' && [...document.querySelectorAll('.global-note')].every(x=>x.querySelector('.global-quote'))",'color filter');
 await evaluate("[...document.querySelectorAll('.feature-filters button')].find(x=>x.textContent.startsWith('Закладки')).click()");
 await expect("[...document.querySelectorAll('.global-note button')].some(x=>x.textContent==='Добавить запись')",'bookmark note action');
 await evaluate("[...document.querySelectorAll('.global-note button')].find(x=>x.textContent==='Добавить запись').click()");
 await evaluate("(()=>{const f=document.querySelector('.bookmark-note-form');f.querySelector('textarea').value='Bookmark comment';f.querySelector('button').click()})()");
 await expect("[...document.querySelectorAll('.global-note')].some(x=>x.textContent.includes('Bookmark comment'))",'bookmark comment saved');
 const downloads=path.join(tmp,'downloads');await fs.mkdir(downloads);
 await cdp('Page.setDownloadBehavior',{behavior:'allow',downloadPath:downloads});
  await evaluate("document.querySelector('.notebook-export').open=true");
  await expect("document.querySelector('.global-notebook').classList.contains('notebook-selecting')","notebook export controls shown on demand");
 await evaluate("[...document.querySelectorAll('#items button')].find(x=>x.textContent==='Экспорт Markdown').click()");
 const markdown=await waitFor(async()=>fs.readFile(path.join(downloads,'libra-notebook.md'),'utf8'),'Markdown export');
  assert(markdown.includes('Bookmark comment')&&!markdown.includes('Test note'),'default export respects active filter');
  await evaluate("document.querySelector('.global-note input[type=checkbox]').click();document.querySelector('[aria-label=\"Объём экспорта\"]').value='selected';document.querySelector('[aria-label=\"Объём экспорта\"]').dispatchEvent(new Event('change',{bubbles:true}))");
  await expect("document.querySelector('.global-note input[type=checkbox]').checked && [...document.querySelectorAll('#items [role=status]')].some(x=>x.textContent.includes('к экспорту: 1'))","selected export scope counts only chosen records");
  await evaluate("document.querySelector('[aria-label=\"Объём экспорта\"]').value='all';document.querySelector('[aria-label=\"Объём экспорта\"]').dispatchEvent(new Event('change',{bubbles:true}))");
 await evaluate("[...document.querySelectorAll('#items button')].find(x=>x.textContent==='JSON').click()");
 const exported=await waitFor(async()=>JSON.parse(await fs.readFile(path.join(downloads,'libra-notebook.json'),'utf8')),'JSON export');
 assert(exported.entries.some(x=>x.segments?.length===2)&&exported.entries.some(x=>x.note==='Bookmark comment'),'JSON preserves segments and bookmark comments');
 await evaluate("[...document.querySelectorAll('.feature-filters button')].find(x=>x.textContent.startsWith('Заметки')).click()");
 await evaluate("[...document.querySelectorAll('.global-note')].find(x=>x.textContent.includes('Test note')).querySelector('.global-quote').click()");
 await expect("location.pathname==='/ebook' && document.getElementById('text').dataset.annotationUnit==='0' && CSS.highlights.get('libra-note-mint')?.size===1",'global notebook opens exact annotation');
 await expect("[...CSS.highlights.get('libra-note-mint')][0].toString()==='Chapter one'",'exact global note range');
 await click('library');
 await expect("location.pathname==='/' && document.getElementById('nav').childElementCount>0",'return before planning');
 await section('Планы');
 await expect("document.querySelector('.calendar-grid')!==null",'learning calendar');
 await evaluate("[...document.querySelectorAll('#items button')].find(x=>x.textContent==='+ Новый план').click()");
 await evaluate("(()=>{document.getElementById('planName').value='Study fixture';document.getElementById('planForm').requestSubmit()})()");
 await expect("document.querySelector('.plan-work')!==null",'existing plan editor');
 await evaluate("[...document.querySelectorAll('#items button')].find(x=>x.textContent==='+ Этап').click()");
 await expect("document.querySelector('#taskDialog .date-trigger')!==null",'themed task date picker');
 await evaluate("(()=>{const $=id=>document.getElementById(id);$('taskName').value='Daily reading';const d=new Date();$('taskDate').value=[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');$('taskTime').value='09:30';$('taskMinutes').value='45';$('taskRepeat').value='daily';$('taskRepeat').dispatchEvent(new Event('change'));const opt=[...$('taskMaterial').options].find(o=>o.textContent.startsWith('Edited fixture'));$('taskMaterial').value=opt.value;$('taskMaterial').dispatchEvent(new Event('change'));$('taskUnit').value='2';$('taskForm').requestSubmit()})()");
 await expect("document.querySelector('.task-name')?.textContent==='Daily reading'",'recurring task created');
 await evaluate("[...document.querySelectorAll('#items button')].find(x=>x.textContent==='Календарь').click()");
 await expect("document.querySelector('.schedule-agenda')?.textContent.includes('09:30') && document.querySelector('.schedule-agenda').textContent.includes('45 мин')",'daily agenda');
 await evaluate("document.querySelector('.schedule-agenda input[type=checkbox]').click()");
 await expect("document.querySelector('.schedule-agenda input[type=checkbox]').checked",'occurrence completed');
 await evaluate("(()=>{const d=new Date();d.setDate(d.getDate()+1);const iso=[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');document.querySelector('[data-day='+JSON.stringify(iso)+']').click()})()");
 await expect("document.querySelector('.schedule-agenda input[type=checkbox]') && !document.querySelector('.schedule-agenda input[type=checkbox]').checked",'tomorrow independent');
 await evaluate("[...document.querySelectorAll('#items button')].find(x=>x.textContent==='Сегодня').click()");
 await expect("document.querySelector('.schedule-agenda input[type=checkbox]').checked",'today completion retained');
 await evaluate("document.querySelector('.schedule-agenda .task-link').click()");
 await expect("location.pathname==='/ebook' && document.getElementById('text').dataset.annotationUnit==='1'",'planner opens target chapter');
 await click('library');
 await expect("location.pathname==='/' && document.getElementById('nav').childElementCount>0",'planner return');
 await section('Планы');
 await expect("document.querySelector('.schedule-agenda input[type=checkbox]')?.checked",'schedule survives reopen');
  await evaluate("(()=>{document.querySelector('#nav [data-section=all]').click();const q=document.getElementById('q');q.value='Edited fixture';q.dispatchEvent(new Event('input',{bubbles:true}))})()");
  await expect("document.querySelector('#items article [aria-label=\"Подробности\"]')","reading material in catalog");
  await evaluate("document.querySelector('#items article [aria-label=\"Подробности\"]').click();document.getElementById('detailPlanReading').click()");
  await expect("document.querySelector('#items select[aria-label=\"Книга\"]')?.selectedOptions[0]?.textContent==='Edited fixture' && [...document.querySelectorAll('#items label')].some(l=>l.firstElementChild?.textContent==='Первый раздел (с 1)' && l.querySelector('input')?.value==='2')","context planning selects ebook and saved chapter");
  await evaluate("(()=>{const form=document.querySelector('#items .plan-work');const fields=[...form.querySelectorAll('label')];const last=fields.find(l=>l.firstElementChild?.textContent==='Последний раздел').querySelector('input');last.value='2';last.dispatchEvent(new Event('input',{bubbles:true}));[...form.querySelectorAll('button')].find(b=>b.textContent==='Рассчитать чтение').click()})()");
  await expect("document.querySelector('.schedule-agenda')?.textContent.includes('уже есть занятие') && ![...document.querySelectorAll('#items button')].some(b=>b.textContent==='Создать 1 занятий')","existing ebook chapter task prevents duplicate");
  await evaluate("(()=>{const form=document.querySelector('#items .plan-work');const labels=[...form.querySelectorAll('label')];const first=labels.find(l=>l.firstElementChild?.textContent==='Первый раздел (с 1)').querySelector('input');const last=labels.find(l=>l.firstElementChild?.textContent==='Последний раздел').querySelector('input');first.value=last.value='1';first.dispatchEvent(new Event('input',{bubbles:true}));[...form.querySelectorAll('button')].find(b=>b.textContent==='Рассчитать чтение').click()})()");
  await expect("[...document.querySelectorAll('#items button')].some(b=>b.textContent==='Создать 1 занятий')","ebook preview generates one chapter session");
  await evaluate("document.querySelector('#items .planner-top [aria-label=\"Календарь\"]').click()");
  await expect("document.querySelector('.calendar-grid') && document.querySelector('.schedule-agenda input[type=checkbox]')?.checked","preview is non-mutating and existing calendar retained");
 // Cycle settings live in Settings, and calendar periods follow cycles instead of months.
 await expect("!document.querySelector('.calendar-grid.with-cycles') && !document.querySelector('#items .cycle-settings')",'ordinary calendar default');
 await click('settingsBtn');
 await evaluate("(()=>{const s=document.querySelector('#calendarSettings select');s.value='cycle';s.dispatchEvent(new Event('change'))})()");
 await evaluate("document.querySelector('#calendarSettings .date-trigger').click()");
 await expect("document.querySelector('#calendarSettings .date-popup:popover-open') && [...document.querySelectorAll('#calendarSettings .date-day:not(:disabled)')].every(b=>new Date(b.dataset.date).getUTCDay()===1)",'themed calendar allows only Mondays');
  await expect("document.querySelectorAll('#calendarSettings .date-day[tabindex=\"0\"]').length===1 && document.activeElement.matches('.date-day')","date grid has one focused tab stop");
  await evaluate("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}))");
  await expect("document.activeElement.matches('.date-day[tabindex=\"0\"]') && document.querySelectorAll('#calendarSettings .date-day[tabindex=\"0\"]').length===1","date grid roving focus");
 await evaluate("(()=>{const p=document.querySelector('#calendarSettings .date-popup');const y=p.querySelector('input[aria-label=\"Год\"]');y.value='2024';y.dispatchEvent(new Event('change'));const m=p.querySelector('select');m.value='0';m.dispatchEvent(new Event('change'));p.querySelector('[data-date=\"2024-01-01\"]').click();document.querySelector('#calendarSettings form').requestSubmit()})()");
 await click('settingsClose');
 await expect("document.querySelector('.cycle-period-grid') && document.querySelectorAll('.cycle-period-grid .calendar-day').length===28",'four-week cycle view');
 await expect("[...document.querySelectorAll('.cycle-period-grid .calendar-cycle-label')].every((e,i,a)=>i===0||Number(e.textContent)===Number(a[i-1].textContent)+1)",'compact cycle week labels');
 const originalCalendarDay=await evaluate("calendarDay");
 await evaluate("calendarDay='2024-01-29';calendarMonth='2024-01';render()");
 await expect("!document.querySelector('[data-day=\"2024-01-31\"]').classList.contains('month-alternate') && document.querySelector('[data-day=\"2024-02-01\"]').classList.contains('month-alternate') && getComputedStyle(document.querySelector('[data-day=\"2024-01-31\"]')).backgroundColor!==getComputedStyle(document.querySelector('[data-day=\"2024-02-01\"]')).backgroundColor",'cycle month transition shading');
 await evaluate("calendarDay="+JSON.stringify(originalCalendarDay)+";calendarMonth=calendarDay.slice(0,7);render()");
 const year=await evaluate("Array.from({length:52},(_,i)=>cycleInfo(cycleShift('2024-01-01',i*7),'2024-01-01'))");
 assert.deepEqual(year.filter(x=>x.rest).map(x=>x.week),[13,26,39,52]);
 for(let c=1;c<=12;c++)assert.deepEqual(year.filter(x=>x.cycle===c).map(x=>x.cycleWeek),[1,2,3,4]);
 assert.deepEqual(await evaluate("cycleInfo('2024-12-30','2024-01-01')"),{year:2,week:1,rest:false,cycle:1,cycleWeek:1,monday:'2024-12-30'});
 assert.equal(await evaluate("cycleInfo('2023-12-31','2024-01-01')"),null);
 await evaluate("document.querySelector('[data-mode=quarter]').click()");
 await expect("document.querySelectorAll('.quarter-period-grid .calendar-day').length===91 && document.querySelectorAll('.quarter-period-grid .cycle-rest-day').length===7 && document.querySelectorAll('.quarter-period-grid button.cycle-number').length===3",'quarter view');
 await expect("getComputedStyle(document.querySelector('.cycle-modes')).borderTopWidth==='0px'",'no outer mode border');
 await expect("(()=>{const b=document.querySelector('.quarter-period-grid .cycle-rest-day:not([aria-pressed=true])');const ref=[...document.querySelectorAll('.quarter-period-grid .calendar-day:not(.cycle-rest-day):not([aria-pressed=true])')].find(x=>x.classList.contains('month-alternate')===b.classList.contains('month-alternate'));return ref&&getComputedStyle(b).backgroundColor===getComputedStyle(ref).backgroundColor&&getComputedStyle(b).borderTopColor!==getComputedStyle(ref).borderTopColor})()",'rest week keeps month shading with green border');
 await evaluate("document.querySelector('[data-mode=year]').click()");
 await expect("document.querySelectorAll('.cycle-week').length===52 && document.querySelectorAll('.cycle-week.rest').length===4 && !document.querySelector('.calendar-day') && !document.querySelector('.schedule-agenda')",'exclusive year view');
 await evaluate("document.querySelector('.cycle-quarter-link').click()");
 await expect("document.querySelectorAll('.quarter-period-grid .calendar-day').length===91",'year to quarter');
 await evaluate("document.querySelector('[data-mode=year]').click();document.querySelector('.cycle-week.rest').click()");
 await expect("document.querySelector('.cycle-period h2').textContent==='Неделя 13' && document.querySelectorAll('.cycle-period-grid .calendar-day').length===7",'separate rest week');
 const rememberedDay=await evaluate("calendarDay");
 await evaluate("setMode('dashboard');setMode('planner')");
 await expect("calendarDay==="+JSON.stringify(rememberedDay)+" && document.querySelectorAll('.cycle-period-grid .calendar-day').length===7","calendar context survives section switch");
 await evaluate("location.reload()");
 await expect("calendarDay==="+JSON.stringify(rememberedDay)+" && document.querySelectorAll('.cycle-period-grid .calendar-day').length===7","calendar context survives reload");
 await evaluate("document.querySelector('[aria-label=\"Следующий цикл\"]').click()");
 await expect("document.querySelectorAll('.cycle-period-grid .calendar-day').length===28 && document.querySelector('.cycle-period h2').textContent==='Цикл 4 из 12'",'next cycle');
 await click('settingsBtn');
 await evaluate("(()=>{const s=document.querySelector('#calendarSettings select');s.value='ordinary';s.dispatchEvent(new Event('change'))})()");
 await click('settingsClose');
 await expect("!document.querySelector('.calendar-grid.with-cycles')",'disable cycle calendar');
 await click('settingsBtn');
 await evaluate("(()=>{const s=document.querySelector('#calendarSettings select');s.value='cycle';s.dispatchEvent(new Event('change'))})()");
 await expect("document.querySelector('#calendarSettings input[type=date]').value==='2024-01-01'",'anchor retained');
 await click('settingsClose');
 await evaluate("saveQueue");
 await go('/');
 await expect("document.querySelector('#nav button')!==null",'reload cycle settings');
 await section('Планы');
 await expect("document.querySelector('.cycle-period-grid')",'cycle settings persisted');
 await evaluate("[...document.querySelectorAll('#items button')].find(x=>x.textContent==='Сегодня').click()");
 await expect("document.querySelector('.schedule-agenda input[type=checkbox]')?.checked",'schedule unchanged by cycle calendar');
 await evaluate("[...document.querySelectorAll('.planner-top button')].find(x=>x.textContent==='Автопланирование').click()");
 await expect("document.querySelector('[aria-label=\"План для автопланирования\"]')!==null",'integrated smart planning');
 await evaluate("[...document.querySelectorAll('.planner-top button')].find(x=>x.textContent==='Статистика').click()");
 await expect("document.querySelectorAll('.study-metric').length===6 && document.querySelectorAll('.study-bar-row').length===28",'study statistics');
 await expect("[...document.querySelector('[aria-label=\"Период статистики\"]').options].some(o=>o.value==='cycle-year')",'cycle statistic periods');
 await evaluate("document.querySelector('[aria-label=\"Фактические минуты\"]').value='75';document.querySelector('.study-log-form button[type=submit]').click()");
 await expect("document.querySelector('.study-metric .study-number').textContent==='1 ч 15 мин'",'actual time recorded separately');
 await evaluate("saveQueue");
 await go('/');
 await expect("document.querySelector('#nav button')!==null",'reload study time');
 await section('Планы');
 await evaluate("[...document.querySelectorAll('.planner-top button')].find(x=>x.textContent==='Статистика').click()");
 await expect("document.querySelector('.study-metric .study-number').textContent==='1 ч 15 мин' && document.querySelector('[aria-label=\"Фактические минуты\"]').value==='75'",'study time persisted');
 await go('/ebook?path=Books%2Flong.fb2&at=0');
 await expect("document.body.dataset.annotationsReady==='true' && document.querySelector('#text p')",'study reader ready');
 await show();
 await click('readerTools');
 await evaluate("[...document.querySelectorAll('#panelBody button')].find(x=>x.textContent==='Учёба').click()");
 await expect("document.querySelector('.study-panel') && document.querySelector('.study-list')?.textContent.includes('Нет записей')",'study panel');
 await evaluate("[...document.querySelectorAll('.study-panel button')].find(x=>x.textContent==='Карточки').click();[...document.querySelectorAll('.study-panel button')].find(x=>x.textContent==='+ Запись').click()");
 await expect("document.querySelector('.study-dialog[open] [aria-label=\"Вопрос\"]')",'new study card');
 await evaluate("document.querySelector('.study-dialog [aria-label=\"Вопрос\"]').value='What is a limit?';document.querySelector('.study-dialog [aria-label=\"Ответ\"]').value='A mathematical limit';[...document.querySelectorAll('.study-dialog button')].find(x=>x.textContent==='Сохранить').click()");
 await expect("!document.querySelector('.study-dialog[open]') && document.querySelector('.study-list')?.textContent.includes('What is a limit?')",'saved card shown');
 await evaluate("[...document.querySelectorAll('.study-panel button')].find(x=>x.textContent==='Самопроверка').click()");
 await expect("document.querySelector('.study-dialog[open] .study-question')?.textContent==='What is a limit?' && !document.querySelector('.study-dialog[open] .study-answer')",'answer hidden');
 await evaluate("[...document.querySelectorAll('.study-dialog button')].find(x=>x.textContent==='Показать ответ').click()");
 await expect("document.querySelector('.study-dialog .study-answer')?.textContent==='A mathematical limit'",'answer revealed');
 await evaluate("[...document.querySelectorAll('.study-dialog button')].find(x=>x.textContent==='Знаю').click()");
 await expect("document.querySelector('.study-dialog')?.textContent.includes('Знаю: 1')",'review result');
 await evaluate("document.querySelector('.study-dialog .reader-preview-close').click()");
 await click('close');
 await go('/reader?path=Books%2Fsample.pdf&at=4');
 await expect("document.querySelector('.pdf-page canvas') && document.body.dataset.annotationsReady==='true'",'ink reader ready');
 await show();await click('readerTools');
 await evaluate("[...document.querySelectorAll('#popup button')].find(x=>x.textContent==='Рукописные заметки').click()");
 await expect("document.body.classList.contains('ink-mode') && document.querySelector('.ink-overlay')",'ink mode enabled');
 await waitFor(async()=>{
  await evaluate("(()=>{const root=document.querySelector('.pdf-page'),r=root.getBoundingClientRect();for(const [type,x,y] of [['pointerdown',.2,.2],['pointermove',.3,.3],['pointerup',.4,.4]])root.dispatchEvent(new PointerEvent(type,{bubbles:true,button:0,pointerId:1,clientX:r.left+r.width*x,clientY:r.top+r.height*y}))})()");
  return evaluate("document.querySelector('.ink-feedback')?.textContent==='Сохранение…' || document.querySelector('.ink-feedback')?.textContent==='Штрих сохранён'")
 },'ink data ready and stroke drawn');
 await expect("document.querySelector('.ink-feedback')?.textContent==='Штрих сохранён' && document.querySelectorAll('.ink-overlay polyline').length===1",'ink stroke saved');
 await evaluate("[...document.querySelectorAll('.ink-toolbar button')].find(x=>x.textContent==='Готово').click()");
 await go('/reader?path=Books%2Fsample.pdf&at=4');
 await expect("document.querySelectorAll('.ink-overlay polyline').length===1 && !document.body.classList.contains('ink-mode')",'ink persists after reopen');
 shellAssertions=true;
 await go('/ebook?path=Books%2Flong.fb2&at=0');
 await expect("location.pathname==='/ebook' && document.querySelector('#workspacePanes iframe')?.contentDocument?.querySelector('#text p')",'ordinary reader has tabs');
 await expect("document.querySelector('#workspaceBar').hidden && document.querySelector('#workspacePanes iframe').contentDocument.getElementById('readerNav').hidden",'clean reading hides tabs');
 const readerHeightBeforeMenu=await evaluate("document.querySelector('#workspacePanes iframe').getBoundingClientRect().height");
 await evaluate("(()=>{const w=document.querySelector('#workspacePanes iframe').contentWindow,s=w.document.getElementById('stage');s.dispatchEvent(new w.PointerEvent('pointerdown',{clientX:400,clientY:300}));s.dispatchEvent(new w.MouseEvent('click',{button:0,clientX:400,clientY:300,bubbles:true}))})()");
 await expect("!document.querySelector('#workspaceBar').hidden && document.querySelectorAll('#workspaceTabs [role=tab]').length===1 && document.querySelector('#workspaceTools [data-reader-control=\"appearanceBtn\"]')",'one shared reader header');
 await checkPalette(true);
 await expect("document.querySelector('#workspacePanes iframe').contentDocument.getElementById('toolbar').hidden",'child header hidden');
 await expect("(()=>{const h=document.querySelector('#workspaceBar'),t=document.querySelector('#workspaceTabs'),c=document.querySelector('#workspaceTools');return t.parentElement===h&&c.parentElement===h&&Math.abs(t.getBoundingClientRect().top+t.getBoundingClientRect().height/2-c.getBoundingClientRect().top-c.getBoundingClientRect().height/2)<2})()",'tabs and tools in the same row');
  await evaluate("(()=>{const b=document.querySelector('#workspaceTools [data-reader-control=\"appearanceBtn\"]');b.focus();b.click()})()");
 await expect("document.querySelector('#workspacePanes iframe').contentDocument.getElementById('panelTitle').textContent==='Вид чтения' && !document.querySelector('#workspacePanes iframe').contentDocument.getElementById('panel').hidden",'shared settings opens active ebook panel');
  await expect("document.querySelector('#workspacePanes iframe').contentDocument.activeElement.id==='close'","shared toolbar moves keyboard focus into reader panel");
  await evaluate("(()=>{const w=document.querySelector('#workspacePanes iframe').contentWindow;w.document.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}))})()");
  await expect("document.activeElement.matches('#workspaceTools [data-reader-control=\"appearanceBtn\"]') && document.querySelector('#workspacePanes iframe').contentDocument.getElementById('panel').hidden","Escape restores focus across reader frame");
  await cdp('Emulation.setDeviceMetricsOverride',{width:600,height:900,deviceScaleFactor:1,mobile:false});
  await expect("!document.getElementById('workspaceMore').hidden && document.querySelector('#workspaceOverflow [data-reader-control=\"readerTools\"]') && document.querySelector('#workspacePrimaryTools [data-reader-control=\"appearanceBtn\"]')","narrow header retains primary tools and moves extras");
  await evaluate("document.getElementById('workspaceMore').click()");
  await expect("document.getElementById('workspaceOverflow').matches(':popover-open') && document.getElementById('workspaceMore').getAttribute('aria-expanded')==='true'","overflow menu opens");
  await evaluate("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
  await expect("!document.getElementById('workspaceOverflow').matches(':popover-open') && document.activeElement.id==='workspaceMore'","overflow Escape restores focus");
  await cdp('Emulation.setDeviceMetricsOverride',{width:320,height:800,deviceScaleFactor:1,mobile:false});
  await expect("innerWidth===320 && !document.getElementById('workspaceMore').hidden && document.querySelector('#workspaceOverflow [data-reader-control=\"appearanceBtn\"]') && document.querySelector('#workspacePrimaryTools [data-reader-control=\"tocBtn\"]') && document.querySelector('#workspaceBar').getBoundingClientRect().right<=320.5 && document.getElementById('workspaceMore').getBoundingClientRect().right<=320.5","320px reader keeps overflow and main controls on screen");
  await evaluate("document.getElementById('workspaceMore').click()");
  await expect("document.getElementById('workspaceOverflow').matches(':popover-open') && document.getElementById('workspaceOverflow').getBoundingClientRect().right<=320.5 && document.getElementById('workspaceOverflow').getBoundingClientRect().left>=0","compact overflow within viewport");
  await evaluate("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
  await cdp('Emulation.clearDeviceMetricsOverride');
  await expect("document.getElementById('workspaceMore').hidden && document.querySelector('#workspacePrimaryTools [data-reader-control=\"readerTools\"]')","wide header restores tools");
 assert.equal(await evaluate("document.querySelector('#workspacePanes iframe').getBoundingClientRect().height"),readerHeightBeforeMenu,'menu does not resize reader');
 await click('workspaceSplit');
 await expect("document.querySelector('#workspacePicker[open] [data-path=\"Books/sample.pdf\"]')",'workspace second book picker');
 await evaluate("document.querySelector('#workspacePicker [data-path=\"Books/sample.pdf\"]').click()");
 await expect("document.querySelector('.workspace-panes.is-split') && [...document.querySelectorAll('#workspacePanes iframe')].filter(f=>!f.hidden).length===2 && [...document.querySelectorAll('#workspacePanes iframe')].some(f=>f.contentDocument?.querySelector('.pdf-page canvas'))",'two independent reader frames');
  await evaluate("(()=>{const d=document.getElementById('workspaceDivider');d.focus();d.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}))})()");
  await expect("document.getElementById('workspaceDivider').getAttribute('aria-valuenow')==='55' && getComputedStyle(document.getElementById('workspacePanes')).gridTemplateColumns.split(' ').length===3","split keyboard resize");
  await evaluate("(()=>{const d=document.getElementById('workspaceDivider');d.dispatchEvent(new KeyboardEvent('keydown',{key:'End',bubbles:true}))})()");
  await expect("document.getElementById('workspaceDivider').getAttribute('aria-valuenow')==='75'","split resize upper bound");
 await expect("[...document.querySelectorAll('#workspacePanes iframe')].every(f=>f.contentDocument.getElementById('toolbar').hidden) && document.querySelector('#workspaceTools [data-reader-control=\"appearance\"]') && !document.querySelector('#workspaceTools [data-reader-control=\"appearanceBtn\"]')",'split uses a single PDF toolbar');
  await expect("document.querySelectorAll('#workspaceTabs [role=tab][tabindex=\"0\"]').length===1 && getComputedStyle(document.documentElement).getPropertyValue('--ui-control-radius').trim()==='6px'","workspace shares UI tokens and has one tab stop");
  await evaluate("(()=>{const b=document.querySelector('#workspaceTabs [aria-selected=true]');b.focus();b.dispatchEvent(new KeyboardEvent('keydown',{key:'Home',bubbles:true}))})()");
  await expect("document.activeElement===document.querySelector('#workspaceTabs [role=tab]') && document.activeElement.getAttribute('aria-selected')==='true'","Home selects first book and retains focus");
  await evaluate("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'End',bubbles:true}))");
  await expect("document.activeElement===document.querySelectorAll('#workspaceTabs [role=tab]')[1] && document.querySelector('#workspaceTools [data-reader-control=\"appearance\"]')","End selects last book and follows active toolbar");
 await evaluate("document.querySelector('#workspaceTools [data-reader-control=\"readingStats\"]').click()");
 await expect("[...document.querySelectorAll('#workspacePanes iframe')].find(f=>f.contentDocument.querySelector('#sheet')).contentDocument.querySelector('.reading-stats-metrics') && [...document.querySelectorAll('#workspacePanes iframe')].find(f=>f.contentDocument.querySelector('#text')).contentDocument.getElementById('panel').hidden",'shared toolbar targets PDF only');
 await evaluate("[...document.querySelectorAll('#workspacePanes iframe')].find(f=>f.contentDocument.querySelector('#sheet')).contentDocument.querySelector('#popup .pophead button').click()");
 await evaluate("[...document.querySelectorAll('#workspaceTabs [role=tab]')][0].click()");
 await expect("document.querySelector('#workspaceTools [data-reader-control=\"appearanceBtn\"]') && !document.querySelector('#workspaceTools [data-reader-control=\"appearance\"]')",'shared toolbar follows active ebook tab');
 await click('workspaceSplit');
 await expect("[...document.querySelectorAll('#workspacePanes iframe')].filter(f=>!f.hidden).length===1 && document.querySelectorAll('#workspaceTabs [role=tab]').length===2",'switch to one visible pane retains second tab');
 await evaluate("[...document.querySelectorAll('#workspaceTabs [role=tab]')][1].click()");
 await expect("location.pathname==='/reader' && [...document.querySelectorAll('#workspacePanes iframe')].find(f=>!f.hidden)?.contentDocument?.querySelector('.pdf-page canvas') && !document.querySelector('#workspaceBar').hidden",'switch retained PDF tab without separate workspace');
 await expect("[...document.querySelectorAll('#workspacePanes iframe')].find(f=>f.hidden)?.contentDocument?.querySelector('#text p')",'hidden ebook retained');
  await evaluate("location.reload()");
  await expect("document.querySelectorAll('#workspaceTabs [role=tab]').length===2 && document.querySelector('#workspaceTabs [aria-selected=true]') && [...document.querySelectorAll('#workspacePanes iframe')].find(f=>!f.hidden)?.contentDocument?.querySelector('.pdf-page canvas')","reload restores open books and active tab");
  await evaluate("(()=>{const w=[...document.querySelectorAll('#workspacePanes iframe')].find(f=>!f.hidden).contentWindow;w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}))})()");
  await expect("!document.getElementById('workspaceBar').hidden","restored header can be opened");
  await evaluate("document.getElementById('workspaceLibrary').click()");
  await expect("location.pathname==='/' && document.querySelector('#nav button')","return to catalog before session restoration");
  await evaluate("sessionStorage.removeItem('libra-reader-session-v1');document.querySelector('#nav [data-section=dashboard]').click()");
  await expect("document.querySelector('[aria-label=\"Восстановить вкладки (2)\"]')","persistent session offered without session storage");
  await evaluate("document.querySelector('[aria-label=\"Восстановить вкладки (2)\"]').click()");
  await expect("document.querySelectorAll('#workspaceTabs [role=tab]').length===2 && [...document.querySelectorAll('#workspacePanes iframe')].find(f=>!f.hidden)?.contentDocument?.querySelector('.pdf-page canvas')","explicit resume restores both books and active PDF");
  await evaluate("(()=>{const w=[...document.querySelectorAll('#workspacePanes iframe')].find(f=>!f.hidden).contentWindow;w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}))})()");
  await expect("!document.getElementById('workspaceBar').hidden","resumed reader header");
  await evaluate("[...document.querySelectorAll('.workspace-tab-close')][1].click()");
  await expect("document.querySelectorAll('#workspacePanes iframe').length===1 && document.querySelector('#workspacePanes iframe')?.contentDocument?.querySelector('#text p') && document.querySelector('#workspaceTools [data-reader-control=\"readerTools\"]')","close restored PDF with save");
  await evaluate("document.querySelector('#workspaceTools [data-reader-control=\"readerTools\"]').click()");
  await expect("[...document.querySelector('#workspacePanes iframe').contentDocument.querySelectorAll('#panelBody button')].some(b=>b.textContent==='Запланировать чтение')","reader planning action available");
  await evaluate("[...document.querySelector('#workspacePanes iframe').contentDocument.querySelectorAll('#panelBody button')].find(b=>b.textContent==='Запланировать чтение').click()");
  await expect("location.pathname==='/ebook' && document.getElementById('workspacePlan').open && !document.getElementById('workspacePlanSubmit').disabled && document.querySelectorAll('#workspacePanes iframe').length===1","reader planning opens without leaving the book");
  await evaluate("document.getElementById('workspaceNewPlan').value='Reader quick plan';document.getElementById('workspacePlanTask').value='Read quick session';document.getElementById('workspacePlanForm').requestSubmit()");
  await expect("!document.getElementById('workspacePlan').open && document.getElementById('workspaceStatus').textContent.includes('Reader quick plan') && location.pathname==='/ebook'","quick session saved and reader stays open");
  await evaluate("document.querySelector('#workspaceTools [data-reader-control=\"readerTools\"]').click()".replaceAll('\\\\','\\'));
  await evaluate("[...document.querySelector('#workspacePanes iframe').contentDocument.querySelectorAll('#panelBody button')].find(b=>b.textContent==='Запланировать чтение').click()");
  await expect("document.getElementById('workspacePlan').open && !document.getElementById('workspacePlanFull').disabled","reopen quick plan");
  await click('workspacePlanFull');
  await expect("location.pathname==='/' && planList().some(p=>p.title==='Reader quick plan'&&p.tasks.some(t=>t.title==='Read quick session'))","full planner opens with persisted quick session");
 await expect("location.pathname==='/' && document.querySelector('#nav button')",'leave workspace after saves');
  await evaluate("(()=>{document.querySelector('#nav [data-section=all]').click();document.querySelector('#libraryTabs [data-section=courses]').click();const q=document.getElementById('q');q.value='Example course';q.dispatchEvent(new Event('input',{bubbles:true}))})()");
  await expect("document.querySelector('#items a.name')?.textContent==='Example course'","course visible in library");
  await evaluate("document.querySelector('#items a.name').click()");
  await expect("document.querySelector('.course-overview') && document.querySelectorAll('.course-material').length===2 && document.querySelector('.course-overview').textContent.includes('Прогресс курса · вручную')","course overview groups existing files and distinguishes manual progress");
  await evaluate("[...document.querySelectorAll('.course-material')].find(x=>x.textContent.includes('Lesson 1')).querySelector('[aria-label=\"Добавить этап\"]').click()");
  await expect("document.getElementById('taskDialog').open && document.getElementById('taskLesson').value==='Courses/Fixture/Example course/Lessons/Lesson 1.fb2'","course task editor preselects actual lesson");
  await evaluate("document.getElementById('taskForm').requestSubmit()");
  await expect("document.querySelector('.course-overview').textContent.includes('Этапы обучения: 0 из 1') && document.querySelector('.course-overview [aria-label^=\"Продолжить:\"]')","course task links to continue");
  await evaluate("document.querySelector('.course-overview [aria-label=\"Планы и задания\"]').click()");
  await expect("document.querySelector('.course-body').textContent.includes('Изучить: Lesson 1.fb2')","course plans show linked lesson");
  await evaluate("document.querySelector('.course-overview [aria-label=\"Блокнот\"]').click()");
  await expect("document.querySelector('.course-body').textContent.includes('0 записей в материалах курса')","course notebook limits entries to course");
  await evaluate("document.querySelector('.course-overview [aria-label^=\"Продолжить:\"]').click()");
  await expect("location.pathname==='/ebook' && document.querySelector('#workspacePanes iframe')?.contentDocument?.querySelector('#text p')","course continue opens lesson reader");
  await evaluate("(()=>{const w=document.querySelector('#workspacePanes iframe').contentWindow;w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}))})()");
  await click('workspaceLibrary');
  await expect("location.pathname==='/' && document.querySelector('.course-overview') && document.getElementById('heading').textContent==='Example course'","return to course after reading");
 await go('/reader?path=Books%2Fsample.pdf&at=3#find=Selectable%20PDF%20fixture');
 await expect("[...document.querySelectorAll('#workspacePanes iframe')].some(f=>{const h=f.contentWindow.CSS.highlights.get('libra-search-hit');return h&&[...h][0]?.toString()==='Selectable PDF fixture'})","workspace forwards PDF search fragment");
 await expect("!location.hash","search query removed from workspace address");
 await evaluate("(()=>{const w=document.querySelector('#workspacePanes iframe').contentWindow;w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}))})()");
 await click('workspaceLibrary');
 await expect("location.pathname==='/' && document.getElementById('nav')","return after PDF search");
 // Synthetic catalog stress test: real Chromium DOM; no extra files or index requests.
  await evaluate("(()=>{setMode('all');const fixture=data.find(r=>r.path==='Books/long.fb2');for(let i=1;i<=2000;i++){const id='stress-'+i,r={...fixture,id,title:'Stress book '+String(i).padStart(4,'0'),author:'Fixture',path:'Books/Stress/'+id+'.fb2',customCover:false,tags:[],collections:[]};data.push(r);catalogById.set(id,r)}$('q').value='Stress book';$('q').dispatchEvent(new Event('input',{bubbles:true}));$('tableBtn').click()})()");
  await expect("document.querySelectorAll('#items article').length===100 && document.getElementById('items').getAttribute('aria-rowcount')==='2001' && document.getElementById('catalogPageStatus').textContent==='1–100 из 2000'","large catalog bounded table and total");
  await evaluate("document.getElementById('bulkToggle').click();document.getElementById('bulkPage').click();document.getElementById('catalogNext').click();document.getElementById('bulkPage').click()");
  await expect("document.getElementById('bulkCount').textContent==='Выбрано: 200' && document.querySelectorAll('#items .bulk-check:checked').length===100 && document.getElementById('bulkAll').disabled && document.querySelector('#items article').getAttribute('aria-rowindex')==='102'","bulk selection across pages and correct table indexes");
  await evaluate("document.getElementById('bulkToggle').click();document.getElementById('catalogPageNumber').value='20';document.getElementById('catalogPageForm').requestSubmit()");
  await expect("document.getElementById('catalogPageStatus').textContent==='1901–2000 из 2000' && document.getElementById('catalogNext').disabled && document.querySelector('#items article:last-child .name').textContent==='Stress book 2000'","jump to final page");
  await evaluate("document.getElementById('gridBtn').click()");
  await expect("document.querySelectorAll('#items article').length===100 && document.getElementById('catalogPageNumber').value==='20'","shelf keeps page and bounded cards");
  await evaluate("document.getElementById('listBtn').click()");
  await expect("document.querySelectorAll('#items article').length===100 && document.getElementById('catalogPageNumber').value==='20'","tree keeps page and bounded cards");
  await evaluate("(()=>{const q=document.getElementById('q');q.value='Stress book 2000';q.dispatchEvent(new Event('input',{bubbles:true}))})()");
  await expect("document.querySelectorAll('#items article').length===1 && document.querySelector('#items .name').textContent==='Stress book 2000' && document.getElementById('catalogPager').hidden","search covers entire catalog and resets page");
  await evaluate("(()=>{chosenGroup='';chosenTag='';setMode('collections')})()");
  await expect("document.querySelectorAll('#items article').length===100 && document.querySelector('[aria-label=\"Страницы коллекции\"] [role=status]').textContent.startsWith('1–100 из ')","large collection bounds card rendering");
  await evaluate("document.querySelector('[aria-label=\"Следующая страница коллекции\"]').click()");
  await expect("document.querySelectorAll('#items article').length===100 && document.querySelector('[aria-label=\"Страницы коллекции\"] [role=status]').textContent.startsWith('101–200 из ')","collection next page");
  await evaluate("(()=>{for(let i=data.length-1;i>=0;i--)if(data[i].id.startsWith('stress-')){catalogById.delete(data[i].id);data.splice(i,1)}$('q').value='';setMode('dashboard')})()");
 // Reflow at an effective 320 CSS-pixel viewport; no actual browser-zoom claim.
 await cdp('Emulation.setDeviceMetricsOverride',{width:320,height:568,deviceScaleFactor:1,mobile:false});
 async function dialogBounds(id){
  const check="(()=>{const d=document.getElementById("+JSON.stringify(id)+");if(!d?.open)return false;const r=d.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+.5&&r.top>=0&&r.bottom<=innerHeight+.5&&d.scrollWidth<=d.clientWidth+2})()";
  await expect(check,id+' reflows within 320px');
 }
 await click('globalSearchBtn');await dialogBounds('globalSearchDialog');await click('globalSearchClose');
 await click('settingsBtn');await dialogBounds('settings');
 await evaluate("document.getElementById('settings').scrollTop=document.getElementById('settings').scrollHeight");
 await expect("document.getElementById('settingsNotice').getBoundingClientRect().bottom<=document.getElementById('settings').getBoundingClientRect().bottom+2","settings content reachable by scrolling");
 await click('settingsClose');
 await evaluate("openDetail(catalogByPath.get('Books/long.fb2'))");await dialogBounds('detail');await expect("$('detail').matches(':modal')","narrow details remain modal");await click('detailClose');
 await evaluate("editPlan(null)");await dialogBounds('planDialog');
 await evaluate("document.querySelector('#planDialog .date-trigger').click()");
 await expect("(()=>{const p=document.querySelector('#planDialog .date-popup:popover-open');if(!p)return false;const r=p.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+.5&&r.top>=0&&r.bottom<=innerHeight+.5})()","date picker fits short narrow viewport");
 await evaluate("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
 await expect("document.getElementById('planDialog').open&&!document.querySelector('#planDialog .date-popup:popover-open') && document.activeElement.classList.contains('date-trigger')","date escape leaves parent dialog open");
 await click('planCancel');
 await evaluate("editTask(planList()[0],null)");await dialogBounds('taskDialog');await click('taskCancel');
 await cdp('Emulation.setDeviceMetricsOverride',{width:320,height:568,deviceScaleFactor:1,mobile:true});
 await cdp('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:1});
 await expect("matchMedia('(pointer:coarse)').matches","touch emulation produces coarse pointer media query");
 await expect("[...document.querySelectorAll('#nav button')].every(b=>b.getBoundingClientRect().height>=44 && b.getBoundingClientRect().width>=44)","coarse pointer navigation targets are at least 44px in both dimensions");
 await cdp('Emulation.setTouchEmulationEnabled',{enabled:false});
 await cdp('Emulation.clearDeviceMetricsOverride');
 // Real empty library with a separate origin, config and SQLite state.
 const emptyRoot=path.join(tmp,'empty-library'),emptyPortFile=path.join(tmp,'empty-port');
 await fs.mkdir(path.join(emptyRoot,'Books'),{recursive:true});await fs.mkdir(path.join(emptyRoot,'Courses'));
 launch('python3',['-c',`import os,json,server
from pathlib import Path
from http.server import ThreadingHTTPServer
http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
port=http.server_address[1]
server.CONFIG.parent.mkdir(parents=True)
server.CONFIG.write_text(json.dumps({'base':os.environ['LIBRA_TEST_ROOT'],'port':port,'instance':'empty-browser-fixture'}))
server.refresh()
Path(os.environ['LIBRA_TEST_PORT']).write_text(str(port))
http.serve_forever()`],{env:{...env,XDG_STATE_HOME:path.join(tmp,'empty-state'),XDG_CONFIG_HOME:path.join(tmp,'empty-config'),LIBRA_TEST_ROOT:emptyRoot,LIBRA_TEST_PORT:emptyPortFile},cwd:app});
 const emptyPort=await waitFor(async()=>Number(await fs.readFile(emptyPortFile,'utf8')),'empty fixture server');
 await cdp('Page.navigate',{url:'http://127.0.0.1:'+emptyPort+'/'});
 await expect("data.length===0 && document.querySelector('.empty-library-guide') && document.getElementById('heading').textContent==='Главная'","fresh empty library shows onboarding");
 await evaluate("setMode('all')");
 await expect("document.querySelector('.empty-library-guide').textContent.includes('library --refresh') && document.getElementById('catalogPager').hidden","empty catalog explains adding files");
 await evaluate("[...document.querySelectorAll('.empty-library-guide button')].find(b=>b.textContent==='Настройки библиотеки').click()");
 await expect("document.getElementById('settings').open && document.getElementById('dataRoot').textContent.includes('empty-library')","empty onboarding opens actual library settings");
 await click('settingsClose');
 await evaluate("[...document.querySelectorAll('.empty-library-guide button')].find(b=>b.textContent==='Открыть папки').click()");
 await expect("mode==='folders' && document.getElementById('folderbar').hidden===false","empty onboarding opens folder browser");
 await evaluate("setMode('notebook')");
 await expect("document.getElementById('items').textContent.includes('Нет записей.')","fresh empty notebook");
 await evaluate("setMode('planner')");
 await expect("document.querySelector('.calendar-grid') && planList().length===0","empty planner calendar remains available");
 await fs.writeFile(path.join(emptyRoot,'Books','new.fb2'),'<FictionBook><description><title-info><book-title>New fixture</book-title></title-info></description><body><section><p>First book</p></section></body></FictionBook>');
 await evaluate("setMode('all');$('catalogRefresh').click()");
 await expect("data.some(r=>r.path==='Books/new.fb2') && mode==='all'","graphical catalog refresh indexes newly added source file");
 await evaluate("$('q').value='new';$('q').dispatchEvent(new Event('input',{bubbles:true}))");
 await expect("document.querySelector('#items .name')?.textContent==='new'","newly indexed book accessible through catalog search");
 // Isolated real five-book catalog; test replacement while prepareExit is delayed.
 for(let i=1;i<=4;i++)await fs.writeFile(path.join(emptyRoot,'Books','replace-'+i+'.fb2'),'<FictionBook><body><section><p>Replacement fixture '+i+'</p></section></body></FictionBook>');
 await evaluate("$('catalogRefresh').click()");
 await expect("data.filter(r=>r.path.startsWith('Books/')).length===5","five replacement fixtures indexed");
 await evaluate("location.href='/ebook?path='+encodeURIComponent('Books/new.fb2')");
 await expect("document.querySelectorAll('#workspacePanes iframe').length===1 && document.querySelector('#workspacePanes iframe')?.contentDocument?.querySelector('#text p')","replacement workspace ready");
 for(let i=1;i<=3;i++){
  await click('workspaceAdd');
  await evaluate("document.querySelector('#workspaceResults [data-path=\"Books/replace-"+i+".fb2\"]').click()");
 }
 await expect("document.querySelectorAll('#workspacePanes iframe').length===4 && [...document.querySelectorAll('#workspacePanes iframe')].every(f=>typeof f.contentWindow.libraReaderPrepareExit==='function' && f.contentDocument.querySelector('#text p'))","four real tabs ready");
 await click('workspaceAdd');
 await evaluate("document.querySelector('#workspaceResults [data-path=\"Books/replace-4.fb2\"]').click()");
 await expect("!document.getElementById('workspaceReplace').hidden && document.querySelectorAll('#workspaceReplace button').length===5","replacement choices offered");
 await evaluate("(()=>{const f=document.querySelector('#workspacePanes iframe');f.contentWindow.libraReaderPrepareExit=()=>new Promise(resolve=>window.releaseReplacement=resolve);document.querySelector('#workspaceReplace button').click()})()");
 await expect("document.getElementById('workspacePicker').getAttribute('aria-busy')==='true' && document.getElementById('workspacePicker').open && document.getElementById('workspacePickerClose').disabled && document.getElementById('workspaceQuery').disabled && [...document.querySelectorAll('#workspacePicker button')].every(b=>b.disabled) && typeof releaseReplacement==='function'","replacement locks picker throughout delayed save");
 await evaluate("(()=>{const p=document.getElementById('workspacePicker'),e=new Event('cancel',{cancelable:true});p.dispatchEvent(e);if(!e.defaultPrevented)throw Error('Escape could cancel in-flight replacement');document.getElementById('workspacePickerClose').click();document.getElementById('workspaceQuery').dispatchEvent(new Event('input',{bubbles:true}));if(!p.open||document.getElementById('workspaceReplace').hidden||document.querySelectorAll('#workspacePanes iframe').length!==4)throw Error('replacement choice changed during save');releaseReplacement(false);window.releaseReplacement=null})()");
 await expect("document.getElementById('workspacePicker').getAttribute('aria-busy')==='false' && document.getElementById('workspacePicker').open && document.querySelectorAll('#workspacePanes iframe').length===4 && ![...document.querySelectorAll('#workspacePanes iframe')].some(f=>new URL(f.src).searchParams.get('path')==='Books/replace-4.fb2') && !document.getElementById('workspacePickerClose').disabled && !document.getElementById('workspaceQuery').disabled","failed save unlocks picker without replacing book");
 await evaluate("document.querySelector('#workspaceReplace button').click()");
 await expect("document.getElementById('workspacePicker').getAttribute('aria-busy')==='true' && typeof releaseReplacement==='function'","replacement retry pending");
 await evaluate("releaseReplacement(true)");
 await expect("document.getElementById('workspacePicker').getAttribute('aria-busy')==='false' && !document.getElementById('workspacePicker').open && document.querySelectorAll('#workspacePanes iframe').length===4 && [...document.querySelectorAll('#workspacePanes iframe')].some(f=>new URL(f.src).searchParams.get('path')==='Books/replace-4.fb2') && ![...document.querySelectorAll('#workspacePanes iframe')].some(f=>new URL(f.src).searchParams.get('path')==='Books/new.fb2')","successful replacement opens only selected book");
 assert.deepEqual(errors,[],'no uncaught browser errors');
 console.log('Chromium: animated sidebar, centered dashboard, mobile overlay, FB2 reading, typography, bookmarks, annotations, reopening and exact quote navigation, PDF zoom/annotation fixture, centered controls, reader navigation, popup sides, metadata, collections, full-text search and global notebook passed.');
}catch(e){await diagnose();for(const p of children)console.error(p.log());throw e}
finally{ws?.close();for(const p of children)p.kill();await sleep(200);await fs.rm(tmp,{recursive:true,force:true,maxRetries:4})}
