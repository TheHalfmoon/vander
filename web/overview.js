'use strict'
const el=id=>document.getElementById(id)
const modes=[...el('modes').children]
let arabic=new URLSearchParams(location.search).get('lang')==='ar'
function show(mode){
  const t=(en,ar)=>arabic?ar:en
  const vm=mode===2
  modes.forEach((button,i)=>button.setAttribute('aria-pressed',String(i===mode)))
  el('one').textContent=vm?
    t('Create a sandbox with the 45-second limit. Save the prefilled list of integers.','أنشئ بيئة بحد زمني ٤٥ ثانية واحفظ قائمة الأعداد الصحيحة الجاهزة.'):
    t('Create a sandbox. The default ceiling of 50,000 micro-units equals $0.05 in test credit.','أنشئ بيئة. الحد الافتراضي البالغ ٥٠ ألف وحدة يعادل ٠٫٠٥ دولار من الرصيد التجريبي.')
  el('two').textContent=vm?
    t('Run the summary. Pause, resume and run last-result to check guest memory.','شغّل أمر التلخيص ثم علّق الآلة واستأنفها وشغّل last-result للتحقق من الذاكرة.'):
    t('Save hello.py, select python hello.py and run it. Look for ok and exit code 0.','احفظ hello.py واختر python hello.py ثم شغّله. تحقق من ظهور ok ورمز الخروج صفر.')
  el('three').textContent=t('Terminate the sandbox, open the task receipt and revoke the temporary key.','أنه البيئة وافتح إيصال المهمة ثم ألغِ المفتاح المؤقت.')
  el('filename').textContent=vm?'data.json':'hello.py'
  el('example').textContent=vm?'[12, 18, 30]\n\n$ json-summary data.json\n$ last-result':"print('ok')\n\n$ python hello.py\nok"
  el('boundary').textContent=[
    t('The simulator matches a fixed example. No Python interpreter runs.','يطابق المحاكي مثالاً محدداً دون تشغيل مفسر بايثون.'),
    t('The local Linux worker accepts only approved commands and this exact Python example.','يقبل عامل لينكس المحلي الأوامر المعتمدة ومثال بايثون هذا فقط.'),
    t('Requires a configured Firecracker host. The guest accepts two commands and up to 256 integers from −1,000,000 to 1,000,000.','يتطلب مضيف فايركراكر مُعدّاً مسبقاً. يقبل الضيف أمرين وحتى ٢٥٦ عدداً صحيحاً بين سالب مليون ومليون.')
  ][mode]
}
function translate(){
  document.documentElement.lang=arabic?'ar':'en'
  document.documentElement.dir=arabic?'rtl':'ltr'
  document.title=arabic?'فاندر · بيئات محلية للوكلاء':'Vander · Local agent sandboxes'
  el('lang').lang=arabic?'en':'ar'
  el('lang').textContent=arabic?'English':'العربية'
  el('modes').setAttribute('aria-label',arabic?'وضع التشغيل':'Runtime')
  for(const node of document.querySelectorAll('[data-ar]')){
    node.dataset.en??=node.textContent
    node.textContent=arabic?node.dataset.ar:node.dataset.en
  }
  for(const link of document.links){
    if(link.pathname==='/') link.search=arabic?'?lang=ar':''
  }
  show(modes.findIndex(b=>b.getAttribute('aria-pressed')==='true'))
}
modes.forEach((button,i)=>button.onclick=()=>show(i))
el('lang').onclick=()=>{
  arabic=!arabic
  history.replaceState(null,'',location.pathname+(arabic?'?lang=ar':'')+location.hash)
  translate()
}
translate()
