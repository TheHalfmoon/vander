import assert from 'node:assert/strict'
import {Client,HTTPError} from './vander.ts'

const owner=new Client(process.env.VANDER_OWNER!,process.env.VANDER_URL)
const key=await owner.issue('demo','demo-task',crypto.randomUUID())
const client=new Client(key.token,process.env.VANDER_URL)
const opts={task:'demo-task',budget_u:50000,ttl_s:600,template:'python-v1'}
let last=''
try{
  await client.sandbox(opts,crypto.randomUUID(),async box=>{
    last=box
    assert.equal((await client.system()).task,opts.task)
    await client.write(box,'hello.py',"print('ok')")
    assert.equal(await client.read(box,'hello.py'),"print('ok')")
    assert.deepEqual((await client.tree(box)).files,[{path:'hello.py',bytes:11}])
    assert.deepEqual((await client.samples(box)).items,[])
    const operation=await client.start(box,['python','hello.py'])
    let output='',exit=null
    for await(const frame of client.events(operation.id)){
      if(frame.channel==='stdout')output+=frame.data
      if(frame.channel==='exit')exit=frame.exit_code
    }
    assert.equal(output.trim(),'ok')
    assert.equal(exit,0)
    await assert.rejects(client.cancel(operation.id),e=>e instanceof HTTPError && e.detail.code==='ALREADY_COMPLETE')
    for await(const frame of client.events(operation.id,1))assert.equal(frame.channel,'exit')
    await client.pause(box)
    assert.equal((await client.inspect(box)).state,'PAUSED')
    await client.resume(box)
    assert.equal((await client.inspect(box)).state,'READY')
  })
  const usage=await client.usage(last)
  assert(usage.final && !usage.held_u)
  const receipt=await client.receipt(opts.task)
  assert.equal(receipt.attempts.filter((a:{sandbox:string})=>a.sandbox===last).length,1)
}finally{await owner.revoke(key.id)}
await assert.rejects(client.inspect(last),e=>e instanceof HTTPError && [401,403].includes(e.status))
console.log('TypeScript lab E2E passed')
