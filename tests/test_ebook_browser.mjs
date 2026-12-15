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
let ws;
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
 let seq=0;const inflight=new Map(),errors=[];
 ws.addEventListener('message',e=>{
   const m=JSON.parse(e.data);if(m.id){const p=inflight.get(m.id);if(p){inflight.delete(m.id);m.error?p.reject(Error(m.error.message)):p.resolve(m.result)}}
   if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);
 });
 function cdp(method,params={}){return new Promise((resolve,reject)=>{const id=++seq;inflight.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}))})}
 await cdp('Runtime.enable');await cdp('Page.enable');await cdp('Page.bringToFront');await cdp('Emulation.setFocusEmulationEnabled',{enabled:true});
 async function evaluate(expression){
   const r=await cdp('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
   if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);
   return r.result.value;
 }
 async function go(route){await cdp('Page.navigate',{url:url+route})}
 async function expect(expr,label){return waitFor(()=>evaluate(expr),label)}
 async function click(id){await evaluate("document.getElementById("+JSON.stringify(id)+").click()")}
 async function show(){await evaluate(`(()=>{const s=document.getElementById('stage');s.dispatchEvent(new PointerEvent('pointerdown',{clientX:400,clientY:300}));s.dispatchEvent(new MouseEvent('click',{button:0,clientX:400,clientY:300,bubbles:true}));return true})()`)}
 async function state(route){return (await fetch(url+route)).json()}
 const ebookState='/ebook/state?path=Books%2Flong.fb2',pdfState='/reader/state?path=Books%2Fsample.pdf';
 await go('/');
 await expect("document.querySelector('#nav button')!==null",'library initialized');
 // Dashboard and heading share a centered reading-width column in both sidebar states.
 const centered="(()=>{const s=document.querySelector('.sidebar').getBoundingClientRect(),sh=document.querySelector('.shell').getBoundingClientRect(),d=document.querySelector('.dashboard').getBoundingClientRect(),h=document.querySelector('.top').getBoundingClientRect();return Math.abs((d.left+d.right)/2-(s.right+sh.right)/2)<1 && Math.abs(h.left-d.left)<1 && Math.abs(h.right-d.right)<1})()";
 await expect(centered,'expanded dashboard centered');
 const motion=await evaluate(`(async()=>{const shell=document.querySelector('.shell'),side=document.querySelector('.sidebar'),before=side.getBoundingClientRect().width;document.getElementById('menu').click();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));const animations=shell.getAnimations();return {before,width:side.getBoundingClientRect().width,transition:animations.some(a=>a.transitionProperty==='grid-template-columns')}})()`);
 assert(motion.transition,'sidebar width transition is running');
 assert(motion.width>48&&motion.width<=motion.before,'intermediate sidebar width');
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
 const rect=await evaluate("(()=>{const r=document.getElementById('themeTop').getBoundingClientRect();return [r.width,r.height]})()");
 assert.equal(rect[0],rect[1],'collapsed buttons must be square');
 await evaluate("document.querySelector('#nav button[aria-label=\"Библиотека\"]').click()");
 await evaluate("(()=>{const q=document.getElementById('q');q.value='long';q.dispatchEvent(new Event('input',{bubbles:true}))})()");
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
 await evaluate("document.querySelector('#text a').click()");
 await expect("document.getElementById('text').textContent.includes('Second section.')",'internal FB2 footnote');
 await evaluate("document.querySelector('.book-return-link').click()");
 await expect("document.getElementById('text').dataset.annotationUnit==='0'",'return from footnote');
 // Select a real FB2 text range, save a quote, then verify the same anchor after reflow.
 await expect("document.body.dataset.annotationsReady==='true' && CSS.highlights.has('libra-quote-yellow')",'annotation loaded');
 await evaluate(`(()=>{const n=document.querySelector('#text p').firstChild;const r=new Range();r.setStart(n,0);r.setEnd(n,Math.min(12,n.length));const s=getSelection();s.removeAllRanges();s.addRange(r);document.getElementById('stage').dispatchEvent(new PointerEvent('pointerup',{button:0,bubbles:true}));})()`);
 await expect("!document.querySelector('.annotation-menu').hidden",'selection menu');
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
 await click('close');
 await click('appearanceBtn');
 await evaluate("[...document.querySelectorAll('#panelBody button')].find(x=>x.textContent==='Белая').click()");
 await expect("document.documentElement.dataset.theme==='white'",'theme switch');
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
 await evaluate("document.querySelector('#sheet .pdf-internal-link').click()");
 await waitFor(async()=> (await state(pdfState)).page===3,'PDF internal destination');
 await evaluate("document.querySelector('.book-return-link').click()");
 await waitFor(async()=> (await state(pdfState)).page===7,'return from PDF internal link');
 await click('library');
 await expect("location.pathname==='/' && document.getElementById('nav').childElementCount>0",'return before discovery');
 async function section(label){await evaluate("document.querySelector('#nav button[aria-label='+JSON.stringify("+JSON.stringify(label)+")+']').click()")}
 await expect("document.querySelector('details.dashsection[open]')!==null",'dashboard categories');
 await evaluate("document.querySelector('details.dashsection summary').click()");
 await expect("!document.querySelector('details.dashsection').open && localStorage.getItem('libra-dashboard:Продолжить')==='closed'",'dashboard collapsed and persisted');
 await section('Коллекции');
 await expect("document.querySelector('input[aria-label=\"Название коллекции\"]')!==null",'collection view');
 await evaluate("(()=>{document.querySelector('input[aria-label=\"Название коллекции\"]').value='Учёба';[...document.querySelectorAll('#items button')].find(x=>x.textContent==='Создать').click()})()");
 await expect("[...document.querySelectorAll('.feature-filters button')].some(x=>x.textContent==='Учёба · 0')",'collection created');
 await evaluate("[...document.querySelectorAll('.feature-filters button')].find(x=>x.textContent==='Все материалы').click()");
 await evaluate("[...document.querySelectorAll('#items article')].find(x=>x.querySelector('.name')?.textContent==='long').querySelector('[aria-label=\"Подробности\"]').click()");
 await expect("document.getElementById('detail').open && !document.getElementById('editMetadata') && document.querySelector('#metadataHost .inline-edit')",'direct metadata fields');
 await evaluate("document.getElementById('note').value='Automatically saved book note';document.getElementById('note').dispatchEvent(new Event('input',{bubbles:true}));document.getElementById('detailTitle').click()");
 await evaluate("(()=>{const i=document.querySelector('#detailTitle input');i.value='Edited fixture';i.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))})()");
 await expect("document.getElementById('detailTitle').textContent==='Edited fixture'",'title saved directly');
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
 await evaluate("document.querySelector('#items .favorite-action').click()");
 await evaluate("saveQueue");
 await section('Дашборд');
 await expect("[...document.querySelectorAll('.dashsection')].find(x=>x.querySelector('h2')?.textContent==='Избранное')?.querySelector('.name')?.textContent==='Edited fixture'",'dashboard favorites');
 await evaluate("[...document.querySelectorAll('.dashsection')].find(x=>x.querySelector('h2')?.textContent==='Избранное').querySelector('.favorite-action').click()");
 await evaluate("saveQueue");
 await expect("[...document.querySelectorAll('.dashsection')].find(x=>x.querySelector('h2')?.textContent==='Избранное')?.querySelector('.empty')!==null",'dashboard favorite removal');
 await section('Поиск по тексту');
 await expect("[...document.querySelectorAll('#items button')].some(x=>x.textContent==='Обновить индекс'&&!x.disabled)",'index available');
 await evaluate("[...document.querySelectorAll('#items button')].find(x=>x.textContent==='Обновить индекс').click()");
 await expect("[...document.querySelectorAll('#items .meta')].some(x=>x.textContent.includes('2 / 2 обработано'))",'text index completed');
 await evaluate("(()=>{document.querySelector('input[aria-label=\"Поиск по содержимому\"]').value='Second section.';[...document.querySelectorAll('#items button')].find(x=>x.textContent==='Найти').click()})()");
 await expect("document.querySelector('.search-hit .name')?.textContent==='Edited fixture'",'full text result');
 await evaluate("document.querySelector('.search-hit .name').click()");
 await expect("location.pathname==='/ebook' && document.getElementById('text').textContent.includes('Second section.')",'search opens chapter');
 await waitFor(async()=> (await state(ebookState)).position.chapter===1,'search target saved');
 await click('library');
 await expect("location.pathname==='/' && document.getElementById('nav').childElementCount>0",'return before global notebook');
 await section('Блокнот');
 await expect("[...document.querySelectorAll('.global-note')].some(x=>x.textContent.includes('Test note'))",'global notebook loaded');
 await evaluate("document.querySelector('.global-color-dot[data-color=mint]').click()");
 await expect("document.querySelector('.global-color-dot[data-color=mint]').getAttribute('aria-pressed')==='true' && [...document.querySelectorAll('.global-note')].every(x=>x.querySelector('.global-quote'))",'color filter');
 await evaluate("[...document.querySelectorAll('.feature-filters button')].find(x=>x.textContent.startsWith('Закладки')).click()");
 await expect("[...document.querySelectorAll('.global-note button')].some(x=>x.textContent==='Добавить запись')",'bookmark note action');
 await evaluate("[...document.querySelectorAll('.global-note button')].find(x=>x.textContent==='Добавить запись').click()");
 await evaluate("(()=>{const f=document.querySelector('.bookmark-note-form');f.querySelector('textarea').value='Bookmark comment';f.querySelector('button').click()})()");
 await expect("[...document.querySelectorAll('.global-note')].some(x=>x.textContent.includes('Bookmark comment'))",'bookmark comment saved');
 const downloads=path.join(tmp,'downloads');await fs.mkdir(downloads);
 await cdp('Page.setDownloadBehavior',{behavior:'allow',downloadPath:downloads});
 await evaluate("[...document.querySelectorAll('#items button')].find(x=>x.textContent==='Экспорт Markdown').click()");
 const markdown=await waitFor(async()=>fs.readFile(path.join(downloads,'libra-notebook.md'),'utf8'),'Markdown export');
 assert(markdown.includes('Bookmark comment')&&markdown.includes('Test note'),'export contains all kinds despite active filter');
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
 // Cycle settings live in Settings, and calendar periods follow cycles instead of months.
 await expect("!document.querySelector('.calendar-grid.with-cycles') && !document.querySelector('#items .cycle-settings')",'ordinary calendar default');
 await click('settingsBtn');
 await evaluate("(()=>{const s=document.querySelector('#calendarSettings select');s.value='cycle';s.dispatchEvent(new Event('change'))})()");
 await evaluate("document.querySelector('#calendarSettings .date-trigger').click()");
 await expect("document.querySelector('#calendarSettings .date-popup:popover-open') && [...document.querySelectorAll('#calendarSettings .date-day:not(:disabled)')].every(b=>new Date(b.dataset.date).getUTCDay()===1)",'themed calendar allows only Mondays');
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
 assert.deepEqual(errors,[],'no uncaught browser errors');
 console.log('Chromium: animated sidebar, centered dashboard, mobile overlay, FB2 reading, typography, bookmarks, annotations, reopening and exact quote navigation, PDF zoom/annotation fixture, centered controls, reader navigation, popup sides, metadata, collections, full-text search and global notebook passed.');
}catch(e){for(const p of children)console.error(p.log());throw e}
finally{ws?.close();for(const p of children)p.kill();await sleep(200);await fs.rm(tmp,{recursive:true,force:true,maxRetries:4})}
