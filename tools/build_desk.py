"""Turn the single-file order tool (125.html) into an installable PWA in docs/.

- the three embedded libraries go to docs/lib/*.js (cached by the service worker)
- the order data embedded in the source file is NOT copied (it stays private)
- APP_MODE (detected by the manifest link) keeps every order in IndexedDB with autosave
  and adds an "All orders" tab; exported HTML files work exactly like the original tool
"""
import re, sys, json, pathlib

SRC, OUT = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
lines = SRC.read_bytes().decode('utf-8').split('\n')
(OUT / 'lib').mkdir(parents=True, exist_ok=True)

def block(start, end):  # 1-based inclusive line numbers of a <script>…</script> block
    return '\n'.join(lines[start - 1:end])

LIBS = [(422, 468, 'exceljs.min.js'), (469, 490, 'html2canvas.min.js'), (491, 898, 'jspdf.umd.min.js')]
for s, e, name in LIBS:
    b = block(s, e)
    assert b.startswith('<script>') and b.endswith('</script>'), name
    (OUT / 'lib' / name).write_bytes((b[len('<script>'):-len('</script>')]).encode('utf-8'))
# The jsPDF copy embedded in the source file is corrupted (a binary string got mangled), so the
# PDF button never worked there. Use the clean jsPDF 2.5.1 build from npm instead (argv[3]).
if len(sys.argv) > 3:
    (OUT / 'lib' / 'jspdf.umd.min.js').write_bytes(pathlib.Path(sys.argv[3]).read_bytes())

head = '\n'.join(lines[:420])          # styles + markup
app = '\n'.join(lines[898:])           # the app script (from line 899)
assert lines[420].startswith('<script id="orderData"')

def rep(text, a, b, count=1):
    assert text.count(a) == count, (a[:80], text.count(a))
    return text.replace(a, b)

# ---------- head: PWA tags + a little CSS ----------
head = rep(head, '<meta name="viewport" content="width=device-width, initial-scale=1">',
 '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
 '<meta name="theme-color" content="#1f1b18">\n'
 '<link rel="manifest" href="manifest.webmanifest">\n'
 '<link rel="icon" href="icons/icon-192.png">\n'
 '<link rel="apple-touch-icon" href="icons/icon-192.png">\n'
 '<script id="pwaBoot">if("serviceWorker"in navigator)addEventListener("load",()=>navigator.serviceWorker.register("sw.js").catch(()=>{}))</script>')
head = rep(head, '</style>', '''
/* ---------- app: all orders ---------- */
.libbar{direction:rtl;font-family:var(--ui);display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
.libbar button{border:1px solid var(--orange);background:var(--peach-2);color:var(--orange-d);padding:8px 14px;border-radius:4px;font-weight:600}
.libbar button.pri{background:var(--orange);color:#fff}
.libbar button:hover{background:var(--peach)}.libbar button.pri:hover{background:var(--orange-d)}
.libbar .grow{flex:1}
table.lib{width:100%}
.lib td{cursor:pointer}
.lib tr.cur td{background:#ffe9d9!important;font-weight:700}
.lib td.act{cursor:default;white-space:nowrap}
.lib td.act button{border:1px solid #d8cfc8;background:#fff;border-radius:4px;padding:3px 9px;font-size:12px;margin:0 2px}
.lib td.act button:hover{border-color:var(--orange)}
.lib td.act button.del:hover{background:var(--danger);color:#fff;border-color:var(--danger)}
.lib .empty{text-align:center;color:var(--muted);padding:30px;font-family:var(--ui)}
.btn[hidden]{display:none}
</style>''')

html_head = head + '\n<script id="orderData" type="application/json">/*DATA*/</script>\n' + \
    '\n'.join(f'<script src="lib/{n}"></script>' for _, _, n in LIBS) + '\n'

# ---------- app script patches ----------
app = rep(app, "const LSK='almared.order.v2::'+FILE_PATH;",
  "const LSK='almared.order.v2::'+FILE_PATH;\n"
  "// Installed app (PWA): orders live inside the app with autosave. A saved HTML file is the classic tool.\n"
  "const APP_MODE=!!document.querySelector('link[rel=\"manifest\"]');")
app = rep(app, "try{draft=JSON.parse(localStorage.getItem(LSK))}catch(e){}",
               "try{draft=APP_MODE?null:JSON.parse(localStorage.getItem(LSK))}catch(e){}")
