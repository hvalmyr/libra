// Real official PDF.js in the installed application, via Chromium CDP.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

const [url,mode]=process.argv.slice(2);
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(url));
assert(['advance','restore'].includes(mode));
const tmp=await fs.mkdtemp(path.join(os.tmpdir(),'libra-real-browser-'));
const chrome=process.env.CHROME_BIN||['google-chrome','chromium','chromium-browser'].find(x=>spawnSync('which',[x]).status===0);
assert(chrome,'Chromium required');
let browser,ws,logs='';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function waitFor(fn,label,timeout=45000){
 const end=Date.now()+timeout;let error;
 while(Date.now()<end){try{const result=await fn();if(result)return result}catch(e){error=e}await sleep(150)}
 throw Error('Timed out: '+label+(error?' ('+error.message+')':''));
}
try{
 // Test-only flags in isolated CI browser; the installed launcher does not use them.
 browser=spawn(chrome,['--headless=new','--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--no-proxy-server','--remote-debugging-port=0','--user-data-dir='+tmp,'--window-size=1280,900','about:blank'],{stdio:['ignore','pipe','pipe']});
 browser.stdout.on('data',x=>logs+=x);browser.stderr.on('data',x=>logs+=x);browser.on('error',e=>logs+=e.message);
 const port=await waitFor(async()=>Number((await fs.readFile(path.join(tmp,'DevToolsActivePort'),'utf8')).split('\n')[0]),'browser startup');
 const target=await waitFor(async()=> (await (await fetch('http://127.0.0.1:'+port+'/json/list')).json()).find(x=>x.type==='page'),'page');
 ws=new WebSocket(target.webSocketDebuggerUrl);
 await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true})});
 let seq=0;const inflight=new Map();
 ws.addEventListener('message',e=>{const m=JSON.parse(e.data);if(m.id&&inflight.has(m.id)){const p=inflight.get(m.id);inflight.delete(m.id);m.error?p.reject(Error(m.error.message)):p.resolve(m.result)}});
 function cdp(method,params={}){return new Promise((resolve,reject)=>{const id=++seq;inflight.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}))})}
 await cdp('Runtime.enable');await cdp('Page.enable');
 async function evaluate(expression){
  const r=await cdp('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
  if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);
  return r.result.value;
 }
 const reader=expr=>'(()=>{const f=document.querySelector("#workspacePanes iframe:not([hidden])");const d=f?.contentDocument;if(!d)return false;return ('+expr+')})()';
 await cdp('Page.navigate',{url:url+'/libra-desktop'});
 await waitFor(()=>evaluate('document.querySelector("#nav button")!==null'),'installed library');
 await cdp('Page.navigate',{url:url+'/reader?path=Books%2Freal.pdf'});
 async function verifyPage(word){
  const text='Libra real PDF '+word+' page';
  await waitFor(()=>evaluate(reader('d.querySelector(".textLayer")?.textContent.includes('+JSON.stringify(text)+')')),'real PDF.js text '+word);
  await waitFor(()=>evaluate(reader('(()=>{const c=d.querySelector(".pdf-page canvas");if(!c||!c.width||!c.height)return false;const a=c.getContext("2d").getImageData(0,0,c.width,c.height).data;let dark=0;for(let i=0;i<a.length;i+=4)if(a[i]<80&&a[i+1]<80&&a[i+2]<80&&a[i+3]>200&&++dark>100)return true;return false})()')),'real rendered glyph pixels '+word);
  assert(await evaluate(reader('(()=>{const t=[...d.querySelectorAll(".textLayer span")].find(n=>n.textContent.includes('+JSON.stringify(text)+'));if(!t||!t.firstChild)return false;const r=d.createRange();r.selectNodeContents(t);const s=d.getSelection();s.removeAllRanges();s.addRange(r);const value=s.toString();s.removeAllRanges();return value.includes('+JSON.stringify(text)+')})()')),'selectable PDF text');
 }
 await verifyPage(mode==='advance'?'first':'second');
 if(mode==='advance'){
  await evaluate(reader('(()=>{const stage=d.getElementById("stage");stage.dispatchEvent(new f.contentWindow.PointerEvent("pointerdown",{clientX:400,clientY:300}));stage.dispatchEvent(new f.contentWindow.MouseEvent("click",{button:0,clientX:400,clientY:300,bubbles:true}));return true})()'));
  await waitFor(()=>evaluate(reader('!d.getElementById("toolbar").classList.contains("off")')),'reader controls');
  await evaluate(reader('(()=>{const slider=d.getElementById("menuProgress");slider.value="2";slider.dispatchEvent(new f.contentWindow.Event("input",{bubbles:true}));slider.dispatchEvent(new f.contentWindow.Event("change",{bubbles:true}));return true})()'));
  await verifyPage('second');
  await waitFor(async()=> (await (await fetch(url+'/reader/state?path=Books%2Freal.pdf')).json()).page===2,'persisted page 2');
 }
 console.log('Official PDF.js: actual canvas and selectable text verified ('+mode+')');
}catch(e){console.error(logs);throw e}
finally{ws?.close();if(browser){browser.kill();await sleep(300)}await fs.rm(tmp,{recursive:true,force:true,maxRetries:5})}
