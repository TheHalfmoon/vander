// Portable TypeScript using CommonJS and inferred types. No transpiler required.
const {readFileSync}=require('node:fs')
const assert=require('node:assert/strict')
const {join}=require('node:path')
function run(fail=false) {
  const rows=JSON.parse(readFileSync(join(__dirname,'journey.json'),'utf8'))
  function call(name='',body=JSON.parse('null')) {
    const [action,expected,response]=rows.shift()
    assert.deepEqual([name,body],[action,expected])
    if (['poll','inspect','exec','write','pause','resume','terminate'].includes(name)) {
      assert.equal(response[name==='inspect'?'id':'resource'],op.resource)
      if (name!=='inspect') {
        assert.equal(response.error,null)
        assert.equal(response.status,name==='exec' && body.argv[0]==='python'?'pending':'succeeded')
      }
    }
    return response
  }
  const key=call('issue',{project:'demo',task:'demo-task',scopes:['run','files','read','stop'],ttl_s:900})
  assert(key.token)
  const spec={task:'demo-task',template:'python-v1',budget_u:50000,ttl_s:600}
  const op=call('create',spec)
  const stopKey='stop-'+op.resource
  let final,interim
  try {
    assert(op.status==='pending' && op.error===null)
    assert.equal(call('poll').id,op.id)
    assert.equal(call('inspect').state,'READY')
    call('write',{path:'hello.py',text:"print('ok')"})
    call('exec',{argv:['pip','install','--no-index','--find-links=/wheels','idna==3.10'],timeout_s:30})
    call('exec',{argv:['python','hello.py'],timeout_s:10})
    if (fail) {
      rows.splice(0,rows.length-3)
      rows[2][2]=JSON.parse(readFileSync(join(__dirname,'failure.json'),'utf8'))
      throw new Error('injected')
    }
    console.log(call('events').data.trim())
    assert.equal(call('events').exit_code,0)
    interim=call('usage')
    assert.equal(interim.final,false)
    assert(Math.min(interim.spent_u,interim.held_u)>=0)
    assert(interim.spent_u+interim.held_u<=spec.budget_u)
    call('pause')
    assert.equal(call('inspect').state,'PAUSED')
    call('resume')
    assert.equal(call('inspect').state,'READY')
  } finally {
    const requests=Array()
    function mockDelete(k='') {
      requests.push(k)
      return call('terminate')
    }
    const lost=mockDelete(stopKey)
    const replay=mockDelete(stopKey)
    assert.deepEqual(requests,[stopKey,stopKey])
    assert.deepEqual(lost,replay)
    assert.equal(replay.resource,op.resource)
    assert.equal(replay.status,'succeeded')
    const receipt=call('usage')
    assert(!rows.length && receipt.final && !receipt.held_u && receipt.spent_u<=spec.budget_u)
    assert.equal(receipt.spent_u,fail?28:114)
    assert(!fail || receipt.stored_mib_us===0)
    final=receipt
    console.log('closed',receipt.spent_u)
  }
  return {final,spec,created:op.resource,interim}
}
const {final,spec,created,interim}=run()
assert.throws(()=>run(true),/^Error: injected$/)
console.log('injected failure cleaned')


const bill=JSON.parse(readFileSync(join(__dirname,'receipt.json'),'utf8'))
assert.equal(bill.task,spec.task)
assert(spec.budget_u<=bill.cap_u && bill.cap_u===50000 && created!=='a')
assert.deepEqual([bill.tariff,bill.cpu_u_per_hour,bill.ram_u_per_gib_hour,bill.stored_u_per_gib_hour],['shadow-v1',25000,8000,150])
const expectedPeriods=new Map()
expectedPeriods.set('a',[['2026-12-31',28,28],['2027-01-01',28,28]])
expectedPeriods.set(created,[['2027-01-01',114,0]])
for (const a of bill.attempts) {
  assert.deepEqual(a.periods.map((x=Object())=>[x.utc_day,x.gross_u,x.refund_u]),expectedPeriods.get(a.sandbox))
}
assert.equal(new Set(bill.attempts.map((a=Object())=>a.sandbox)).size,bill.attempts.length)
assert.equal(bill.attempts.length,2)
const matched=bill.attempts.filter((a=Object())=>a.sandbox===created)
assert.equal(matched.length,1)
const lines=matched[0].periods
// Older attempts already closed in this sequential example. Count their gross before refunds.
let prior=0
for(const a of bill.attempts) if(a.sandbox!==created) for(const x of a.periods) prior+=x.gross_u
assert(prior+interim.spent_u+interim.held_u<=bill.cap_u)
for(const k of ['spent_u','cpu_us','ram_mib_us','stored_mib_us']) assert(0<=interim[k] && interim[k]<=final[k])
assert.deepEqual([interim.spent_u,interim.cpu_us,interim.ram_mib_us,interim.stored_mib_us],[57,3600000,14745600000,0])
for (const k of ['cpu_us','ram_mib_us','stored_mib_us','gross_u']) {
  assert.equal(lines.reduce((t=0,x=Object())=>t+x[k],0),final[k==='gross_u'?'spent_u':k])
}
for(const a of bill.attempts) assert.equal(new Set(a.periods.map((x=Object())=>x.utc_day)).size,a.periods.length)
let net=0,gross=0
for(const attempt of bill.attempts) for(const x of attempt.periods) {
  const n=BigInt(x.cpu_us)*1024n*BigInt(bill.cpu_u_per_hour)+BigInt(x.ram_mib_us)*BigInt(bill.ram_u_per_gib_hour)
    +BigInt(x.stored_mib_us)*BigInt(bill.stored_u_per_gib_hour)
  assert.equal(n/3686400000000n,BigInt(x.gross_u+x.absorbed_u))
  assert.equal(n%3686400000000n,BigInt(x.residual))
  assert(x.refund_u<=x.gross_u)
  gross+=x.gross_u
  net+=x.gross_u-x.refund_u
}
assert(net===bill.net_u && net===114 && gross===170 && gross<=bill.cap_u)