app = rep(app, "function touch(){\n  window.__orderUserEditedSinceLoad=true;\n  dirty=true;setStatus();\n",
               "function touch(){\n  window.__orderUserEditedSinceLoad=true;\n  dirty=true;editSeq++;setStatus();\n"
               "  if(APP_MODE){clearTimeout(saveT);saveT=setTimeout(()=>libSaveNow(),400);return}\n")
app = rep(app, "let saveT;", "let saveT,editSeq=0;")
app = rep(app, "function setStatus(){\n  const el=$('status');\n",
  "function setStatus(){\n  const el=$('status');\n"
  "  if(APP_MODE){el.textContent=dirty?'● در حال ذخیره…':'✓ ذخیره شد';el.className='status '+(dirty?'dirty':'ok');"
  "document.title=(S.meta.title||'ORDER')+(S.meta.invNo?' '+S.meta.invNo:'');return}\n")
app = rep(app, "function buildHtml(){\n", "function buildHtml(){\n  if(APP_MODE)return buildStandalone();\n")
app = rep(app, "    const {html,d}=buildHtml();\n",
  "    if(APP_MODE&&!asNew){await libSaveNow(true);return}\n"
  "    if(APP_MODE)await libSaveNow();\n"
  "    const {html,d}=await buildHtml();\n")
app = rep(app, "function saved(d,where){\n", "function saved(d,where){\n  if(APP_MODE){toast('فایل HTML ساخته شد ← '+where);return}\n")
app = rep(app, "function replaceOrder(newS,msg){\n",
  "function replaceOrder(newS,msg){\n  if(APP_MODE){if(!isBlankOrder(S)){libSaveNow();curId=newId();curDir=null;curFile=null;folderNeedsOk=false;folderUI()}setCur();S=newS;dirty=true;renderAll();touch();toast(msg);return}\n")
app = rep(app, "$('bNew').onclick=()=>{\n",
  "$('bNew').onclick=()=>{\n  if(APP_MODE){const b=blank();b.rate=S.rate;b.markup=S.markup;b.commPct=S.commPct;b.profit=S.profit;"
  "replaceOrder(b,'اوردر جدید ساخته شد');showTab('tabOrder');return}\n")
app = rep(app, "    const n=normalize(data);\n",
  "    if(APP_MODE&&data&&Array.isArray(data.orders)){await libImportBackup(data);return}\n    const n=normalize(data);\n")
app = rep(app, "else renderTr();setStatus()}", "else if(curTab==='tabLib')renderLib();else renderTr();setStatus()}")
app = rep(app, "else if(curTab==='tabCost')calcCost();else calcTr();setStatus()}",
               "else if(curTab==='tabCost')calcCost();else if(curTab!=='tabLib')calcTr();setStatus()}")
app = rep(app, "function download(blob,name){",
  "function download(blob,name){if(APP_MODE&&curDir){saveIntoFolder(blob,name);return}download0(blob,name)}\nfunction download0(blob,name){")
app = rep(app, "pdf.save(baseName()+'.pdf');", "download(pdf.output('blob'),baseName()+'.pdf');")
app = rep(app, "idbDraftGet(LSK).then(cached=>{", "if(!APP_MODE)idbDraftGet(LSK).then(cached=>{")

