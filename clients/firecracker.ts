/** Run with Node 24 and a dedicated scoped key against the local developer VM. */
import assert from 'node:assert/strict'
import {Client} from './vander.ts'

const {VANDER_KEY, VANDER_URL}=process.env
assert(VANDER_KEY && VANDER_URL,'Set VANDER_KEY and VANDER_URL')
const client=new Client(VANDER_KEY,VANDER_URL)
const opts={task:'demo-task',template:'python-v1',ttl_s:45,budget_u:3000}
const info=await client.system()
assert.equal(info.mode,'firecracker-dev')
assert.equal(info.task,opts.task)

type Summary={sum:number,count:number,min:number,max:number,sequence:number}
async function summary(box:string, values?:number[]): Promise<Summary>{
  if(values){
    assert(values.length>=1 && values.length<=256 &&
      values.every(x=>Number.isInteger(x) && Math.abs(x)<=1000000))
    await client.write(box,'data.json',JSON.stringify(values))
  }
  const command=values?['json-summary','data.json']:['last-result']
  const op=await client.wait(await client.start(box,command,5))
  let output='', exited=false
  for await(const frame of client.events(op.id)){
    if(frame.channel==='stdout')output+=frame.data
    else {
      assert.equal(frame.channel,'exit')
      assert.equal(frame.exit_code,0)
      exited=true
    }
  }
  assert(exited)
  return JSON.parse(output)
}

const result=await client.sandbox(opts,crypto.randomUUID(),async box=>{
  const first=await summary(box,[-5,0,2,11])
  assert.deepEqual(first,{sum:8,count:4,min:-5,max:11,sequence:1})
  await client.pause(box)
  assert.equal((await client.inspect(box)).state,'PAUSED')
  await client.resume(box)
  assert.equal((await client.inspect(box)).state,'READY')
  const restored=await summary(box)
  assert.deepEqual(restored,first)
  const second=await summary(box,[1000000,-1000000,3])
  assert.deepEqual(second,{sum:3,count:3,min:-1000000,max:1000000,sequence:2})
  return {box,first,restored,second}
})
const {items:samples}=await client.samples(result.box)
assert.equal(samples[0].phase,'boot')
assert.equal(samples.at(-1)?.phase,'stop')
assert.equal(samples.at(-1)?.pids,0)
assert(samples.some(sample=>sample.stored_bytes>0))
const usage=await client.usage(result.box)
assert.equal(usage.final,true)
assert.equal(usage.held_u,0)
assert(usage.spent_u>=0 && usage.spent_u<=opts.budget_u)
const receipt=await client.receipt(opts.task)
const attempts=receipt.attempts.filter((a:{sandbox:string})=>a.sandbox===result.box)
assert.equal(attempts.length,1)
assert.equal(attempts[0].periods.reduce((sum:number,p:{gross_u:number})=>sum+p.gross_u,0),
             usage.spent_u)
console.log(JSON.stringify({...result,samples,usage,attempt:attempts[0],receipt_version:receipt.receipt_version}))
