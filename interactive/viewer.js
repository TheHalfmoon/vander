const el = id => document.getElementById(id)
async function post(path, token, extra = {}) {
  const response = await fetch('/' + path, {method: 'POST',
    headers: {Authorization: 'Bearer ' + token, ...extra}})
  if (!response.ok) throw Error('Access denied')
  return response
}
for (const id of ['invite', 'control', 'review', 'persist', 'revoke', 'audit']) {
  if (!el(id)) continue
  el(id).onclick = async () => {
    const owner = el('owner').value
    el('owner').value = ''
    try {
      const response = await post(id, owner)
      if(id==='audit'){
        const info=await response.json()
        el('report').textContent=[
          info.joined?'Joined':'No viewer', info.recording?'Recording':'Not recording',
          info.recording_disabled?'Recording disabled':'', info.retained+' stored',
          info.dropped+' dropped', info.revoke_ns===null?'':'Last gate revoke '+info.revoke_ns+' ns',
          info.desktop ? info.desktop.frames+' desktop frames, '+info.desktop.png_bytes+' PNG bytes' : '',
          info.desktop ? info.desktop.app_cpu_us+' app CPU us, '+info.desktop.app_peak_kib+' KiB peak' : '',
          ...info.events.map(event=>event[2])
        ].filter(Boolean).join(' · ')
        return
      }
      el('report').textContent=''
      el('grant').textContent = await response.text() || 'Revoked'
    } catch { el('grant').textContent = 'Owner access denied' }
  }
}
let handle = '', picture = '', still = ''
function clearView() {
  handle = ''
  el('frame').hidden = true
  el('frame').removeAttribute('src')
  URL.revokeObjectURL(picture)
  URL.revokeObjectURL(still)
  el('still').removeAttribute('src')
  el('review-tools').hidden = el('still').hidden = true
  el('record').disabled = false
  el('pause').disabled = true
  el('send').disabled = true
  el('status').textContent = 'Disconnected'
}
async function poll(key) {
  if (handle !== key) return
  try {
    const blob = await (await post('frame', key)).blob()
    if (handle !== key) return
    URL.revokeObjectURL(picture)
    picture = URL.createObjectURL(blob)
    el('frame').src = picture
    el('frame').hidden = false
    setTimeout(() => poll(key), 300)
  } catch { if (handle === key) clearView() }
}
el('join').onclick = async () => {
  clearView()
  const token = el('ticket').value
  el('ticket').value = ''
  el('join').disabled = true
  try {
    const response=await post('join', token)
    handle = await response.text()
    const scopes = response.headers.get('X-Session-Scopes')?.split(' ') || []
    el('review-tools').hidden = !scopes.includes('record')
    el('persistent-notice').hidden = !scopes.includes('persist')
    el('status').textContent = 'Live'
    el('send').disabled = false
    poll(handle)
  } catch { el('status').textContent = 'Invitation denied' }
  finally { el('join').disabled = false }
}
for(const action of ['record','pause','capture','playback']){
  el(action).onclick=async()=>{
    const key=handle
    try{
      const response=await post(action,key)
      if(key!==handle) return
      if(action==='record'||action==='pause'){
        el('record').disabled=action==='record'
        el('pause').disabled=action==='pause'
        el('status').textContent=action==='record'?'Recording':'Recording paused'
        return
      }
      if(response.status===204){
        el('status').textContent='No recorded frames'
        return
      }
      const blob=await response.blob()
      if(key!==handle) return
      URL.revokeObjectURL(still)
      still=URL.createObjectURL(blob)
      el('still').src=still
      el('still').hidden=false
      el('status').textContent=action==='capture'?'Screenshot':'Recorded frame'
    }catch{if(handle===key) clearView()}
  }
}
addEventListener('pagehide',clearView)
el('send').onclick = async () => {
  try {
    await post('input', handle, {'X-Version': el('version').value})
    el('status').textContent = 'Version updated'
  } catch { el('status').textContent = 'Edit denied' }
}