DESK = r'''
/* ================= INSTALLED APP: all orders inside the app, autosaved ================= */
const CUR_KEY='desk.currentOrder';
let curId=null,installEvt=null;
// an untouched order (nothing typed) is reused instead of leaving empty orders behind
const isBlankOrder=d=>!d.meta.invNo&&!d.meta.cont1&&d.rows.every(r=>!r.code&&!r.img&&!num(r.price)&&!num(r.unit)&&!num(r.ctn))&&(d.transfers||[]).every(t=>!t.sender&&!num(t.toman)&&!num(t.aed));
const newId=()=>Date.now().toString(36)+Math.random().toString(36).slice(2,6);
const setCur=()=>{try{localStorage.setItem(CUR_KEY,curId)}catch(e){}};
function libDb(){return new Promise((res,rej)=>{const r=indexedDB.open('almared-order-desk',1);
  r.onupgradeneeded=()=>{if(!r.result.objectStoreNames.contains('orders'))r.result.createObjectStore('orders',{keyPath:'id'})};
  r.onsuccess=()=>res(r.result);r.onerror=()=>rej(r.error)})}
async function libTx(mode,fn){const db=await libDb();return new Promise(res=>{const tx=db.transaction('orders',mode),st=tx.objectStore('orders');let out;
  const q=fn(st);if(q)q.onsuccess=()=>{out=q.result};tx.oncomplete=()=>{db.close();res(mode==='readonly'?out:true)};
  tx.onerror=tx.onabort=()=>{db.close();res(mode==='readonly'?null:false)}})}
const libAll=()=>libTx('readonly',st=>st.getAll()).then(r=>r||[]).catch(()=>[]);
const libPut=rec=>libTx('readwrite',st=>st.put(rec)).catch(()=>false);
const libDel=id=>libTx('readwrite',st=>st.delete(id)).catch(()=>false);
function libSaveNow(showToast){
  clearTimeout(saveT);if(!curId)return Promise.resolve(false);
  const seq=editSeq,now=Date.now(),rec={id:curId,updated:now,data:JSON.parse(JSON.stringify({...S,savedAt:now})),dir:curDir||null,file:curFile||null};
  return libPut(rec).then(ok=>{
    if(ok){if(seq===editSeq){dirty=false;S.savedAt=now}setStatus();if(curDir)queueFolder(rec);if(showToast)toast('ذخیره شد ✓');if(curTab==='tabLib')renderLib()}
    else toast('ذخیره نشد! حافظهٔ برنامه پر است — از «پشتیبان همهٔ اوردرها» استفاده کنید');
    return ok});
}
/* ---------- every order in its own folder (Chrome/Edge: File System Access) ---------- */
let curDir=null,curFile=null,folderT=null,folderChain=Promise.resolve(),folderNeedsOk=false;
const pendingFolder={};
const HAS_FS=!!window.showDirectoryPicker;
const htmlNameFor=d=>{const m=d.meta||{};return(m.invNo?'ORDER_'+String(m.invNo).replace(/[^\w\-]+/g,'_'):((m.title||'ORDER').trim().replace(/[^\w\-]+/g,'_')||'ORDER'))+'.html'};
async function dirOk(h,ask){try{const o={mode:'readwrite'};if((await h.queryPermission(o))==='granted')return true;return ask?(await h.requestPermission(o))==='granted':false}catch(e){return false}}
async function writeIn(h,name,data){const fh=await h.getFileHandle(name,{create:true});const w=await fh.createWritable();await w.write(data);await w.close()}
function queueFolder(rec){pendingFolder[rec.id]={dir:rec.dir,file:rec.file,data:rec.data};clearTimeout(folderT);folderT=setTimeout(flushFolders,1200)}
function flushFolders(ask){clearTimeout(folderT);folderChain=folderChain.then(()=>doFlush(ask)).catch(e=>{console.warn(e);toast('نوشتن در پوشه ممکن نشد: '+(e&&e.message||e))});return folderChain}
async function doFlush(ask){
  const act=ask||(navigator.userActivation&&navigator.userActivation.isActive);
  for(const id of Object.keys(pendingFolder)){
    const p=pendingFolder[id];
    if(!(await dirOk(p.dir,act))){folderNeedsOk=true;continue}
    let file=p.file;
    if(!file){file=htmlNameFor(p.data);
      const all=await libAll(),r=all.find(x=>x.id===id);if(r){r.file=file;await libPut(r)}
      if(id===curId)curFile=file}
    const {html}=await standaloneFor(p.data);
    await writeIn(p.dir,file,html);
    await writeIn(p.dir,file.replace(/\.html?$/i,'')+'.json',JSON.stringify(p.data));
    delete pendingFolder[id];
  }
  folderNeedsOk=Object.keys(pendingFolder).length>0;folderUI();
}
function folderUI(){
  const b=$('bFolder');if(!b)return;
  if(!curDir){b.textContent='📁 ذخیره در پوشه…';b.title='این اوردر را به یک پوشه وصل کنید؛ هر تغییر خودکار در آن پوشه هم ذخیره می‌شود';b.classList.remove('pri');return}
  b.textContent='📁 '+curDir.name+(folderNeedsOk?' — اجازه بدهید':' ✓');
  b.title=folderNeedsOk?'برای ذخیره در پوشه کلیک کنید و اجازه بدهید':'هر تغییر در پوشهٔ «'+curDir.name+'» ذخیره می‌شود ('+(curFile||'')+' + JSON)';
  b.classList.toggle('pri',folderNeedsOk);
}
async function checkFolderPerm(){folderNeedsOk=!!curDir&&!(await dirOk(curDir,false));folderUI()}
async function findOrderFile(h){
  let best=null;
  for await(const [name,e] of h.entries()){
    if(e.kind!=='file')continue;const ln=name.toLowerCase();
    if(!/\.(html?|json)$/.test(ln)||/^orders_backup/.test(ln))continue;
    let data=null;const f=await e.getFile();
    try{
      if(ln.endsWith('.json'))data=JSON.parse(await f.text());
      else{const m=(await f.text()).match(/<script id="orderData" type="application\/json">([\s\S]*?)<\/script>/);
        if(!m||!m[1].trim()||m[1].trim()==='/*DATA*/')continue;data=JSON.parse(m[1])}
      data=normalize(data);
    }catch(err){continue}
    const score=(ln.endsWith('.json')?0:1)*1e15+f.lastModified;
    if(!best||score>best.score)best={name:ln.endsWith('.json')?name.replace(/\.json$/i,'.html'):name,data,score};
  }
  return best;
}
async function linkedTo(h){for(const r of await libAll()){try{if(r.dir&&await r.dir.isSameEntry(h))return r}catch(e){}}return null}
async function openFolder(){
  let h;try{h=await window.showDirectoryPicker({id:'order-folder',mode:'readwrite'})}catch(e){return}
  if(dirty)await libSaveNow();
  const known=await linkedTo(h);if(known){await openOrder(known.id);toast('اوردر پوشهٔ «'+h.name+'» باز شد');return}
  const f=await findOrderFile(h);
  const data=f?f.data:blank();if(!f&&/^\d+$/.test(h.name))data.meta.invNo=h.name;
  if(isBlankOrder(S)&&!curDir)await libDel(curId);
  const id=newId();await libPut({id,updated:Date.now(),data,dir:h,file:f?f.name:null});
  await openOrder(id);
  toast(f?'«'+f.name+'» از پوشهٔ '+h.name+' باز شد':'پوشهٔ '+h.name+' خالی بود — اوردر جدید در آن ساخته شد');
  if(!f){curFile=null;await libSaveNow()}
}
async function importAllFolders(){
  let parent;try{parent=await window.showDirectoryPicker({id:'orders-root',mode:'readwrite'})}catch(e){return}
  toast('در حال خواندن پوشه‌ها…');let n=0,skip=0;
  for await(const [name,e] of parent.entries()){
    if(e.kind!=='directory')continue;
    if(await linkedTo(e)){skip++;continue}
    const f=await findOrderFile(e);if(!f)continue;
    await libPut({id:newId(),updated:Date.now(),data:f.data,dir:e,file:f.name});n++;
  }
  if(n&&isBlankOrder(S)&&!curDir){await libDel(curId);const first=(await libAll()).sort((a,b)=>b.updated-a.updated)[0];if(first){curId=first.id;curDir=first.dir;curFile=first.file;S=normalize(first.data);setCur();dirty=false;checkFolderPerm()}}
  toast(n+' اوردر از پوشه‌ها وارد شد'+(skip?' ('+skip+' پوشه از قبل بود)':''));showTab('tabLib');
}
async function saveIntoFolder(blob,name){
  const d=curDir;
  try{if(!(await dirOk(d,true)))throw new Error('no permission');await writeIn(d,name,blob);setTimeout(()=>toast('ذخیره شد در پوشهٔ '+d.name+' ← '+name),60)}
  catch(e){console.warn(e);download0(blob,name)}
}
async function chooseFolderForCurrent(){
  if(curDir){
    if(folderNeedsOk){if(await dirOk(curDir,true)){await flushFolders(true);toast('ذخیره شد در پوشهٔ '+curDir.name)}return}
    if(!confirm('این اوردر در پوشهٔ «'+curDir.name+'» ذخیره می‌شود.\nپوشه را عوض کنید؟'))return;
  }
  let h;try{h=await window.showDirectoryPicker({id:'order-folder',mode:'readwrite'})}catch(e){return}
  const other=await linkedTo(h);
  if(other&&other.id!==curId){alert('این پوشه مال اوردر دیگری است. از «📂 باز کردن پوشه» استفاده کنید یا پوشهٔ دیگری بسازید.');return}
  const f=await findOrderFile(h);
  if(f&&!confirm('در این پوشه اوردر «'+f.name+'» هست.\nاوردر فعلی روی آن ذخیره شود؟'))return;
  curDir=h;curFile=f?f.name:null;await libSaveNow();await flushFolders(true);
  toast('از این به بعد هر تغییر در پوشهٔ «'+h.name+'» ذخیره می‌شود');
}
document.addEventListener('visibilitychange',()=>{if(APP_MODE&&document.hidden&&dirty)libSaveNow()});
window.addEventListener('pagehide',()=>{if(APP_MODE&&dirty)libSaveNow()});
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();installEvt=e;const b=$('bInstall');if(b)b.hidden=false});
window.addEventListener('appinstalled',()=>{installEvt=null;const b=$('bInstall');if(b)b.hidden=true;toast('برنامه نصب شد ✓')});
function orderSummary(d){
  let sum=0,qty=0;(d.rows||[]).forEach(r=>{const q=r.qtyManual?num(r.qty):num(r.unit)*num(r.ctn);qty+=q;sum+=q*num(r.price)});
  const final=sum+num(d.transit)+Math.round(sum*num(d.commPct)/100);
  return{items:(d.rows||[]).filter(r=>r.code||r.img||num(r.price)).length,qty,final};
}
async function renderLib(){
  const all=(await libAll()).sort((a,b)=>b.updated-a.updated),tb=$('libRows');if(!tb)return;
  if(!all.length){tb.innerHTML='<tr><td colspan="10" class="empty">هنوز اوردری نیست</td></tr>';return}
  tb.innerHTML=all.map((r,i)=>{const m=(r.data&&r.data.meta)||{},s=orderSummary(r.data||{});
    return `<tr data-id="${esc(r.id)}" class="${r.id===curId?'cur':''}"><td class="l">${r.id===curId?'●':i+1}</td><td class="l">${r.dir?'📁 '+esc(r.dir.name):'<span style="color:#b9a99c">—</span>'}</td><td class="l">${esc(m.title||'')}</td><td class="l">${esc(m.invNo||'')}</td>`+
      `<td class="l">${esc(m.buyer||'')}</td><td class="l">${esc(m.date||'')}</td><td>${s.items}</td><td class="b">${fmt0(s.final)} ${esc(m.cur||'')}</td>`+
      `<td class="l">${new Date(r.updated).toLocaleString()}</td><td class="act"><button data-a="open">باز کردن</button><button data-a="copy">کپی</button><button data-a="del" class="del">حذف</button></td></tr>`}).join('');
}
async function openOrder(id){
  if(dirty)await libSaveNow();
  const rec=(await libAll()).find(r=>r.id===id);if(!rec)return;
  try{S=normalize(rec.data)}catch(e){toast('این اوردر خوانده نشد');return}
  curId=id;curDir=rec.dir||null;curFile=rec.file||null;setCur();dirty=false;showTab('tabOrder');checkFolderPerm();
}
async function libImportBackup(data){
  const have=await libAll();
  let n=0;for(const r of data.orders){if(r&&r.id&&r.data){try{normalize(r.data);const old=have.find(x=>x.id===r.id);
    await libPut({id:r.id,updated:r.updated||Date.now(),data:r.data,dir:old?old.dir:null,file:old?old.file:null});n++}catch(e){}}}
  toast(n+' اوردر از پشتیبان برگردانده شد');showTab('tabLib');
}
function importFileIntoApp(f){const dt=new DataTransfer();dt.items.add(f);$('fOpen').files=dt.files;$('fOpen').dispatchEvent(new Event('change'))}
async function deskInit(){
  // tab + panel "All orders"
  const tab=document.createElement('button');tab.className='tab';tab.setAttribute('role','tab');tab.dataset.tab='tabLib';tab.setAttribute('aria-selected','false');
  tab.textContent='📁 همهٔ اوردرها';tab.onclick=()=>showTab('tabLib');document.querySelector('.tabs').prepend(tab);
  const sec=document.createElement('section');sec.className='panel';sec.id='tabLib';
  sec.innerHTML=`<div class="wrap"><div class="paper wide">
    <div class="libbar"><button class="pri" id="lbNew">📄 اوردر جدید</button><button id="lbOpenDir" class="fs">📂 باز کردن پوشه</button><button id="lbImportDirs" class="fs">🗂 وارد کردن همهٔ پوشه‌ها</button><button id="lbOpen">📄 باز کردن فایل</button><span class="grow"></span><button id="lbBackup">⬇ پشتیبان همهٔ اوردرها</button></div>
    <div style="overflow-x:auto"><table class="ct lib"><thead><tr><th class="l">#</th><th class="l">Folder</th><th class="l">Title</th><th class="l">Invoice No</th><th class="l">Buyer</th><th class="l">Date</th><th>Items</th><th>Total</th><th class="l">Last change</th><th></th></tr></thead><tbody id="libRows"></tbody></table></div>
    <div class="hint"><b>هر اوردر در پوشهٔ خودش:</b> با «📂 باز کردن پوشه» پوشهٔ یک اوردر (مثلاً 125) را باز کنید، یا با «🗂 وارد کردن همهٔ پوشه‌ها» پوشهٔ اصلی را بدهید تا همهٔ پوشه‌های داخلش (123، 124، 125 …) یک‌جا وارد شوند. از آن به بعد هر تغییر خودکار در همان پوشه ذخیره می‌شود (فایل HTML + پشتیبان JSON) و PDF و Excel هم همان‌جا ذخیره می‌شوند. برای اوردر جدید: «📄 اوردر جدید» و بعد دکمهٔ «📁 ذخیره در پوشه…» بالای صفحه (در همان پنجره می‌توانید پوشهٔ جدید بسازید).</div>
  </div></div>`;
  document.querySelector('#tabOrder').before(sec);
  $('libRows').addEventListener('click',async e=>{
    const tr=e.target.closest('tr[data-id]');if(!tr)return;const id=tr.dataset.id,a=e.target.dataset&&e.target.dataset.a;
    if(a==='del'){const all=await libAll(),rec=all.find(r=>r.id===id),m=(rec&&rec.data.meta)||{};
      if(!confirm('اوردر «'+((m.title||'')+' '+(m.invNo||'')).trim()+'» از برنامه حذف شود؟'+(rec&&rec.dir?'\n(فایل‌های داخل پوشهٔ '+rec.dir.name+' پاک نمی‌شوند)':'')))return;
      await libDel(id);delete pendingFolder[id];
      if(id===curId){const rest=all.filter(r=>r.id!==id).sort((a,b)=>b.updated-a.updated);
        if(rest.length){curId=rest[0].id;S=normalize(rest[0].data);curDir=rest[0].dir||null;curFile=rest[0].file||null}else{curId=newId();S=blank();curDir=null;curFile=null;await libSaveNow()}setCur();dirty=false;checkFolderPerm()}
      toast('حذف شد');renderAll();return}
    if(a==='copy'){const rec=(await libAll()).find(r=>r.id===id);if(!rec)return;const c=JSON.parse(JSON.stringify(rec.data));
      c.meta=c.meta||{};c.meta.invNo=c.meta.invNo?c.meta.invNo+'-copy':'';c.meta.date=todayStr();
      await libPut({id:newId(),updated:Date.now(),data:c});toast('کپی ساخته شد');renderLib();return}
    openOrder(id);
  });
  $('lbNew').onclick=()=>$('bNew').click();
  $('lbOpen').onclick=()=>$('bOpen').click();
  $('lbOpenDir').onclick=openFolder;
  $('lbImportDirs').onclick=importAllFolders;
  if(!HAS_FS)sec.querySelectorAll('.fs').forEach(b=>b.hidden=true);
  $('lbBackup').onclick=async()=>{if(dirty)await libSaveNow();const all=(await libAll()).map(({dir,...r})=>({...r,folder:dir?dir.name:''}));
    const blob=new Blob([JSON.stringify({app:'almared-order-desk',v:1,exported:Date.now(),orders:all})],{type:'application/json'}),name='ORDERS_BACKUP_'+todayStr().replace(/\//g,'-')+'.json';
    // you choose where the backup goes (e.g. your main orders folder) — not Downloads
    if(window.showSaveFilePicker){try{const h=await window.showSaveFilePicker({id:'orders-root',suggestedName:name,types:[{description:'Backup JSON',accept:{'application/json':['.json']}}]});
      const w=await h.createWritable();await w.write(blob);await w.close();toast(all.length+' اوردر در «'+h.name+'» ذخیره شد');return}catch(e){if(e&&e.name==='AbortError')return}}
    download0(blob,name);toast(all.length+' اوردر در فایل پشتیبان ذخیره شد')};
  // toolbar: Save = save now, Save-as = HTML file to send, Install
  $('bSaveAs').textContent='📤 فایل HTML';$('bSaveAs').title='یک فایل HTML از این اوردر بسازید (برای ارسال؛ بدون برنامه هم باز می‌شود)';
  const ib=document.createElement('button');ib.className='btn';ib.id='bInstall';ib.textContent='⬇ نصب برنامه';ib.hidden=!installEvt;
  ib.onclick=async()=>{if(!installEvt)return;installEvt.prompt();try{await installEvt.userChoice}catch(e){}installEvt=null;ib.hidden=true};
  $('bSave').after(ib);
  const fb=document.createElement('button');fb.className='btn';fb.id='bFolder';fb.onclick=chooseFolderForCurrent;fb.hidden=!HAS_FS;
  $('bSave').after(fb);
  const h=document.querySelector('#tabOrder .hint');
  if(h)h.innerHTML=h.innerHTML.replace(/<b>ذخیره:<\/b>[\s\S]*?= ذخیره\./,'<b>ذخیره:</b> خودکار — هر تغییر همان لحظه داخل برنامه ذخیره می‌شود. برای فرستادن: «📤 فایل HTML»، PDF یا Excel.');
  $('banner').style.display='none';
  try{navigator.storage&&navigator.storage.persist&&navigator.storage.persist()}catch(e){}
  // open the last order (or start the first one)
  const all=(await libAll()).sort((a,b)=>b.updated-a.updated);
  let last=null;try{last=localStorage.getItem(CUR_KEY)}catch(e){}
  const rec=all.find(r=>r.id===last)||all[0];
  if(rec){curId=rec.id;curDir=rec.dir||null;curFile=rec.file||null;try{S=normalize(rec.data)}catch(e){S=blank()}}else{curId=newId();S=blank();await libSaveNow()}
  setCur();dirty=false;renderAll();checkFolderPerm();
  // files opened with the app (Windows "Open with")
  if('launchQueue' in window)launchQueue.setConsumer(async p=>{for(const fh of (p.files||[])){try{importFileIntoApp(await fh.getFile())}catch(e){}}});
}
const libText={};
function buildStandalone(){return standaloneFor(S)}
async function standaloneFor(data){
  // a self-contained copy of the classic tool with this order inside (works offline on any PC)
  const d={...data,v:2,savedAt:Date.now()},m0=d.meta||{};
  const json=JSON.stringify(d).replace(/</g,'\\u003c').split(String.fromCharCode(0x2028)).join('\\u2028').split(String.fromCharCode(0x2029)).join('\\u2029');
  let html=PRISTINE;
  for(const m of [...html.matchAll(/<script src="(lib\/[^"]+)"><\/script>/g)]){
    const t=libText[m[1]]||(libText[m[1]]=await (await fetch(m[1])).text());html=html.replace(m[0],()=>'<script>'+t+'<\/script>');
  }
  html=html.replace(/<link rel="(manifest|icon|apple-touch-icon)"[^>]*>\n?/g,'').replace(/<script id="pwaBoot">[\s\S]*?<\/script>\n?/,'');
  html=html.replace(/(<script id="orderData" type="application\/json">)[\s\S]*?(<\/script>)/,(m,a,b)=>a+json+b);
  html=html.replace(/<title>[\s\S]*?<\/title>/,()=>'<title>'+esc((m0.title||'ORDER')+(m0.invNo?' '+m0.invNo:''))+'</title>');
  return{html,d};
}
'''
app = rep(app, "/* ---------- start ---------- */", DESK + "\n/* ---------- start ---------- */")
app = rep(app, "renderAll();\n// Recover large offline drafts", "renderAll();\nif(APP_MODE)deskInit();\n// Recover large offline drafts")

