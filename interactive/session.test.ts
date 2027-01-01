import assert from 'node:assert/strict'
import {spawn, spawnSync} from 'node:child_process'
import {randomBytes} from 'node:crypto'
import {createInterface} from 'node:readline'
import {test} from 'node:test'
import {SessionClient} from './session.ts'

const python = process.platform === 'win32' ? 'python' : 'python3'
// Run the same HTTP handler and state machine as the Edge fixture with a deterministic page.
const fixture = String.raw`
from interactive.live import HTTPServer,Handler,Session
import os,sys
class Page:
    version="v1"
    def screenshot(self): return b"\x89PNG\r\n\x1a\n"+self.version.encode()
    def get_by_label(self,label): return self
    def fill(self,value): self.version=value
with HTTPServer(("127.0.0.1",0), Handler) as server:
    server.gate = Session("lab","owner")
    server.page = Page()
    server.owner = sys.stdin.readline().strip()
    server.address = "127.0.0.1:"+str(server.server_port)
    print("http://"+server.address,flush=True)
    server.serve_forever()
`
test('owner takeover, view, input, capture, playback, purge and denial', {timeout:15000}, async t => {
  const child = spawn(python,['-B','-c',fixture],{stdio:['pipe','pipe','inherit']})
  t.after(()=>child.kill())
  const owner=randomBytes(32).toString('hex')
  child.stdin.end(owner+'\n')
  const lines=createInterface({input:child.stdout})
  const client=new SessionClient((await lines[Symbol.asyncIterator]().next()).value)
  assert.throws(()=>new SessionClient('https://example.invalid'))
  const ticket=await client.invite(owner)
  const viewer=await client.join(ticket)
  assert.ok(await viewer.frame())
  await assert.rejects(client.join(ticket),/403/)
  await assert.rejects(viewer.update('v2'),/403/)
  await assert.rejects(viewer.capture(),/403/)
  const editor=await client.join(await client.invite(owner,'control'))
  await assert.rejects(viewer.frame(),/403/)
  await editor.update('v2')
  const reviewer=await client.join(await client.invite(owner,'review'))
  await assert.rejects(editor.update('v3'),/403/)
  assert.equal(await reviewer.playback(),null)
  await reviewer.recording(true)
  const screenshot=await reviewer.capture()
  assert.equal(Buffer.from(screenshot!).subarray(8).toString(),'v2')
  await reviewer.recording(false)
  assert.deepEqual(await reviewer.playback(),screenshot)
  await client.revoke(owner)
  await assert.rejects(reviewer.playback(),/403/)
  await assert.rejects(reviewer.frame(),/403/)
  const report=await client.audit(owner)
  assert.equal(report.retained,0)
  assert.equal(report.joined,false)
  assert.ok(report.revoke_ns >= 0)
  t.diagnostic(JSON.stringify({revoke_ns:report.revoke_ns,dropped:report.dropped}))
  const next=await client.join(await client.invite(owner))
  await assert.rejects(next.recording(true),/403/)
  await assert.rejects(next.frame(),/403/)
  assert.equal((await client.audit(owner)).recording_disabled,true)
  await assert.rejects(client.invite(owner,'review'),/403/)
})

test('real gate tests reject a missing post-capture consent check', () => {
  const source=String.raw`
from interactive import session
import inspect,unittest,sys
code = inspect.getsource(session)
if sys.argv[1] == 'mutate':
    target = 'try:\n                self._check(tenant, viewer, handle, scope)'
    assert code.count(target)==1
    exec(compile(code.replace(target,'try:\n                pass'),'<isolated mutation>','exec'),vars(session))
suite=unittest.defaultTestLoader.loadTestsFromName('interactive.test_session')
result=unittest.TextTestRunner().run(suite)
if result.errors: sys.exit(2)
if result.failures:
    assert [case._testMethodName for case,_ in result.failures]==['test_revoke_during_capture']
    sys.exit(3)
`
  for(const [mode,expected] of [['original',0],['mutate',3]] as const){
    const run=spawnSync(python,['-B','-c',source,mode],{encoding:'utf8',timeout:5000})
    assert.equal(run.status,expected,run.stderr)
  }
})
