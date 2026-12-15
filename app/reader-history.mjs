// Session-local history of explicit reader jumps, independent of browser history.
export class JumpHistory{
 constructor({capture,restore,equal,changed=()=>{},error=()=>{},limit=50}){Object.assign(this,{capture,restore,equal,changed,error,limit});this.back=[];this.forward=[];this.busy=false}
 push(stack,position){if(!position)return;if(stack.length&&this.equal(stack.at(-1),position))return;stack.push(position);if(stack.length>this.limit)stack.shift()}
 async perform(fn){
  if(this.busy)return false;
  const from=this.capture();if(!from)return false;
  this.busy=true;this.changed();
  try{return await fn(from)}catch(e){this.error(e);return false}finally{this.busy=false;this.changed()}
 }
 async jump(fn){
  return this.perform(async from=>{
   if(await fn()===false)return false;
   const to=this.capture();if(!to||this.equal(from,to))return false;
   this.push(this.back,from);this.forward.length=0;return true
  })
 }
 async move(direction){
  const source=direction==='back'?this.back:this.forward,target=direction==='back'?this.forward:this.back;
  return this.perform(async from=>{
   const to=source.at(-1);if(!to)return false;
   if(await this.restore(to)===false)return false;
   source.pop();if(!this.equal(from,to))this.push(target,from);return true
  })
 }
}
export function attachJumpHistory(options){
 const box=document.createElement('div');box.className='book-history';box.hidden=true;box.setAttribute('role','group');box.setAttribute('aria-label','История переходов');
 const back=document.createElement('button'),forward=document.createElement('button');
 back.type=forward.type='button';back.className='book-return-link';forward.className='book-forward-link';
 back.textContent='← Назад к тексту';forward.textContent='Вперёд →';back.title='Предыдущее место чтения';forward.title='Следующее место чтения';
 box.append(back,forward);document.body.append(box);
 const history=new JumpHistory({...options,changed:()=>{refresh();window.dispatchEvent(new Event('libra-reading-jump'))}});
 function refresh(){back.hidden=!history.back.length;forward.hidden=!history.forward.length;box.hidden=back.hidden&&forward.hidden;back.disabled=forward.disabled=history.busy}
 back.onclick=()=>history.move('back');forward.onclick=()=>history.move('forward');refresh();
 return history
}
