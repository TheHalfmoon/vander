const el = id => document.getElementById(id)
async function post(path, token, extra = {}) {
  const response = await fetch('/' + path, {method: 'POST',
    headers: {Authorization: 'Bearer ' + token, ...extra}})
  if (!response.ok) throw Error('Access denied')
  return response
}
for (const id of ['invite', 'control', 'revoke']) {
  el(id).onclick = async () => {
    const owner = el('owner').value
    el('owner').value = ''
    try {
      const response = await post(id, owner)
      el('grant').textContent = await response.text() || 'Revoked'
    } catch { el('grant').textContent = 'Owner access denied' }
  }
}
let handle = '', picture = ''
function clearView() {
  handle = ''
  el('frame').hidden = true
  el('frame').removeAttribute('src')
  URL.revokeObjectURL(picture)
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
    handle = await (await post('join', token)).text()
    el('status').textContent = 'Live'
    el('send').disabled = false
    poll(handle)
  } catch { el('status').textContent = 'Invitation denied' }
  finally { el('join').disabled = false }
}
el('send').onclick = async () => {
  try {
    await post('input', handle, {'X-Version': el('version').value})
    el('status').textContent = 'Version updated'
  } catch { el('status').textContent = 'Edit denied' }
}
