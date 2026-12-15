// Study tools: editable text conversion, portable Anki export, local cards and links.
const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n};
const btn=(text,fn,cls='study-tool-button')=>{const b=el('button',text,cls);b.type='button';b.onclick=fn;return b};
const substitutions={
 'α':'\\alpha','β':'\\beta','γ':'\\gamma','δ':'\\delta','ε':'\\varepsilon','ζ':'\\zeta','η':'\\eta','θ':'\\theta','ι':'\\iota','κ':'\\kappa','λ':'\\lambda','μ':'\\mu','ν':'\\nu','ξ':'\\xi','π':'\\pi','ρ':'\\rho','σ':'\\sigma','τ':'\\tau','υ':'\\upsilon','φ':'\\varphi','χ':'\\chi','ψ':'\\psi','ω':'\\omega','Γ':'\\Gamma','Δ':'\\Delta','Θ':'\\Theta','Λ':'\\Lambda','Ξ':'\\Xi','Π':'\\Pi','Σ':'\\Sigma','Φ':'\\Phi','Ψ':'\\Psi','Ω':'\\Omega',
 '∞':'\\infty','≤':'\\le','≥':'\\ge','≠':'\\ne','≈':'\\approx','≡':'\\equiv','∈':'\\in','∉':'\\notin','⊂':'\\subset','⊆':'\\subseteq','∪':'\\cup','∩':'\\cap','∅':'\\varnothing','∀':'\\forall','∃':'\\exists','¬':'\\neg','∧':'\\land','∨':'\\lor','→':'\\to','↔':'\\leftrightarrow','⇒':'\\Rightarrow','⇔':'\\Leftrightarrow','∑':'\\sum','∏':'\\prod','∫':'\\int','∂':'\\partial','∇':'\\nabla','×':'\\times','÷':'\\div','·':'\\cdot','±':'\\pm','−':'-','∝':'\\propto','∘':'\\circ','ℕ':'\\mathbb{N}','ℤ':'\\mathbb{Z}','ℚ':'\\mathbb{Q}','ℝ':'\\mathbb{R}','ℂ':'\\mathbb{C}','…':'\\ldots'
};
const sup='⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ',supPlain='0123456789+-=()ni',sub='₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎',subPlain='0123456789+-=()';
export function textToLatex(text){
 const value=String(text).slice(0,4000).trim();let out='',warnings=[];
 for(let i=0;i<value.length;i++){
  const c=value[i],isSup=sup.includes(c),isSub=sub.includes(c);
  if(isSup||isSub){const set=isSup?sup:sub,plain=isSup?supPlain:subPlain;let exponent=plain[set.indexOf(c)];while(i+1<value.length&&set.includes(value[i+1]))exponent+=plain[set.indexOf(value[++i])];out+=(isSup?'^':'_')+'{'+exponent+'}';continue}
  if(substitutions[c]){const v=substitutions[c];out+=v+(v.startsWith('\\')&&!v.endsWith('}')?' ':'');continue}
  if(c==='√'){out+='\\sqrt{} ';warnings.push('Укажи подкоренное выражение вручную.');continue}
  if(c==='/'||c==='⁄'||c==='\n'||c==='\r')warnings.push('Проверь дроби, переносы, индексы и структуру формулы.');
  if(c==='%')out+='\\%';else if(c==='#')out+='\\#';else if(c==='&')out+='\\&';else if(c==='$')out+='\\$';else if(c==='\n'||c==='\r')out+=' ';else out+=c
 }
 if(/[\p{L}]/u.test(value.replace(/[\x00-\x7f]|[α-ωΑ-Ωℕℤℚℝℂ]/g,'')))warnings.push('Проверь неизвестные символы и текстовые фрагменты.');
 return {latex:out.trim(),warnings:[...new Set(warnings)]}
}
// TSV quoted fields, HTML disabled. Anki imports the two fields into Basic.
export function ankiTSV(entries){
 const field=s=>'"'+String(s).replace(/\u0000/g,'').replace(/"/g,'""')+'"';
 return '#separator:Tab\n#html:false\n#columns:Front\tBack\n'+entries.map(r=>field(r.front)+'\t'+field(r.back)).join('\n')+'\n'
}
function download(text,name){const url=URL.createObjectURL(new Blob([text],{type:'text/tab-separated-values;charset=utf-8'})),a=el('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000)}
function dialog(title){
 const d=el('dialog','','reader-preview-dialog study-dialog'),h=el('header','','reader-preview-head'),body=el('div','','study-dialog-body'),status=el('p','','empty');status.setAttribute('role','status');
 const close=btn('×',()=>d.close(),'reader-preview-close');close.setAttribute('aria-label','Закрыть');h.append(el('strong',title),close);d.append(h,body,status);document.body.append(d);
 d.addEventListener('close',()=>d.remove(),{once:true});d.showModal();return {d,body,status,close}
}
function field(name,value,max,multi=false){const wrap=el('label','','study-field'),input=el(multi?'textarea':'input');input.value=value;input.maxLength=max;input.setAttribute('aria-label',name);wrap.append(el('span',name),input);return [wrap,input]}
function bookURL(path,id){return (/\.(epub|fb2|fb2\.zip)$/i.test(path)?'/ebook':'/reader')+'?path='+encodeURIComponent(path)+'&annotation='+encodeURIComponent(id)}
export function studyTools(api){
 let pending=0;
 const request=(action,extra={})=>api.post('/api/study',{path:api.path,signature:api.signature(),action,...extra},false);
 async function mutate(action,extra){pending++;try{return await request(action,extra)}finally{pending--}}
 function formula(text){
  const converted=textToLatex(text),{body,status}=dialog('Формула → LaTeX'),[row,input]=field('LaTeX',converted.latex,12000,true);
  body.append(el('p','Локальный черновик из выделенного текста. Не распознаёт двумерную структуру и изображения. Проверь результат.','empty'),row);
  for(const w of converted.warnings)body.append(el('p',w,'empty'));
  body.append(btn('Копировать LaTeX',async()=>{try{await navigator.clipboard.writeText(input.value);status.textContent='Скопировано'}catch(e){status.textContent=e.message}}));input.focus()
 }
 function edit(kind,selection,old=null,done=()=>{}){
  const {d,body,status,close}=dialog(kind==='term'?'Термин и определение':'Карточка для самопроверки');
  const source=old?.source??selection?.quote??'',unit=old?.unit??selection?.unit??api.unit();
  const [fr,front]=field(kind==='term'?'Термин':'Вопрос',old?.front??(kind==='term'?source.slice(0,1000):''),1000,true);
  const [br,back]=field(kind==='term'?'Определение':'Ответ',old?.back??(kind==='card'?source:''),10000,true);
  if(source)body.append(el('blockquote',source,'study-source'));body.append(fr,br);
  let busy=false;
  const save=btn('Сохранить',async()=>{
   if(busy)return;busy=true;save.disabled=close.disabled=true;
   try{await mutate('put',{id:old?.id??crypto.randomUUID(),expected:old?.revision??null,kind,unit,source,front:front.value,back:back.value});d.close();done()}
   catch(e){status.textContent=e.message}finally{busy=false;save.disabled=close.disabled=false}
  });
  d.addEventListener('cancel',ev=>{if(busy)ev.preventDefault()});
  body.append(save);front.focus()
 }
 function review(entries){
  const cards=entries.filter(x=>x.kind==='card'||x.kind==='term');if(!cards.length)return;
  const {body}=dialog('Самопроверка');let index=0,known=0,retry=0,revealed=false;
  function draw(){
   body.replaceChildren();
   if(index>=cards.length){body.append(el('strong','Проверка завершена'),el('p','Знаю: '+known+' · Повторить: '+retry),btn('Начать заново',()=>{index=known=retry=0;revealed=false;draw()}));return}
   const card=cards[index];body.append(el('p',(index+1)+' из '+cards.length,'empty'),el('p',card.front,'study-question'));
   if(!revealed){body.append(btn('Показать ответ',()=>{revealed=true;draw()}));return}
   body.append(el('p',card.back,'study-answer'),btn('Знаю',()=>{known++;index++;revealed=false;draw()}),btn('Повторить',()=>{retry++;index++;revealed=false;draw()}))
  }draw()
 }
 async function panel(p){
  const host=el('section','','study-panel');p.append(host);const status=el('p','Загрузка…','empty'),tools=el('div','','study-toolbar'),list=el('div','','study-list'),filter=el('input');filter.placeholder='Поиск';filter.setAttribute('aria-label','Поиск учебных записей');let entries=[],kind='term';
  host.append(tools,filter,status,list);
  async function load(){try{const data=await request('get');if(!host.isConnected)return;entries=data.entries;status.textContent='';draw()}catch(e){status.textContent=e.message}}
  const term=btn('Словарь',()=>{kind='term';draw()}),cards=btn('Карточки',()=>{kind='card';draw()});
  tools.append(term,cards,btn('+ Запись',()=>edit(kind,null,null,load)),btn('Самопроверка',()=>review(entries)),btn('Экспорт в Anki',()=>{const all=entries.filter(x=>x.kind==='card');if(!all.length){status.textContent='Сначала создай карточку.';return}download(ankiTSV(all),'libra-anki.tsv');status.textContent='Импортируй TSV в Anki как тип Basic (Front / Back).'}));
  function draw(){
   term.setAttribute('aria-pressed',String(kind==='term'));cards.setAttribute('aria-pressed',String(kind==='card'));list.replaceChildren();const q=filter.value.toLocaleLowerCase().trim();
   for(const r of entries){if(r.kind!==kind||!(r.front+' '+r.back).toLocaleLowerCase().includes(q))continue;
    const card=el('div','','study-entry');card.append(el('strong',r.front),el('p',r.back,'study-answer'));
    const actions=el('div','','study-toolbar');if(r.signature===api.signature())actions.append(btn(api.label(r.unit),()=>api.jumpUnit(r.unit)));else card.append(el('p','Источник относится к другой версии файла.','empty'));
    actions.append(btn('Изменить',()=>edit(kind,null,r,load)),btn('Удалить',async()=>{if(!confirm('Удалить запись?'))return;try{await mutate('remove',{id:r.id,expected:r.revision});await load()}catch(e){status.textContent=e.message}}));card.append(actions);list.append(card)
   }
   if(!list.children.length)list.append(el('p','Нет записей. Выдели текст книги или создай запись вручную.','empty'))
  }
  filter.oninput=draw;await load()
 }
 async function links(a,openSaved){
  const {d,body,status}=dialog('Связанные заметки'),search=el('input'),linked=el('div','','study-link-list'),matches=el('div','','study-link-list');search.placeholder='Название книги или текст заметки';search.maxLength=200;search.setAttribute('aria-label','Найти связанную заметку');
  body.append(el('strong','Связи'),linked,search,btn('Найти',()=>load(true)),matches);search.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();load(true)}};
  let run=0,busy=false;
  function entry(r,remove){
   const row=el('div','','study-entry'),label=r.title+' · '+(r.note||r.quote).slice(0,180);
   const link=el('a',label,'study-link');link.href=bookURL(r.path,r.id);link.target='_blank';link.rel='noopener';
   if(r.path===api.path)link.onclick=ev=>{ev.preventDefault();d.close();openSaved(r.id)};
   row.append(link,btn(remove?'Удалить связь':'Связать',async()=>{
    if(busy)return;busy=true;
    try{await mutate(remove?'unlink':'link',{id:a.id,target_path:r.path,target_id:r.id});await load(true)}catch(e){status.textContent=e.message}finally{busy=false}
   }));return row
  }
  async function load(find=false){
   const id=++run;status.textContent='Загрузка…';
   try{const data=await request(find?'search':'links',{id:a.id,query:search.value});if(id!==run||!d.open)return;status.textContent='';linked.replaceChildren(...data.links.map(r=>entry(r,true)));if(!data.links.length)linked.append(el('p','Пока нет связей','empty'));matches.replaceChildren(...(data.matches||[]).map(r=>entry(r,false)));if(find&&!data.matches?.length)matches.append(el('p','Нет подходящих заметок','empty'))}
   catch(e){if(id===run)status.textContent=e.message}
  }await load()
 }
 return {formula,edit,panel,links,blocked:()=>pending>0||!!document.querySelector('.study-dialog[open]')}
}
