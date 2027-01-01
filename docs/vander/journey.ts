// Offline fixture only. Node 24 built-in TypeScript stripping.
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
function run(fail=false) {
  const rows=JSON.parse(readFileSync(new URL('journey.json', import.meta.url),'utf8'))
  function call(name:string,body:unknown=null) {
    const [action,expected,response]=rows.shift()
    assert.deepEqual([name,body],[action,expected])
    return response
  }
  const key=call('issue',{project:'demo',scopes:['run','files','read','stop'],ttl_s:900})
  assert(key.token)
  const spec={task:'demo-task',template:'python-v1',budget_u:50000,ttl_s:600}
  const op=call('create',spec)
  try {
    assert.equal(call('poll').id,op.id)
    assert.equal(call('inspect').state,'READY')
    call('write',{path:'hello.py',text:"print('ok')"})
    call('exec',{argv:['pip','install','--no-index','--find-links=/wheels','idna==3.10'],timeout_s:30})
    call('exec',{argv:['python','hello.py'],timeout_s:10})
    if (fail) {
      rows.splice(0,rows.length-2)
      throw new Error('injected')
    }
    console.log(call('events').data.trim())
    assert.equal(call('events').exit_code,0)
    assert(call('usage').spent_u < spec.budget_u)
    call('pause')
    assert.equal(call('inspect').state,'PAUSED')
    call('resume')
    assert.equal(call('inspect').state,'READY')
  } finally {
    assert.equal(call('terminate').resource,op.resource)
    const receipt=call('usage')
    assert(!rows.length && receipt.final && !receipt.held_u && receipt.spent_u<=spec.budget_u)
    console.log('closed',receipt.spent_u)
  }
}
run()
assert.throws(()=>run(true),/^Error: injected$/)
console.log('injected failure cleaned')