# translations for the new texts (content data is never translated)
NEW = {
 '📁 همهٔ اوردرها': ('📁 All Orders', '📁 كل الطلبات'),
 '● در حال ذخیره…': ('● Saving…', '● جارٍ الحفظ…'),
 '✓ ذخیره شد': ('✓ Saved', '✓ تم الحفظ'),
 'ذخیره شد ✓': ('Saved ✓', 'تم الحفظ ✓'),
 '📤 فایل HTML': ('📤 HTML File', '📤 ملف HTML'),
 '⬇ نصب برنامه': ('⬇ Install App', '⬇ تثبيت التطبيق'),
 '📂 باز کردن فایل': ('📂 Open File', '📂 فتح ملف'),
 '⬇ پشتیبان همهٔ اوردرها': ('⬇ Back Up All Orders', '⬇ نسخ احتياطي لكل الطلبات'),
 '📂 باز کردن پوشه': ('📂 Open Folder', '📂 فتح مجلد'),
 '🗂 وارد کردن همهٔ پوشه‌ها': ('🗂 Import All Folders', '🗂 استيراد كل المجلدات'),
 '📄 باز کردن فایل': ('📄 Open File', '📄 فتح ملف'),
 '📁 ذخیره در پوشه…': ('📁 Save to Folder…', '📁 حفظ في مجلد…'),
 ' — اجازه بدهید': (' — allow access', ' — اسمح بالوصول'),
 'هر اوردر در پوشهٔ خودش:': ('Each order in its own folder:', 'كل طلب في مجلده:'),
 ' با «📂 باز کردن پوشه» پوشهٔ یک اوردر (مثلاً 125) را باز کنید، یا با «🗂 وارد کردن همهٔ پوشه‌ها» پوشهٔ اصلی را بدهید تا همهٔ پوشه‌های داخلش (123، 124، 125 …) یک‌جا وارد شوند. از آن به بعد هر تغییر خودکار در همان پوشه ذخیره می‌شود (فایل HTML + پشتیبان JSON) و PDF و Excel هم همان‌جا ذخیره می‌شوند. برای اوردر جدید: «📄 اوردر جدید» و بعد دکمهٔ «📁 ذخیره در پوشه…» بالای صفحه (در همان پنجره می‌توانید پوشهٔ جدید بسازید).':
   (' open one order folder (e.g. 125) with “📂 Open Folder”, or pick your main folder with “🗂 Import All Folders” to bring in every order folder inside it (123, 124, 125 …). From then on every change is saved automatically in that folder (HTML file + JSON backup), and PDF and Excel are saved there too. New order: “📄 New Order”, then “📁 Save to Folder…” at the top (you can create a new folder in that window).',
    ' افتح مجلد طلب (مثلاً 125) عبر «📂 فتح مجلد»، أو اختر المجلد الرئيسي عبر «🗂 استيراد كل المجلدات» لإدخال كل مجلدات الطلبات بداخله. بعدها يُحفظ كل تغيير تلقائياً في نفس المجلد (ملف HTML + نسخة JSON)، وكذلك PDF وExcel. لطلب جديد: «📄 طلب جديد» ثم «📁 حفظ في مجلد…» في الأعلى.'),
 'باز کردن': ('Open', 'فتح'), 'کپی': ('Copy', 'نسخ'), 'حذف': ('Delete', 'حذف'),
 'هنوز اوردری نیست': ('No orders yet', 'لا توجد طلبات بعد'),
 'اوردر جدید ساخته شد': ('New order created', 'تم إنشاء طلب جديد'),
 'کپی ساخته شد': ('Copy created', 'تم إنشاء نسخة'), 'حذف شد': ('Deleted', 'تم الحذف'),
 'برنامه نصب شد ✓': ('App installed ✓', 'تم تثبيت التطبيق ✓'),
 'همهٔ اوردرها داخل همین برنامه ذخیره می‌شوند': ('All orders are stored inside this app', 'كل الطلبات محفوظة داخل هذا التطبيق'),
 ' و هر تغییر خودکار ذخیره می‌شود. ': (' and every change is saved automatically. ', ' وكل تغيير يُحفظ تلقائياً. '),
 'فایل‌های قدیمی': ('Old files', 'الملفات القديمة'),
 ' (HTML، JSON یا Excel) را با «📂 باز کردن فایل» وارد کنید. هر چند وقت یک بار «⬇ پشتیبان همهٔ اوردرها» بگیرید و همان فایل را با «باز کردن فایل» برگردانید.':
   (' (HTML, JSON or Excel): import them with “📂 Open File”. Now and then make a “⬇ Back Up All Orders” file; restore it with “Open File”.',
    ' (HTML أو JSON أو Excel): استوردها عبر «📂 فتح ملف». خذ «⬇ نسخ احتياطي لكل الطلبات» من حين لآخر واسترجعه عبر «فتح ملف».'),
 ' خودکار — هر تغییر همان لحظه داخل برنامه ذخیره می‌شود. برای فرستادن: «📤 فایل HTML»، PDF یا Excel.':
   (' automatic — every change is saved inside the app right away. To send: “📤 HTML File”, PDF or Excel.',
    ' تلقائي — كل تغيير يُحفظ داخل التطبيق فوراً. للإرسال: «📤 ملف HTML» أو PDF أو Excel.'),
}
en = {k: v[0] for k, v in NEW.items()}; ar = {k: v[1] for k, v in NEW.items()}
app = rep(app, "const UI_LANG_KEY='almared.order.interfaceLanguage';",
  "Object.assign(UI_MAPS.en," + json.dumps(en, ensure_ascii=False) + ");\n"
  "Object.assign(UI_MAPS.ar," + json.dumps(ar, ensure_ascii=False) + ");\n"
  "const UI_LANG_KEY='almared.order.interfaceLanguage';")

(OUT / 'index.html').write_bytes((html_head + app).encode('utf-8'))
print('ok', (OUT / 'index.html').stat().st_size)
