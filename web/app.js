'use strict'
const el = id => document.getElementById(id)
const segment = encodeURIComponent
let dirty=false, ar=false, token='', task='', selected=null, busy=false
const presets={lead:['run','files','read','stop','fork'],developer:['run','files','read','stop'],observer:['read']}
let commandSeconds=10
let vm=false
const t=(en,arabic)=>ar?arabic:en
const usd=n=>'$'+(n/1e6).toFixed(6)
const boxUrl=()=>'/sandboxes/'+segment(selected.id)
const set=(id,value)=>{el(id).textContent=value}
function status(message,error=false) {
  set('status',message)
  el('status').classList.toggle('error',error)
}
function route(){
  const page=['console','docs'].includes(location.hash.slice(1))?location.hash.slice(1):'home'
  for(const section of document.querySelectorAll('main>section')) section.hidden=section.id!==page
  for(const a of document.querySelectorAll('nav a')){
    if(a.hash==='#'+page) a.setAttribute('aria-current','page')
    else a.removeAttribute('aria-current')
  }
  window.scrollTo(0,0)
}
addEventListener('hashchange',route)
el('language').onclick=()=>{
  ar=!ar
  const next=new URL(location.href)
  if(ar) next.searchParams.set('lang','ar')
  else next.searchParams.delete('lang')
  history.replaceState(null,'',next)
  document.documentElement.lang=t('en','ar')
  document.documentElement.dir=t('ltr','rtl')
  el('overview').href=t('/overview','/overview?lang=ar')
  el('language').lang=t('ar','en')
  set('language',t('العربية','English'))
  for(const node of document.querySelectorAll('[data-ar]')){
    node.dataset.en??=node.textContent
    node.textContent=t(node.dataset.en,node.dataset.ar)
  }
  status(token?t('Connected','متصل'):t('Connect a scoped key to begin.','اربط مفتاح المهمة للبدء.'))
  if(token&&!busy) perform(refresh)
}
function clearEditor(){
  el('save').reset()
  el('run').reset()
  if(vm){
    el('path').value='data.json'
    el('contents').value='[12, 18, 30]'
    el('command').value='json-summary data.json'
  }
  set('output','')
  set('result','')
  dirty=false
  updateSize()
}
function discard(){
  return !dirty||confirm(t('Discard unsaved changes?','هل تريد تجاهل التغييرات غير المحفوظة؟'))
}
function updateSize(){
  const size=new TextEncoder().encode(el('contents').value).length
  set('bytes',size+' / 65,536 B'+(dirty?t(' · Unsaved',' · غير محفوظ'):''))
  el('contents').setCustomValidity(size>65536?t('File too large','حجم الملف كبير جداً'):'')
}
el('save').oninput=()=>{dirty=true;updateSize()}
el('new').onclick=()=>{
  if(!discard()) return
  el('contents').value=el('path').value=''
  dirty=false
  updateSize()
  el('path').focus()
}
function estimate(){
  set('estimate',usd(Number(el('cap').value))+' · '+Number((Number(el('ttl').value)/60).toFixed(2))+' min')
}
el('create').oninput=estimate
estimate()
function reset(){
  forgetLive()
  setMode(false)
  token=''
  task=''
  selected=null
  el('access').open=true
  el('workspace').hidden=true
  el('selected').hidden=true
  for(const id of ['key','owner','keyid']) el(id).value=''
  for(const id of ['log','list','active','output','invoice','usage','box','available','held','spent']) set(id,'')
  for(const id of ['periods','net','tree','mode','context','inventory','warning','cost','cpu','ram','reserve','percent']) set(id,'')
  set('measurements','')
  for(const id of ['workers','slots','seconds','retention','permissions','alerts','alertnote','asof']) set(id,'')
  uncertain.clear()
  el('allocation').value=0
  clearEditor()
}
el('clear').onclick=()=>{if(discard()){reset();location.reload()}}
addEventListener('pagehide',reset)
async function perform(action){
  if(busy) return
  busy=true
  el('controls').disabled=true
  el('language').disabled=true
  status(t('Working…','جارٍ التنفيذ…'))
  try{
    await action()
    status(t('Done','تم'))
  } catch(error){
    status(t('Request failed. ','تعذر تنفيذ الطلب. ')+(error.publicMessage||t('Check your local server and refresh.','تحقق من الخادم المحلي وحدّث الصفحة.')),true)
  } finally{
    busy=false
    el('controls').disabled=false
    el('language').disabled=false
  }
}
function fail(message,code){
  const e=new Error()
  e.publicMessage=message
  e.code=code
  throw e
}
// Keep only request digests and replay metadata in memory during uncertain delivery.
const uncertain=new Map()
async function api(path,method='GET',body,auth=token,revision=null,signal){
  if(!auth) fail(t('Enter a token.','أدخل رمز الوصول.'))
  const headers={Authorization:'Bearer '+auth}
  const payload=JSON.stringify(body)
  let fingerprint
  if(method!=='GET'){
    const bytes=new TextEncoder().encode(JSON.stringify([auth,method,path,payload]))
    fingerprint=String(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)))
    const original=uncertain.get(fingerprint)??{key:crypto.randomUUID(),revision}
    uncertain.set(fingerprint,original)
    headers['Idempotency-Key']=original.key
    revision=original.revision
  }
  if(revision!==null) headers['If-Match']='"'+revision+'"'
  if(body) headers['Content-Type']='application/json'
  for(let attempt=0;attempt<3;attempt++){
    let response,result
    try{
      const timeout=AbortSignal.timeout(15000)
      response=await fetch('/v1'+path,{method,headers,body:payload,
        cache:'no-store',credentials:'omit',redirect:'error',signal:signal?AbortSignal.any([signal,timeout]):timeout})
      if(response.ok&&path.includes('/events?')) return response
      if(response.status!==204) result=await response.json()
      if(response.status>=500||response.status===429) throw new Error()
    }catch(error){
      if(signal?.aborted) throw error
      if(attempt<2){
        await new Promise(resolve=>setTimeout(resolve,150*(attempt+1)))
        continue
      }
      if(fingerprint) fail(t('Delivery uncertain. Retry unchanged in this tab.','تعذر التأكد من وصول الطلب. أعد المحاولة دون تغييرات في علامة التبويب نفسها.'))
      throw error
    }
    if(response.status===409&&path==='/keys'&&result.code==='KEY_ALREADY_ISSUED'&&result.key_id){
      el('keyid').value=result.key_id
      await api('/keys/'+segment(result.key_id),'DELETE',undefined,auth)
      uncertain.delete(fingerprint)
      fail(t('Lost key revoked. Issue a new key.','تم إلغاء المفتاح المفقود. أصدر مفتاحاً جديداً.'))
    }
    uncertain.delete(fingerprint)
    if(!response.ok){
      const hint={
        AUTH:t('Check the key or issue a fresh one.','تحقق من المفتاح أو أصدر مفتاحاً جديداً.'),
        SCOPE:t('This key lacks permission.','لا يملك هذا المفتاح الصلاحية المطلوبة.'),
        BUDGET:t('Check available credit and task limits.','راجع الرصيد المتاح وحدود المهمة.'),
        NO_RESULT:t('Run json-summary data.json first.','شغّل json-summary data.json أولاً.'),
        DATA:t('Check the integers saved in data.json.','تحقق من الأعداد الصحيحة في data.json.'),
        STATE:t('Refresh to check whether the sandbox has expired.','حدّث الصفحة للتحقق من انتهاء صلاحية البيئة.'),
        REVISION:t('Refresh before editing again.','حدّث الصفحة قبل التعديل مرة أخرى.'),
        BUSY:t('Wait for the current job, then refresh.','انتظر انتهاء العملية ثم حدّث الصفحة.'),
        TERMINAL_CLOSED:t('Session closed. Check the last output.','انتهت الجلسة. راجع آخر المخرجات.'),
        INPUT_LIMIT:t('Input limit reached. Choose Quit.','بلغت حد الإدخال. اختر خروج.'),
        TERMINAL_UNAVAILABLE:t('Live terminal unavailable. Refresh.','الطرفية التفاعلية غير متاحة. حدّث الصفحة.'),
        GONE:t('Output expired. Start a new session.','انتهت صلاحية المخرجات. ابدأ جلسة جديدة.'),
        UNSUPPORTED_COMMAND:t('Try a command from the examples.','جرّب أمراً من الأمثلة.')
      }[result.code]
      if(response.status===401&&auth===token) reset()
      fail([hint,response.status,result.code,result.request_id].filter(Boolean).join(' · '),result.code)
    }
    return result
  }
}
async function settle(op){
  const deadline=Date.now()+30000
  while(op.status==='pending'){
    if(Date.now()>deadline) fail(t('Still pending. Refresh before retrying.','العملية معلّقة. حدّث الصفحة قبل المحاولة.'))
    await new Promise(r=>setTimeout(r,300))
    op=await api('/operations/'+segment(op.id))
  }
  if(op.status!=='succeeded') fail([t('Operation failed','فشلت العملية'),op.error].filter(Boolean).join(' · '))
  return op.resource
}
function log(message){
  const row=document.createElement('li')
  row.textContent=new Date().toLocaleTimeString()+' · '+message
  el('log').prepend(row)
  if(el('log').childElementCount>50) el('log').lastChild.remove()
}
function account(info,alerts){
  const can=scope=>info.scopes.includes(scope)
  set('permissions',info.scopes.join(' · '))
  el('newbox').hidden=!can('run')
  el('save').hidden=!can('files')
  el('terminal').hidden=!(can('files')&&can('run'))
  const limits=['workers','slots','seconds','retention']
  el('policy').hidden=!limits.every(k=>Number.isInteger(info[k])&&info[k]>0)
  if(!el('policy').hidden){
    for(const k of limits) set(k,info[k]+(k==='seconds'||k==='retention'?t(' s',' ث'):''))
    commandSeconds=info.seconds
  }
  const time=ms=>new Date(ms).toLocaleString(t('en-GB','ar'))
  set('asof',t('Updated ','آخر تحديث ')+time(Date.now()))
  set('alerts','')
  set('alertnote',alerts.length?'':t('No spending thresholds crossed.','لم يتجاوز الإنفاق أي عتبة.'))
  for(const event of alerts.slice().reverse()){
    const item=document.createElement('li')
    const level=event.action.replace(/^budget-/,'')
    item.textContent=t('Task spending reached ','بلغ إنفاق المهمة ')+level+'% · '+time(event.happened*1000)
    el('alerts').append(item)
  }
  return can
}
function setMode(enabled){
  if(vm===enabled) return
  vm=enabled
  el('cap').min=vm?'600':'140'
  if(vm&&Number(el('cap').value)<600) el('cap').value='50000'
  el('ttl').max=vm?'45':'3600'
  el('ttl').value=vm?'45':'600'
  estimate()
  el('vmguide').hidden=el('vmhint').hidden=!vm
  el('new').hidden=el('path').readOnly=el('command').readOnly=vm
  for(const button of el('examples').children) button.hidden=vm!==button.classList.contains('vm')
  clearEditor()
}
async function refresh(){
  el('bill').hidden=true
  updateSize()
  const [info,balance,inventory,alerts]=await Promise.all([api('/system'),api('/balance'),api('/sandboxes'),api('/alerts')])
  task=info.task
  set('mode',info.mode)
  set('context',[info.org,info.project,info.agent].filter(Boolean).join(' / '))
  const can=account(info,alerts.items)
  const linux=el('mode').textContent==='linux-dev'
  setMode(info.mode==='firecracker-dev')
  el('template').options[0].textContent=vm?(info.template||'python-v1'):'python-v1'
  if(vm){
    el('policy').hidden=true
    el('vmguide').hidden=!can('run')||!can('files')
    el('cap').min=String(info.minimum_u||600)
    el('ttl').max=String(info.max_lifetime_s||45)
    commandSeconds=3
  }
  set('warning',linux?t('Fixed Linux commands · measured usage · trusted test data only','أوامر لينكس محددة · استخدام مقاس · بيانات اختبار موثوقة فقط')
    :t('Preset commands · simulated usage','أوامر محددة · استخدام تجريبي'))
  for(const button of document.querySelectorAll('.linux')) button.hidden=!linux
  if(vm) set('warning',t('Firecracker · 45 s VM limit · synthetic numbers only','فايركراكر · حد الآلة ٤٥ ثانية · أرقام تجريبية فقط'))
  set('active',task+' · '+usd(balance.cap_u))
  for(const name of ['available','spent','held']) set(name,usd(balance[name+'_u']))
  const allocated=balance.held_u+balance.spent_u
  const ratio=allocated/(balance.cap_u||1)
  el('allocation').value=ratio
  set('percent',t('Held + spent','المحجوز والمستهلك')+' · '+Number((ratio*100).toFixed(4))+'%')
  const entries=inventory.items
  const active=entries.filter(item=>item.state!=='TERMINATED').length
  set('inventory',entries.length?t(active+' open of '+entries.length,active+' مفتوحة من '+entries.length):'')
  el('receipt').disabled=!!active||!entries.length
  set('pending',el('receipt').disabled?t('Terminate all sandboxes to unlock the task receipt.','أنهِ جميع البيئات لإتاحة إيصال المهمة.'):'')
  set('list',entries.length?'':t('No sandboxes for this task yet.','لا توجد بيئات لهذه المهمة.'))
  const id=selected?.id
  if(live && (live.box!==id || !entries.some(item=>item.id===id&&item.state==='READY'))) forgetLive()
  selected=null
  el('selected').hidden=true
  for(const item of entries){
    const b=document.createElement('button')
    b.type='button'
    b.textContent=item.state+' · '+item.id
    b.setAttribute('aria-pressed',String(item.id===id))
    b.onclick=()=>perform(async()=>{
      if(item.id!==selected?.id) {
        if(!discard()) return
        clearEditor()
      }
      selected=item
      await refresh()
      el('selected').scrollIntoView({block:'nearest'})
    })
    el('list').append(b)
  }
  if(entries.some(item=>item.id===id)){
    const path='/sandboxes/'+segment(id)
    const [box,usage]=await Promise.all([api(path),api(path+'/usage')])
    if(box.id!==id) fail(t('Sandbox mismatch','بيئة غير مطابقة'))
    selected=box
    configureLive(info,can)
    set('box',box.state+' · '+box.id)
    set('usage',JSON.stringify(usage,null,2))
    set('cpu',usage.cpu_us/1e6+' s')
    set('ram',usage.ram_mib_us/1e6+' MiB·s')
    set('cost',usd(usage.spent_u))
    el('metered').hidden=!vm||!Number.isInteger(usage.measured_u)
    if(!el('metered').hidden) set('measured',usd(usage.measured_u))
    set('reserve',usd(usage.held_u))
    el('samples').hidden=true
    set('measurements','')
    if(linux||vm){
      el('samples').querySelector('caption').textContent=vm?
        t('MicroVM measurements by phase','قياسات الآلة الافتراضية حسب المرحلة'):
        t('Linux command measurements','قياسات أوامر لينكس')
      const columns=el('samples').querySelectorAll('th')
      columns[0].textContent=vm?t('Phase','المرحلة'):t('Operation','العملية')
      columns[4].textContent=vm?t('Storage','التخزين'):t('Files','الملفات')
      columns[5].textContent=vm?t('Tasks','المهام'):t('Exit','رمز الخروج')
      const samples=await api(path+'/samples')
      for(const item of samples.items){
        const row=el('measurements').insertRow()
        for(const value of [vm?item.phase:item.id,item.cpu_us/1000+' ms',item.wall_us/1000+' ms',item.peak_kib+' KiB',item.stored_bytes+' B',vm?item.pids:item.exit_code]){
          row.insertCell().textContent=value
        }
      }
      el('samples').hidden=!samples.items.length
    }
    if(box.state==='READY'&&can('files')) await fileTree()
    if(box.state==='TERMINATED') clearEditor()
    el('editor').hidden=!can('files')||box.state!=='READY'
    el('fork').hidden=!can('run')||!can('fork')||(vm?(!can('files')||info.workers<2||box.state!=='PAUSED'):box.state!=='READY')
    el('pause').hidden=!can('run')||box.state!=='READY'
    el('resume').hidden=!can('run')||box.state!=='PAUSED'
    el('stop').hidden=!can('stop')||['TERMINATED','PURGED'].includes(box.state)
    el('selected').hidden=false
  }
  el('workspace').hidden=false
}
async function connect(scoped,id=''){
  reset()
  token=scoped
  el('keyid').value=id
  await refresh()
  el('access').open=false
  if(vm&&!el('vmguide').hidden) el('vmguide').scrollIntoView({block:'center'})
  log(t('Connected','تم الاتصال'))
}
function form(id,handler){
  el(id).onsubmit=event=>{event.preventDefault();perform(handler)}
}
form('connect',()=>connect(el('key').value.trim()))
form('issue',async()=>{
  const owner=el('owner').value.trim()
  el('owner').value=''
  const key=await api('/keys','POST',{project:el('project').value.trim(),task:el('task').value.trim(),
    scopes:presets[el('preset').value],ttl_s:3600},owner)
  await connect(key.token,key.id)
})
const catalogNames={organizations:['org'],projects:['org','project'],tasks:['org','project','task','agent']}
function showFields(){
  for(const name of catalogNames.tasks){
    const input=el(name+'Name')
    input.disabled=input.parentElement.hidden=!catalogNames[el('kind').value].includes(name)
    input.pattern=el('orgName').pattern
  }
}
el('kind').onchange=showFields
showFields()
form('register',async()=>{
  const kind=el('kind').value
  const data={cap_u:Number(el('catalogCap').value)}
  for(const name of catalogNames[kind]) data[name]=el(name+'Name').value.trim()
  const owner=el('owner').value.trim()
  el('owner').value=''
  set('savedResource','')
  const saved=await api('/'+kind,'POST',data,owner)
  set('savedResource',t('Saved ','تم الحفظ ')+saved.id+' · '+usd(saved.cap_u))
  if(kind==='tasks'){
    el('task').value=data.task
    el('project').value=data.project
  }else{
    el('kind').value=kind==='organizations'?'projects':'tasks'
    showFields()
  }
})
form('revoke',async()=>{
  const owner=el('owner').value.trim()
  el('owner').value=''
  await api('/keys/'+segment(el('keyid').value.trim()),'DELETE',undefined,owner)
  reset()
})
form('create',()=>provision(false))
el('fork').onclick=()=>perform(()=>provision(true))
async function provision(fork){
  if(!el('create').reportValidity()||!discard()) return
  const options={task,template:el('template').value,
    budget_u:Number(el('cap').value),ttl_s:Number(el('ttl').value)}
  if(fork&&!confirm((vm?t('Restore this checkpoint into a separately billed VM? ','هل تريد استعادة نقطة الحفظ في آلة مستقلة بتكلفة منفصلة؟ '):t('Copy saved files to a new sandbox? ','نسخ الملفات المحفوظة إلى بيئة جديدة؟ '))+el('estimate').textContent)) return
  const op=fork?await edit('/fork','POST',options):await api('/sandboxes','POST',options)
  selected={id:await settle(op)}
  clearEditor()
  if(vm&&fork) el('command').value='last-result'
  log((fork?t('Forked ','تم نسخ '):t('Created ','تم إنشاء '))+selected.id)
  await refresh()
  if(vm) el('selected').scrollIntoView({block:'start'})
}
el('refresh').onclick=()=>perform(refresh)
async function edit(path,method='POST',data){
  return api(boxUrl()+path,method,data,token,selected.revision)
}
for(const action of ['pause','resume','stop']){
  el(action).onclick=()=>perform(async()=>{
    if(action==='stop'&&!confirm(t('Terminate this sandbox?','هل تريد إنهاء هذه البيئة؟'))) return
    await settle(action==='stop'?await api(boxUrl(),'DELETE'):await edit('/'+action))
    if(vm&&action==='resume') el('command').value='last-result'
    log(el(action).textContent+' · '+selected.id)
    await refresh()
  })
}
form('save',async()=>{
  if(vm){
    let values
    try{values=JSON.parse(el('contents').value)}catch{}
    if(!Array.isArray(values)||!values.length||values.length>256||
       !values.every(n=>Number.isInteger(n)&&Math.abs(n)<=1000000)){
      fail(t('Use a JSON array of 1–256 integers between −1,000,000 and 1,000,000.',
             'استخدم مصفوفة JSON من ١ إلى ٢٥٦ عدداً صحيحاً بين سالب مليون ومليون.'))
    }
    el('contents').value=JSON.stringify(values)
  }
  await settle(await edit('/files','PUT',{path:el('path').value,text:el('contents').value}))
  dirty=false
  log(t('File saved','تم حفظ الملف'))
  await refresh()
})
async function loadFile(path){
  if(!discard()) return
  const file=await api(boxUrl()+'/files?path='+segment(path))
  el('path').value=file.path
  el('contents').value=file.text
  dirty=false
  updateSize()
}
el('load').onclick=()=>perform(()=>loadFile(el('path').value))
async function fileTree(){
  set('tree','')
  try{
    const {files}=await api(boxUrl()+'/tree')
    if(!files.length) set('tree',vm?t('Save data.json to begin.','احفظ data.json للبدء.'):t('Save hello.py to begin.','احفظ hello.py للبدء.'))
    for(const file of files){
      const button=document.createElement('button')
      button.type='button'
      button.textContent=file.path+' · '+file.bytes+' B'
      button.onclick=()=>perform(()=>loadFile(file.path))
      el('tree').append(button)
    }
  }catch(error){
    set('tree',error.publicMessage||t('Cannot list files','تعذر عرض الملفات'))
  }
}
for(const command of ['json-summary data.json','last-result']){
  const button=document.createElement('button')
  button.type='button'
  button.className='vm'
  button.hidden=true
  button.textContent=command
  el('examples').append(button)
}
for(const button of el('examples').children) button.onclick=()=>{
  el('command').value=button.textContent
  el('command').focus()
}
// Only advance the replay cursor after a complete frame has been validated.
async function* frames(events,after){
  let buffer=''
  for await(const chunk of events.body.pipeThrough(new TextDecoderStream())){
    buffer+=chunk
    if(buffer.length>1048576) throw new Error()
    const lines=buffer.split('\n')
    buffer=lines.pop()
    for(const line of lines){
      if(!line.startsWith('data:')) continue
      const frame=JSON.parse(line.slice(5))
      if(frame.seq!==++after) throw new Error()
      yield frame
    }
  }
}
form('run',async()=>{
  set('output','')
  set('result','')
  const argv=el('command').value.trim().split(/\s+/)
  if(argv.length===2&&argv[0]==='pty-demo'&&argv[1]==='live'){
    fail(t('Use Start session in Live terminal.','اختر بدء الجلسة في الطرفية التفاعلية.'))
  }
  if(vm&&argv[0]==='json-summary'&&dirty) fail(t('Save data.json before running.','احفظ data.json قبل التشغيل.'))
  const op=await edit('/commands','POST',{argv,timeout_s:commandSeconds})
  const deadline=Date.now()+(4*commandSeconds+25)*1000
  let terminal=false, seq=0
  while(!terminal&&Date.now()<deadline){
    const events=await api('/operations/'+segment(op.id)+'/events?after='+seq)
    for await(const frame of frames(events,seq)){
      if(terminal) throw new Error()
      seq=frame.seq
      terminal=['exit','timeout','cancelled'].includes(frame.channel)
      const lineNode=document.createElement('span')
      if(frame.channel==='stderr') lineNode.className='stderr'
      lineNode.textContent=terminal?'\n'+frame.channel+' '+(frame.exit_code??''):frame.data
      el('output').append(lineNode)
      el('output').scrollTop=el('output').scrollHeight
      if(terminal) set('result',frame.channel==='exit'&&frame.exit_code===0?t('Succeeded','نجح الأمر'):t('Command failed','فشل الأمر'))
      if(el('output').textContent.length>1048576) throw new Error()
    }
    if(!terminal) await new Promise(resolve=>setTimeout(resolve,300))
  }
  if(!terminal) fail(t('Incomplete output','مخرجات غير مكتملة'))
  await settle(op)
  log(t('Command finished','اكتمل الأمر'))
  await refresh()
})
let live=null
function forgetLive(){
  live?.controller.abort()
  live=null
  el('livePanel').hidden=true
  el('launch').disabled=true
  set('transcript','')
  set('liveState','')
}
function configureLive(info,can){
  const enabled=['linux-dev','firecracker-dev'].includes(info.mode)&&info.live_terminal===true&&selected.state==='READY'
                &&can('read')&&can('run')&&can('files')
  if(!enabled) forgetLive()
  el('launch').disabled=!enabled||!!(live&&!live.done)
  el('cancelLive').hidden=!can('stop')
  set('liveHint',enabled
    ?t('Use 3, 7 and 11 for up to seven calculations. Resize up to 16 times. Session limit is '+info.seconds+' seconds.',
       'استخدم ٣ و٧ و١١ لإجراء سبع عمليات حسابية وتغيير الحجم حتى ١٦ مرة. مدة الجلسة بالثواني '+info.seconds+'.')
    :t('Unavailable. Requires a ready local Linux sandbox with the built-in SQLite worker and read, run and files permissions.',
       'غير متاحة. تتطلب بيئة لينكس محلية جاهزة مع عامل SQLite المدمج وصلاحيات القراءة والتشغيل والملفات.'))
  if(live) drawLive()
}
function drawLive(){
  const locked=live.done||!live.id||live.sending||live.closing
  el('quit').disabled=locked||live.offline
  el('sum').disabled=el('count').disabled=el('quit').disabled||live.calcs>=7
  el('resize').disabled=el('rows').disabled=el('cols').disabled=el('quit').disabled||live.sizes>=16
  el('cancelLive').disabled=live.done||!live.id||live.sending||live.cancelling
  el('reconnect').hidden=!live.offline||live.done
  el('launch').disabled=!live.done
  set('liveState',live.offline&&!live.done
    ?t('Stream interrupted. Reconnect to resume output.','انقطع البث. أعد الاتصال لمتابعة المخرجات.')
    :live.error||t(...live.message))
  el('liveState').classList.toggle('error',!!(live.error||live.offline))
}
function finishLive(session,message,error){
  session.done=true
  session.offline=false
  session.message=message
  session.error=error
  drawLive()
  if(session.id&&!busy) perform(refresh)
}
async function readLive(session){
  session.offline=false
  session.error=''
  session.message=['Connected','متصل']
  drawLive()
  try{
    const stream=await api(session.path+'/events?after='+session.seq,'GET',undefined,token,null,session.controller.signal)
    for await(const frame of frames(stream,session.seq)){
      if(session!==live) return
      const end=['exit','timeout','cancelled'].includes(frame.channel)
      const output=el('transcript')
      const line=end?'\n'+frame.channel+' '+(frame.exit_code??''):frame.data
      if(typeof line!=='string'||output.textContent.length+line.length>1048576) throw new Error()
      output.append(line)
      output.scrollTop=output.scrollHeight
      session.seq=frame.seq
      if(end){
        const message=frame.channel==='timeout'?['Time limit reached','انتهت المهلة']
          :frame.channel==='cancelled'?['Job cancelled','أُلغيت العملية']
          :frame.exit_code===0?['Session ended','انتهت الجلسة']:['Session failed','فشلت الجلسة']
        return finishLive(session,message)
      }
    }
  }catch(error){
    if(session!==live){
      if(!token&&error.code==='AUTH') status(error.publicMessage,true)
      return
    }
    if(['GONE','SCOPE','NOT_FOUND'].includes(error.code)) return finishLive(session,[],error.publicMessage)
  }
  if(session===live){
    session.offline=true
    drawLive()
  }
}
el('launch').onclick=()=>perform(async()=>{
  forgetLive()
  const session=live={box:selected.id,seq:0,calcs:0,sizes:0,controller:new AbortController(),
                      message:['Starting…','جارٍ البدء…']}
  el('livePanel').hidden=false
  drawLive()
  try{
    const op=await edit('/commands','POST',{argv:['pty-demo','live'],timeout_s:commandSeconds})
    if(session!==live) return
    session.id=op.id
    session.path='/operations/'+segment(op.id)
    readLive(session)
  }catch(error){
    if(session===live) finishLive(session,[],error.publicMessage||t('Launch failed.','تعذر بدء الجلسة.'))
    throw error
  }
})
el('reconnect').onclick=()=>readLive(live)
async function sendLive(data){
  const session=live
  session.sending=true
  session.error=''
  drawLive()
  try{
    await api(session.path+(data?'/terminal':'/cancel'),'POST',data,token,null,session.controller.signal)
    if(session!==live||session.done) return
    if(!data) session.cancelling=true
    if(!data||data.input==='quit') session.closing=true
    else if(data.input) session.calcs++
    else session.sizes++
    session.message=['Request accepted. Watch output for confirmation.','قُبل الطلب. تابع المخرجات للتأكد.']
  }catch(error){
    if(session===live&&!session.done){
      session.error=error.publicMessage||t('Delivery failed. Retry.','تعذر الإرسال. أعد المحاولة.')
      if(['TERMINAL_CLOSED','ALREADY_COMPLETE'].includes(error.code)) session.closing=true
    }else if(!token&&error.code==='AUTH') status(error.publicMessage,true)
  }finally{
    session.sending=false
    if(session===live) drawLive()
  }
}
for(const input of ['sum','count','quit']) el(input).onclick=()=>sendLive({input})
el('cancelLive').onclick=()=>sendLive()
el('resizeLive').onsubmit=event=>{
  event.preventDefault()
  sendLive({rows:el('rows').valueAsNumber,cols:el('cols').valueAsNumber})
}
el('receipt').onclick=()=>perform(async()=>{
  const bill=await api('/tasks/'+segment(task)+'/receipt')
  set('invoice',JSON.stringify(bill,null,2))
  set('net',t('Net cost','التكلفة الصافية')+' · '+usd(bill.net_u))
  set('periods','')
  for(const attempt of bill.attempts){
    for(const period of attempt.periods){
      const row=el('periods').insertRow()
      for(const value of [attempt.sandbox,period.utc_day,usd(period.gross_u),usd(period.refund_u),usd(period.gross_u-period.refund_u)]){
        row.insertCell().textContent=value
      }
    }
  }
  el('bill').hidden=false
})
el('download').onclick=()=>{
  const link=document.createElement('a')
  link.href=URL.createObjectURL(new Blob([el('invoice').textContent],{type:'application/json'}))
  link.download='vander-receipt.json'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}
status('Connect a scoped key to begin.')
if(new URLSearchParams(location.search).get('lang')==='ar') el('language').click()
route()
