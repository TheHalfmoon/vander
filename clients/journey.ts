import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {Client,HTTPError} from './vander.ts'

const steps=JSON.parse(readFileSync('docs/vander/journey.json','utf8'))
const config=JSON.parse(readFileSync('clients/testdata/journey.json','utf8'))
const opts=steps[1][1]
const file=steps[4][1]
const mode=process.argv[2]
class JourneyClient extends Client {
  override async stop(id:string,key:string=crypto.randomUUID()){
    const first=await super.stop(id,key)
    assert.deepEqual(first,{...steps[14][2],id:first.id,resource:id})
    const before=await this.receipt(opts.task)
    const replay=await super.stop(id,key)
    assert.deepEqual(replay,{...steps[15][2],id:first.id,resource:id})
    assert.deepEqual(await this.receipt(opts.task),before)
    return first
  }
}
const client=new JourneyClient(process.env.VANDER_KEY!,process.env.VANDER_URL)
let box='', outcome=''
const start=performance.now()
let elapsed=0
try {
  await client.sandbox(opts,crypto.randomUUID(),async id=>{
    box=id
    const state=await client.inspect(id)
    assert.deepEqual(state,{...steps[3][2],id})
    const revision=state.revision
    const key=crypto.randomUUID()
    const write=()=>client.write(id,file.path,file.text,key,revision)
    const original=await write()
    assert.equal(await client.read(id,file.path),file.text)
    const install=steps[5][1]
    const installed=await client.start(id,install.argv,install.timeout_s)
    await client.wait(installed)
    const cmd=steps[6][1]
    const op=await client.start(id,cmd.argv,cmd.timeout_s)
    const events=[]
    for await(const event of client.events(op.id)){
      if(!events.length && event.channel==='stdout')elapsed=performance.now()-start
      events.push(event)
    }
    if(mode==='timeout'){
      assert.equal(events.at(-1)?.channel,'timeout')
      throw new Error('injected timeout')
    }
    assert.deepEqual(events,steps.slice(7,9).map((x:unknown[])=>x[2]))
    const replay=[]
    for await(const e of client.events(op.id,1))replay.push(e)
    assert.deepEqual(replay,events.slice(1))
    assert.deepEqual(await client.usage(id),config.activeUsage)
    for(const index of [10,12]){
      const change=index===10?await client.pause(id):await client.resume(id)
      assert.deepEqual(change,{...steps[index][2],id:change.id,resource:id})
      assert.deepEqual(await client.inspect(id),{...steps[index+1][2],id})
    }
    assert.equal((await write()).id,original.id)
    outcome='exit'
  })
} catch(err){
  if(mode==='expired' && err instanceof HTTPError && err.status===410 && err.detail.code==='GONE')outcome=mode
  else if(mode==='timeout' && err instanceof Error && err.message==='injected timeout')outcome=mode
  else throw err
}
assert.equal(outcome,mode)
const usage=await client.usage(box)
assert.deepEqual(usage,config.finalUsage)
assert.deepEqual(await client.inspect(box),{id:box,state:'TERMINATED',revision:config.terminalRevision[mode]})
const receipt=await client.receipt(opts.task)
assert.equal(receipt.attempts.filter((a:{sandbox:string})=>a.sandbox===box).length,1)
console.log(JSON.stringify({box,outcome,elapsed}))
