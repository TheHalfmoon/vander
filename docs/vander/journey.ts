// Portable TypeScript using CommonJS and inferred types. No transpiler required.
const {readFileSync}=require('node:fs')
const assert=require('node:assert/strict')
const {join}=require('node:path')
function run(fail=false) {
  const rows=JSON.parse(readFileSync(join(__dirname,'journey.json'),'utf8'))
  function call(name='',body=JSON.parse('null')) {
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
      rows[1][2]=JSON.parse(readFileSync(join(__dirname,'failure.json'),'utf8'))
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
    const closed=new Map()
    function stop(k='') {
      if(!closed.has(k)) closed.set(k,call('terminate'))
      return closed.get(k)
    }
    stop('stop-b')
    assert.equal(stop('stop-b').resource,op.resource)
    assert.equal(closed.size,1)
    const receipt=call('usage')
    assert(!rows.length && receipt.final && !receipt.held_u && receipt.spent_u<=spec.budget_u)
    assert.equal(receipt.spent_u,fail?28:114)
    assert(!fail || receipt.stored_mib_us===0)
    console.log('closed',receipt.spent_u)
  }
}
run()
assert.throws(()=>run(true),/^Error: injected$/)
console.log('injected failure cleaned')


const bill=JSON.parse(readFileSync(join(__dirname,'receipt.json'),'utf8'))
let net=0,gross=0
for(const x of bill.attempts) {
  const n=BigInt(x.cpu_us)*1024n*BigInt(bill.cpu_u_per_hour)+BigInt(x.ram_mib_us)*BigInt(bill.ram_u_per_gib_hour)
    +BigInt(x.stored_mib_us)*BigInt(bill.stored_u_per_gib_hour)
  assert.equal(n/3686400000000n,BigInt(x.gross_u+x.absorbed_u))
  assert.equal(n%3686400000000n,BigInt(x.residual))
  assert(x.refund_u<=x.gross_u)
  gross+=x.gross_u
  net+=x.gross_u-x.refund_u
}
assert(net===bill.net_u && net===114 && gross<=bill.cap_u)
