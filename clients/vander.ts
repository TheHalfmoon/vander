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
}
export interface Sample {
  phase?:string
  pids?:number
  id:string
  cpu_us:number
  wall_us:number
  peak_kib:number
  stored_bytes:number
  exit_code:number
}
export interface Create {task:string; budget_u:number; template:string; ttl_s:number}
export interface Frame {seq:number; channel:'stdout'|'stderr'|'exit'|'timeout'|'cancelled'; data:string; exit_code:number|null}
export interface Usage {cpu_us:number; ram_mib_us:number; stored_mib_us:number; held_u:number; spent_u:number; final:boolean}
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
  constructor(key:string, base='http://127.0.0.1:8787'){
    if(!key || !/^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(base)) throw new Error('Key and loopback origin required')
    this.#key=key
    this.#base=base+'/v1'
  }
  async #open(method:string,path:string,body?:unknown,key?:string,revision?:number){
    const headers:Record<string,string>={Authorization:'Bearer '+this.#key}
    if(method!=='GET')headers['Idempotency-Key']=key??crypto.randomUUID()
    if(revision!==undefined)headers['If-Match']='"'+revision+'"'
    if(body!==undefined)headers['Content-Type']='application/json'
    const data=JSON.stringify(body)
    const signal=AbortSignal.timeout(30000)
    const deadline=performance.now()+30000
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
        if(!(err instanceof TypeError)||n===2)throw err
        const delay=100*(n+1)
        if(performance.now()+delay>=deadline)throw expired()
        await new Promise(done=>setTimeout(done,delay))
        continue
      }
      const detail=await res.json().catch(()=>({}))
      const retry=Number(res.headers.get('Retry-After')??'0.2')
      if(![429,503].includes(res.status)||!Number.isFinite(retry)||retry>5||retry<0||n===2)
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
  async wait(op:Operation){
    const deadline=Date.now()+30000
    const {resource,id:expected}=op
    while(op.status==='pending'){
      if(Date.now()>deadline)throw new Error('Poll '+expected)
      await new Promise(done=>setTimeout(done,100))
      op=await this.poll(expected)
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
    const r=await this.#open('GET','/operations/'+id(op)+'/events?after='+after)
    if(!r.body)throw new Error('Missing stream')
    const reader=r.body.pipeThrough(new TextDecoderStream()).getReader()
    let buffer=''
    try{
      while(true){
        const chunk=await reader.read()
        if(chunk.done)throw new Error('Missing terminal event')
        buffer+=chunk.value
        while(buffer.includes('\n')){
          const line=buffer.slice(0,buffer.indexOf('\n'))
          buffer=buffer.slice(line.length+1)
          if(!line.startsWith('data:'))continue
          const frame:Frame=JSON.parse(line.slice(5))
          if(frame.seq<=after)continue
          if(frame.seq!==++after)throw new Error('Stream gap')
          yield frame
          if(['exit','timeout','cancelled'].includes(frame.channel))return
        }
      }
    }finally{await reader.cancel()}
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
