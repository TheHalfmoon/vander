import {test} from 'node:test'
import assert from 'node:assert/strict'
import {Client, type TerminalControl} from './vander.ts'

test('terminal retries preserve the operation, control and key',async t=>{
  const sent:string[]=[]
  t.mock.method(globalThis,'fetch',async(url:string,opts:RequestInit)=>{
    assert(url.endsWith('/v1/operations/op/terminal'))
    assert.equal(opts.method,'POST')
    const headers=new Headers(opts.headers)
    assert.equal(headers.get('Idempotency-Key'),'resize')
    assert(!headers.has('If-Match'))
    sent.push(String(opts.body))
    if(sent.length===1)throw new TypeError('interrupted')
    return Response.json({id:'op',seq:1})
  })
  const ack=await new Client('fixture').terminal('op',{rows:1,cols:500},'resize')
  assert.deepEqual(ack,{id:'op',seq:1})
  assert.deepEqual(sent.map(value=>JSON.parse(value)),[{rows:1,cols:500},{rows:1,cols:500}])
})

test('terminal rejects invalid controls and unrelated acknowledgements',async t=>{
  const c=new Client('fixture')
  let calls=0
  t.mock.method(globalThis,'fetch',async(url:string,opts:RequestInit)=>{
    calls++
    assert.deepEqual(JSON.parse(String(opts.body)),{input:'sum'})
    return Response.json(calls===1?{id:'other',seq:1}:{id:'op',seq:0})
  })
  for(const control of [{},{input:'sum\nquit'},{rows:0,cols:5},{rows:2.5,cols:2},
    {rows:500,cols:501},{rows:1,cols:2,input:'quit'}]){
    await assert.rejects(c.terminal('op',control as TerminalControl),/control/)
  }
  await assert.rejects(c.terminal('op',{input:'sum'},''),/key/)
  assert.equal(calls,0)
  for(let i=0;i<2;i++)await assert.rejects(c.terminal('op',{input:'sum'}),/acknowledgement/)
})
