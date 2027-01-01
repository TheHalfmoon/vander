/** Dependency-free Node 24 SDK for the loopback v1 service. */
export interface Operation {
  id: string
  resource: string
  status: 'pending'|'succeeded'|'failed'
  error: string|null
}
export interface SystemInfo {
  mode:'simulation'|'linux-fixture'|'linux-dev'|'firecracker-dev'
  task:string
  project:string
  agent:string
  org:string
  scopes:string[]
  workers:number
  slots:number
  seconds:number
  retention:number
  template?:string
  minimum_u?:number
  max_lifetime_s?:number
}
export interface Sample {
  phase?:string
  pids?:number
  id:string
  cpu_us:number
  wall_us:number
  peak_kib:number
  stored_bytes:number
  exit_code?:number
}
export interface Create {task:string; budget_u:number; template:string; ttl_s:number}
export type TerminalControl = {input:'sum'|'count'|'quit'; rows?:never; cols?:never}
  | {rows:number; cols:number; input?:never}
export interface TerminalAck {id:string; seq:number}
export interface Frame {seq:number; channel:'stdout'|'stderr'|'exit'|'timeout'|'cancelled'; data:string; exit_code:number|null}
export interface Usage {measured_u?:number; cpu_us:number; ram_mib_us:number; stored_mib_us:number; held_u:number; spent_u:number; final:boolean}
export class HTTPError extends Error {
  status: number
  detail: Record<string,unknown>
  key?: string
  constructor(status:number,detail:Record<string,unknown>,key?:string){
    super('Vander HTTP '+status+' '+(detail.code??'HTTP_ERROR')+' request='+(detail.request_id??'unknown'))
    this.status=status
    this.detail=detail
    this.key=key
  }
}
function id(s:string){
  if(typeof s!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(s))throw new Error('Invalid ID')
  return s
}
export class Client {
  #key:string
  #base:string
  #deadlineMs:number
  constructor(key:string, base='http://127.0.0.1:8787', deadlineMs=30000){
    if(!Number.isSafeInteger(deadlineMs)||deadlineMs<1||deadlineMs>2147483647)throw new Error('Invalid transport deadline')
    this.#deadlineMs=deadlineMs
    if(!key || !/^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(base)) throw new Error('Key and loopback origin required')
    this.#key=key
    this.#base=base+'/v1'
  }
  async #open(method:string,path:string,body?:unknown,key?:string,revision?:number,deadline=performance.now()+this.#deadlineMs){
    const headers:Record<string,string>={Authorization:'Bearer '+this.#key}
    if(method!=='GET')headers['Idempotency-Key']=key??crypto.randomUUID()
    if(revision!==undefined)headers['If-Match']='"'+revision+'"'
    if(body!==undefined)headers['Content-Type']='application/json'
    const data=JSON.stringify(body)
    const signal=AbortSignal.timeout(Math.max(0,Math.ceil(deadline-performance.now())))
    const expired=()=>new Error('Request deadline, replay key='+headers['Idempotency-Key'])
    for(let n=0;n<3;n++){
      if(signal.aborted||performance.now()>=deadline)throw expired()
      let res:Response
      try{
        res=await fetch(this.#base+path,{method,headers,body:data,redirect:'error',signal})
        if(signal.aborted||performance.now()>=deadline)throw expired()
        if(res.ok){
          if(res.status===204||path.split('?')[0].endsWith('/events'))return res
          const bytes=await res.arrayBuffer()
          if(signal.aborted||performance.now()>=deadline)throw expired()
          return new Response(bytes,{headers:res.headers,status:res.status})
        }
      }catch(err){
        if(signal.aborted||performance.now()>=deadline)throw expired()
        if(!(err instanceof TypeError))throw err
        if(n===2)throw new Error('Ambiguous response, replay key='+headers['Idempotency-Key'],{cause:err})
        const delay=100*(n+1)
        if(performance.now()+delay>=deadline)throw expired()
        await new Promise(done=>setTimeout(done,delay))
        continue
      }
      const detail=await res.json().catch(()=>({}))
      if(signal.aborted||performance.now()>=deadline)throw expired()
      const hint=res.headers.get('Retry-After')
      const retry=hint===null ? 0.2 : Number(hint)
      if(![429,503].includes(res.status)||(hint!==null&&!/^[0-9]{1,2}$/.test(hint))||retry>5||n===2)
        throw new HTTPError(res.status,detail,headers['Idempotency-Key'])
      if(signal.aborted||performance.now()+retry*1000>=deadline)throw expired()
      await new Promise(done=>setTimeout(done,retry*1000))
    }
    throw new Error('Unreachable')
  }
  async #json(method:string,path:string,body?:unknown,key?:string,revision?:number){
    const r=await this.#open(method,path,body,key,revision)
    return r.status===204?undefined:r.json()
  }
  issue(project:string,task:string,key:string,scopes=['read','files','run','stop']){
    return this.#json('POST','/keys',{project,task,scopes,ttl_s:900},key)
  }
  revoke(k:string){return this.#json('DELETE','/keys/'+id(k))}
  create(opts:Create,key:string):Promise<Operation>{return this.#json('POST','/sandboxes',opts,key)}
  system():Promise<SystemInfo>{return this.#json('GET','/system')}
  tree(box:string):Promise<{files:{path:string;bytes:number}[]}>{
    return this.#json('GET','/sandboxes/'+id(box)+'/tree')
  }
  samples(box:string):Promise<{items:Sample[]}>{
    return this.#json('GET','/sandboxes/'+id(box)+'/samples')
  }
  poll(op:string):Promise<Operation>{return this.#json('GET','/operations/'+id(op))}
  cancel(op:string,key?:string):Promise<Operation>{return this.#json('POST','/operations/'+id(op)+'/cancel',undefined,key)}
  async terminal(op:string,control:TerminalControl,key?:string):Promise<TerminalAck>{
    const fields=Object.keys(control).sort().join(',')
    const {input,rows,cols}=control
    const dimension=(n:unknown):n is number=>typeof n==='number'&&Number.isInteger(n)&&n>=1&&n<=500
    let body:TerminalControl
    if(fields==='input'&&(input==='sum'||input==='count'||input==='quit'))body={input}
    else if(fields==='cols,rows'&&dimension(rows)&&dimension(cols))body={rows,cols}
    else throw new Error('Invalid terminal control')
    if(key!==undefined&&(typeof key!=='string'||!/^[!-~]{1,128}$/.test(key)))throw new Error('Invalid idempotency key')
    const ack=await this.#json('POST','/operations/'+id(op)+'/terminal',body,key)
    if(ack?.id!==op||!Number.isSafeInteger(ack.seq)||ack.seq<1)throw new Error('Invalid terminal acknowledgement')
    return ack
  }
  async wait(op:Operation){
    const deadline=performance.now()+this.#deadlineMs
    const {resource,id:expected}=op
    while(op.status==='pending'){
      const remaining=deadline-performance.now()
      if(remaining<=0)throw new Error('Poll deadline '+expected)
      await new Promise(done=>setTimeout(done,Math.min(remaining,100)))
      const response=await this.#open('GET','/operations/'+id(expected),undefined,undefined,undefined,deadline)
      op=await response.json()
      if(op.id!==expected||op.resource!==resource)throw new Error('Operation mismatch')
    }
    if(op.status!=='succeeded')throw new Error('Operation failed '+expected+' '+(op.error??op.status))
    return op
  }
  async inspect(box:string){
    const state=await this.#json('GET','/sandboxes/'+id(box))
    if(state.id!==box)throw new Error('Resource mismatch')
    return state
  }
  async mutate(box:string,action:'files'|'commands'|'pause'|'resume'|'fork'|'preview',body?:unknown,key?:string,originalRevision?:number){
    if(!['files','commands','pause','resume','fork','preview'].includes(action))throw new Error('Unsupported action')
    const revision=originalRevision??(await this.inspect(box)).revision
    if(!Number.isSafeInteger(revision)||revision<1)throw new Error('Invalid sandbox revision')
    const op=await this.#json(action==='files'?'PUT':'POST','/sandboxes/'+id(box)+'/'+action,body,key,revision)
    if(!['preview','fork'].includes(action)&&op.resource!==box)throw new Error('Resource mismatch')
    return op
  }
  async write(box:string,path:string,text:string,key?:string,originalRevision?:number){
    return this.wait(await this.mutate(box,'files',{path,text},key,originalRevision))
  }
  async read(box:string,path:string){
    return (await this.#json('GET','/sandboxes/'+id(box)+'/files?path='+encodeURIComponent(path))).text
  }
  async *events(op:string,after=0):AsyncGenerator<Frame>{
    if(!Number.isSafeInteger(after)||after<0)throw new Error('Invalid stream cursor')
    const deadline=performance.now()+this.#deadlineMs
    id(op)
    let reader:ReadableStreamDefaultReader<string>|undefined
    try{
      const r=await this.#open('GET','/operations/'+op+'/events?after='+after,undefined,undefined,undefined,deadline)
      if(!r.body||r.headers.get('content-type')?.split(';')[0]!=='text/event-stream'){
        await r.body?.cancel()
        throw new Error('Missing stream')
      }
      reader=r.body.pipeThrough(new TextDecoderStream('utf-8',{fatal:true})).getReader()
      let buffer='', pending:string|undefined
      while(true){
        const chunk=await reader.read()
        if(chunk.done)throw new Error('Missing terminal event')
        buffer+=chunk.value
        while(buffer.includes('\n')){
          const index=buffer.indexOf('\n')
          const line=buffer.slice(0,index).replace(/\r$/,'')
          buffer=buffer.slice(index+1)
          if(line.length>1048576)throw new Error('Oversized stream frame')
          if(line.startsWith('data:')){
            if(pending!==undefined)throw new Error('Invalid stream envelope')
            pending=line.slice(5)
            continue
          }
          if(line!==''||pending===undefined)continue
          const frame:Frame=JSON.parse(pending)
          pending=undefined
          if(!frame||Object.keys(frame).length!==4||!Number.isSafeInteger(frame.seq)||frame.seq<1||
              !['exit','timeout','cancelled','stdout','stderr'].includes(frame.channel)||
              typeof frame.data!=='string'||(frame.exit_code===null ? frame.channel==='exit' : !Number.isSafeInteger(frame.exit_code)))
            throw new Error('Invalid stream frame')
          if(frame.seq<=after)continue
          if(frame.seq!==after+1)throw new Error('Stream gap')
          if(performance.now()>=deadline)throw new Error('Stream deadline')
          after=frame.seq
          yield frame
          if(['exit','timeout','cancelled'].includes(frame.channel))return
        }
        if(buffer.length>1048576)throw new Error('Oversized stream frame')
      }
    }catch(err){
      if(err instanceof HTTPError)throw err
      const expired=performance.now()>=deadline||(err instanceof Error&&
        (err.name==='TimeoutError'||err.message.startsWith('Request deadline')))
      throw new Error((expired?'Stream deadline':'Stream interrupted')+', operation='+op+' after='+after,{cause:err})
    }finally{await reader?.cancel().catch(()=>{})}
  }
  start(box:string,argv:string[],timeout_s=30,key?:string,originalRevision?:number):Promise<Operation>{
    return this.mutate(box,'commands',{argv,timeout_s},key,originalRevision)
  }
  async *run(box:string,argv:string[],timeout_s=30){
    const op=await this.start(box,argv,timeout_s)
    yield* this.events(op.id)
  }
  usage(box:string):Promise<Usage>{return this.#json('GET','/sandboxes/'+id(box)+'/usage')}
  receipt(task:string){return this.#json('GET','/tasks/'+id(task)+'/receipt')}
  async fork(box:string,task:string,budget_u:number,ttl_s=45,template='python-v1',key?:string,revision?:number){
    const op=await this.mutate(box,'fork',{task,budget_u,ttl_s,template},key,revision)
    if(op.resource===box)throw new Error('Fork returned parent')
    return this.wait(op)
  }
  async pause(box:string){return this.wait(await this.mutate(box,'pause'))}
  async resume(box:string){return this.wait(await this.mutate(box,'resume'))}
  async stop(box:string,key?:string){
    const op=await this.#json('DELETE','/sandboxes/'+id(box),undefined,key)
    if(op.resource!==box)throw new Error('Resource mismatch')
    return this.wait(op)
  }
  async sandbox<T>(opts:Create,key:string,worker:(box:string)=>Promise<T>){
    const op=await this.create(opts,key)
    try{await this.wait(op);return await worker(op.resource)}
    finally{await this.stop(op.resource)}
  }
}
