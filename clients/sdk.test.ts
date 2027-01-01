import {test} from 'node:test'
import assert from 'node:assert/strict'
import {Client} from './vander.ts'

test('protocol rejects non-loopback destinations',()=>{
  assert.throws(()=>new Client('fixture','https://example.org'))
})

test('SSE chunks, duplicate sequence and auth',async t=>{
  const c=new Client('fixture')
  t.mock.method(globalThis,'fetch',async(url:string,opts:RequestInit)=>{
    assert(url.endsWith('/operations/o/events?after=0'))
    assert.equal(opts.redirect,'error')
    assert.equal(new Headers(opts.headers).get('Authorization'),'Bearer fixture')
    const bytes=new TextEncoder().encode('data: {"seq":1,"channel":"stdout","data":"مرحباً"}\r\n\r\ndata: {"seq":1}\n\ndata: {"seq":2,"channel":"exit","exit_code":0}\n\n')
    return new Response(new ReadableStream({
      start(controller){
        for(const b of bytes)controller.enqueue(new Uint8Array([b]))
        controller.close()
      }
    }))
  })
  const result=[]
  for await(const frame of c.events('o'))result.push(frame)
  assert.equal(result.length,2)
  assert.equal(result[0].data,'مرحباً')
  assert.equal(result[1].exit_code,0)
})

test('retry preserves identity and revision',async t=>{
  const keys=[]
  t.mock.method(globalThis,'fetch',async(url:string,opts:RequestInit)=>{
    if(opts.method==='GET')return Response.json({id:'b',revision:4})
    const h=new Headers(opts.headers)
    assert.equal(h.get('If-Match'),'"4"')
    keys.push(h.get('Idempotency-Key'))
    if(keys.length===1)return Response.json({}, {status:503,headers:{'Retry-After':'0'}})
    return Response.json({resource:'b',status:'succeeded'})
  })
  await new Client('fixture').pause('b')
  assert(keys[0] && keys[0]===keys[1])
})

test('cancellation, cursor validation and failure details',async t=>{
  const c=new Client('fixture')
  t.mock.method(globalThis,'fetch',async(url:string,opts:RequestInit)=>{
    assert(url.endsWith('/operations/o/cancel'))
    assert.equal(new Headers(opts.headers).get('Idempotency-Key'),'retry')
    return Response.json({resource:'b',id:'o',status:'succeeded'})
  })
  assert.equal((await c.cancel('o','retry')).resource,'b')
  await assert.rejects(c.events('o',-1).next(),/cursor/)
  await assert.rejects(c.wait({resource:'b',id:'o',status:'failed',error:'LEASE_EXPIRED'}),/LEASE_EXPIRED/)
})

test('automatic replay after lost acknowledgement uses original request',async t=>{
  const sent:string[]=[]
  t.mock.method(globalThis,'fetch',async(url:string,opts:RequestInit)=>{
    assert.equal(opts.method,'POST')
    const h=new Headers(opts.headers)
    assert.equal(h.get('If-Match'),'"9"')
    assert.equal(h.get('Idempotency-Key'),'one-operation')
    sent.push(JSON.stringify([url,opts.body]))
    if(sent.length===1)throw new TypeError('connection lost')
    return Response.json({resource:'b',id:'op',status:'succeeded'})
  })
  const c=new Client('fixture')
  const submit=()=>c.start('b',['pwd'],3,'one-operation',9)
  assert.equal((await submit()).id,'op')
  assert.equal(sent.length,2)
  assert.equal(sent[0],sent[1])
})

test('no extra attempt after retry delay would cross deadline',async t=>{
  let now=0, calls=0
  t.mock.method(performance,'now',()=>now)
  t.mock.method(globalThis,'fetch',async()=>{
    calls++
    now=29500
    return Response.json({}, {status:503,headers:{'Retry-After':'1'}})
  })
  await assert.rejects(new Client('fixture').system(),/Request deadline/)
  assert.equal(calls,1)
})
