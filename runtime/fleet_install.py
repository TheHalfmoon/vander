"""Two disposable, non-schedulable development installations on one Linux host."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import select
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from distribution import manage
from .deploy import Deployment, Operation, check

PREVIOUS = "11d8927b43a4bf0458418c4dd14a37fc7861cd1e8fefbdaeb44bdd0f626f90e1"
BOOT = Path("/proc/sys/kernel/random/boot_id")
CELLS = ("east","west")
CLI = [sys.executable,"-IB","cell.py"]


def _raw(value):
    return json.dumps(value,sort_keys=True,separators=(",",":")).encode()


def _cli(root,*args):
    return subprocess.check_output([*CLI,*args],cwd=root,timeout=40,text=True)


def _proof(op, evidence):
    return b"vander.boot.v1\n"+op.message()+_raw(evidence)


def _incarnation(name):
    return hashlib.sha256(_raw([BOOT.read_text().strip(),name])).hexdigest()


def _observe(home, release, public):
    """Separate trusted verifier. Never import code from the installed archive."""
    from clients.vander import Client
    from control.microvm import gone
    from lab import guardian
    from distribution.cell import verify
    cfg = json.loads((home/"cell.json").read_bytes())
    check(cfg["active"]==release and cfg["highest"]==release["sequence"]
          and cfg["key"]==public and cfg["mode"]=="firecracker-dev","wrong installation")
    verify(public,release,fresh=True)
    manage.members(home/(release["sha"]+".zip"),release["sha"])
    before = json.loads(_cli(home.parent,"diagnose",home))
    url = "http://127.0.0.1:"+str(cfg["port"])
    sample = [secrets.randbelow(1000000) for _ in range(8)]
    with subprocess.Popen([*CLI,"serve",home],cwd=home.parent,stdout=subprocess.PIPE,text=True) as server:
        try:
            check(select.select([server.stdout],[],[],25)[0] and
                  server.stdout.readline().strip()=="Vander firecracker-dev "+url,"runtime startup")
            report = json.loads(_cli(home.parent,"health",home))
            check(report["sequence"]==release["sequence"] and report["http"]=="ok"
                  and report["kvm_access"] and not report["production"],"health")
            admin = Client((home/"owner").read_text(),url)
            key = admin.issue("demo","demo-task",ttl_s=90)
            try:
                client = Client(key["token"],url)
                check(client.system()["mode"]=="firecracker-dev","backend changed")
                with client.sandbox(task="demo-task",budget_u=2000,ttl_s=45,template="summary-v1") as box:
                    client.write(box,"data.json",json.dumps(sample,separators=(",",":")))
                    events = list(client.run(box,["json-summary","data.json"],5))
                    check(events[-1]["channel"]=="exit" and events[-1]["exit_code"]==0,"boot challenge")
                    result = json.loads("".join(event["data"] for event in events[:-1]))
                    check(result==dict(sum=sum(sample),count=len(sample),min=min(sample),
                                       max=max(sample),sequence=1),"wrong answer")
                check(client.usage(box)["held_u"]==0,"hold remaining")
            finally:
                admin.revoke(key["id"])
        finally:
            if server.poll() is None:
                server.send_signal(signal.SIGINT)
            try:
                server.wait(timeout=20)
            except subprocess.TimeoutExpired:
                server.kill()
                raise
        check(server.returncode==0,"runtime did not drain")
    _cli(home.parent,"drain",home)
    dbfile = home/"data.db"
    with closing(sqlite3.connect(dbfile.as_uri()+"?mode=ro",uri=True)) as db:
        row = db.execute("""SELECT boot,scope,epoch,secret FROM vm_sessions JOIN vm_guardians USING(box)
                          WHERE box=?""",(box,)).fetchone()
        check(row and row[0]==BOOT.read_text().strip() and row[1] and gone(row[0],row[1])
              and guardian.verify(home/"data.db.fences",row[3],row[2],row[0],row[1]),"guardian mismatch")
        cpu,peak,pids = db.execute("""SELECT cpu,peak,pids FROM vm_samples WHERE box=?
            AND action='stop'""",(box,)).fetchone()
        check(cpu>0 and pids==0 and not db.execute("SELECT 1 FROM budgets WHERE held!=0").fetchone()
              and not db.execute("SELECT 1 FROM boxes WHERE state!='TERMINATED'").fetchone(),"not empty")
        count = db.execute("SELECT count(*) FROM boxes").fetchone()[0]
        check(count==before["sandboxes"].get("TERMINATED",0)+1,"lost history")
    return dict(package=release["sha"],sequence=release["sequence"],challenge=sample,result=result,
                sandbox=box,cpu_us=cpu,peak_bytes=peak,terminated=count,empty=True)


def _witness(root,name,public,owner):
    # The signing key never leaves this process. The cell server and installer receive no key.
    key = Ed25519PrivateKey.generate()
    owner = Ed25519PublicKey.from_public_bytes(bytes.fromhex(owner))
    boot = _incarnation(name)
    print(key.public_key().public_bytes_raw().hex(),flush=True)
    for raw in sys.stdin:
        job = json.loads(raw)
        op = Operation(**job["op"])
        owner.verify(bytes.fromhex(job["signature"]),op.message())
        check(boot==_incarnation(name) and op.digest==job["release"]["sha"] and
              (op.action=="bootstrap" or (op.action=="confirm" and op.host==name and op.boot==boot)),
              "wrong verifier request")
        check(time.time_ns()<op.until_ns,"expired request")
        evidence = _observe(root/name,job["release"],public)
        evidence.update(name=name,boot=boot,at_ns=time.time_ns())
        check(boot==_incarnation(name) and evidence["at_ns"]<op.until_ns,"stale observation")
        print(json.dumps(dict(evidence=evidence,signature=key.sign(_proof(op,evidence)).hex(),
                              receipt=key.sign(b"installed-and-empty\n"+op.message()).hex())),flush=True)


@contextmanager
def witnesses(root, public, owner):
    workers, keys = {}, {}
    try:
        for name in CELLS:
            proc = subprocess.Popen([sys.executable,"-B","-m","runtime.fleet_install",
                                    "--witness",root,name,public,owner],stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE,text=True)
            workers[name] = proc
            check(select.select([proc.stdout],[],[],6)[0],"witness timeout")
            keys[name,_incarnation(name)] = Ed25519PublicKey.from_public_bytes(
                bytes.fromhex(proc.stdout.readline().strip()))
        yield workers,keys
    finally:
        for proc in workers.values():
            proc.stdin.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stdout.close()


class DevelopmentFleet(Deployment):
    """Offline inventory of cell directories. No placement eligibility."""
    def __init__(self,path,owner,hosts):
        super().__init__(path,lambda *_: False,time.time_ns,"local",{"operator":owner},hosts)
        self.db.execute("""CREATE TABLE IF NOT EXISTS boot_log(
            revision INTEGER, name TEXT, evidence BLOB, signature BLOB, public BLOB,
            PRIMARY KEY(revision,name))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS installation_keys(
            name TEXT PRIMARY KEY, public BLOB)""")
        self.proofs = {}
        with self.db:
            for name, key in [("operator",owner), *((n, hosts[n,_incarnation(n)]) for n in CELLS)]:
                raw = key.public_bytes_raw()
                self.db.execute("INSERT OR IGNORE INTO installation_keys VALUES(?,?)",(name,raw))
                check(self.db.execute("SELECT public FROM installation_keys WHERE name=?",
                                      (name,)).fetchone()==(raw,),"unapproved key rotation")
            for name in CELLS:
                boot = _incarnation(name)
                row = self.db.execute("SELECT boot FROM workers WHERE name=?",(name,)).fetchone()
                if row is None:
                    self.db.execute("INSERT INTO workers VALUES(?,?,0,0,'development',0,0,?)",
                                    (name,boot,time.time_ns()))
                else:
                    check(row==(boot,),"boot changed")

    def _pool(self):
        raise PermissionError("installation rehearsal only")

    def refresh(self,root):
        with self.db:
            for name in CELLS:
                cfg = json.loads((root/name/"cell.json").read_bytes())
                check(cfg["mode"]=="firecracker-dev","lost host")
                state = self.db.execute("""SELECT digest,draining FROM versions JOIN workers ON
                     host=name WHERE host=?""",(name,)).fetchone()
                if state and not state[1]:
                    check(cfg["active"]["sha"]==state[0],"unexpected active digest")
                check(manage.checksum(root/name/(cfg["active"]["sha"]+".zip"))==cfg["active"]["sha"],
                      "installed archive changed")
                check(self.db.execute("UPDATE workers SET seen=? WHERE name=? AND boot=?",
                                      (time.time_ns(),name,_incarnation(name))).rowcount==1,"stale host")

    def publish(self,op,signature,proofs,package=None):
        self.proofs = proofs
        try:
            receipt = bytes.fromhex(proofs[op.host]["receipt"]) if op.action=="confirm" else None
            self.apply(op,signature,receipt=receipt,package=package)
        finally:
            self.proofs = {}

    def _record(self,op,name,now):
        check(name in self.proofs,"absent evidence")
        proof = self.proofs[name]
        data = proof["evidence"]
        boot = _incarnation(name)
        key = self.hosts[name,boot]
        signature = bytes.fromhex(proof["signature"])
        self._verify(key,signature,_proof(op,data))
        prior = self.db.execute("SELECT count(*) FROM boot_log WHERE name=?",(name,)).fetchone()[0]
        check(type(data.get("sequence")) is int and data["sequence"]==prior+1,"unexpected installed sequence")
        challenge = data["challenge"]
        check(type(challenge) is list and len(challenge)==8 and all(
            type(n) is int and 0<=n<1000000 for n in challenge),"bad challenge")
        expected = dict(sum=sum(challenge),min=min(challenge),max=max(challenge),sequence=1,count=8)
        check(_raw(data["result"])==_raw(expected) and type(data["cpu_us"]) is int
              and data["cpu_us"]>0 and type(data["at_ns"]) is int,"invalid runtime evidence")
        check(data["name"]==name and data["boot"]==boot and data["package"]==op.digest
              and data["empty"] is True and 0<=now-data["at_ns"]<30*10**9,"stale boot evidence")
        self.db.execute("INSERT INTO boot_log VALUES(?,?,?,?,?)",
                        (op.revision,name,_raw(data),signature,key.public_bytes_raw()))

    def _transition(self,op,state,now):
        if op.action=="bootstrap":
            for name in CELLS:
                self._record(op,name,now)
        super()._transition(op,state,now)

    def _step(self,op,state,now,receipt):
        if op.action=="confirm":
            self._record(op,op.host,now)
        super()._step(op,state,now,receipt)


    def journal(self):
        events = []
        versions = dict.fromkeys(CELLS,0)
        for revision,at,raw,signature,receipt in self.db.execute(
                "SELECT * FROM fleet_events ORDER BY revision"):
            op = Operation(**json.loads(raw.removeprefix(b"vander-fleet-v1\n")))
            check(raw==op.message() and revision==op.revision==len(events)+1
                  and 0<op.until_ns-at<=60*10**9,"broken history")
            self._verify(self.owners[op.owner],signature,raw)
            proofs = {}
            for name,data,sig,public in self.db.execute(
                    "SELECT name,evidence,signature,public FROM boot_log WHERE revision=?",(revision,)):
                evidence = json.loads(data)
                versions[name] += 1
                check(type(evidence.get("sequence")) is int and evidence["sequence"]==versions[name]
                      and evidence["package"]==op.digest,"invalid deployment sequence")
                key = self.hosts[name,evidence["boot"]]
                check(key.public_bytes_raw()==public and name==evidence["name"],"bad history key")
                self._verify(key,sig,_proof(op,evidence))
                proofs[name] = dict(evidence=evidence,signature=sig.hex())
            check(set(proofs)==(set(CELLS) if op.action=="bootstrap" else
                                {op.host} if op.action=="confirm" else set()),"incomplete history")
            if op.action=="confirm":
                self._verify(self.hosts[op.host,op.boot],receipt,b"installed-and-empty\n"+raw)
            events.append(dict(at_ns=at,operation=vars(op),signature=signature.hex(),proofs=proofs,
                               receipt=receipt.hex() if receipt else None))
        return dict(events=events,keys={name:key.hex() for name,key in self.db.execute(
            "SELECT name,public FROM installation_keys")})


def _observe_release(worker,op,sig,release):
    worker.stdin.write(json.dumps(dict(op=vars(op),signature=sig.hex(),release=release))+"\n")
    worker.stdin.flush()
    check(select.select([worker.stdout],[],[],55)[0],"observer deadline")
    return json.loads(worker.stdout.readline())


def exercise(root, assets, previous, *, observe=None):
    check(os.getuid()!=0 and root.resolve()==root and not any(root.iterdir())
          and root.stat().st_uid==os.getuid() and not root.stat().st_mode & 0o077,"fresh private stage")
    for source in ("cell.py","upgrade.py","manage.py"):
        shutil.copyfile(Path(manage.__file__).with_name(source),root/source)
    old,current = root/"previous.zip",root/"current.zip"
    shutil.copyfile(previous,old)
    manage.members(old,PREVIOUS)
    manage.bundle({p:(manage.ROOT/p).read_bytes() for p in manage.ALLOWED if (manage.ROOT/p).is_file()},current)
    check(manage.checksum(current)!=PREVIOUS,"identical builds")
    release_key,owner = Ed25519PrivateKey.generate(),Ed25519PrivateKey.generate()
    public = release_key.public_key().public_bytes_raw()
    (root/"public").write_bytes(public)
    releases = {}
    for seq,pkg in enumerate((old,current,old),1):
        sha = manage.checksum(pkg)
        now = int(time.time())
        sig = release_key.sign(f"vander-cell-v1\n{seq}\n{now}\n{sha}\n".encode())
        releases[seq] = dict(sequence=seq,issued=now,sha=sha,signature=sig.hex())
        (root/f"{seq}.json").write_bytes(_raw(releases[seq]))
    del release_key

    with witnesses(root,public.hex(),owner.public_key().public_bytes_raw().hex()) as (workers,keys):
        def connect():
            return DevelopmentFleet(root/"fleet.db",owner.public_key(),keys)

        fleet = connect()

        def request(action,seq,name=""):
            revision = fleet.db.execute("SELECT count(*)+1 FROM fleet_events").fetchone()[0]
            op = Operation("local",revision,"operator",action,releases[seq]["sha"],name,
                           _incarnation(name) if name else "",time.time_ns()+55*10**9)
            return op,owner.sign(op.message())

        try:
            op,sig = request("bootstrap",1)
            proofs = {}
            for name in CELLS:
                with socket.socket() as port:
                    port.bind(("127.0.0.1",0))
                    number = port.getsockname()[1]
                _cli(root,"setup",name,old,"1.json","public","--mode","firecracker-dev",
                     "--assets",assets,"--port",str(number),"--seconds","8")
                proofs[name] = _observe_release(workers[name],op,sig,releases[1])
            fleet.refresh(root)
            fleet.publish(op,sig,proofs,old.read_bytes())
            for sequence,action,pkg in ((2,"upgrade",current),(3,"rollback",old)):
                fleet.refresh(root)
                fleet.apply(*request(action,sequence),package=pkg.read_bytes() if sequence==2 else None)
                for name in CELLS:
                    fleet.refresh(root)
                    fleet.apply(*request("drain",sequence,name))
                    check(not fleet.db.execute("SELECT 1 FROM allocations WHERE worker=? AND retired=0",
                                              (name,)).fetchone(),"unfenced allocation")
                    _cli(root,"drain",name)
                    _cli(root,"upgrade",name,pkg,f"{sequence}.json")
                    if sequence==2 and name==CELLS[0]:
                        # Lose the installer acknowledgment. Resume from the durable drain.
                        fleet.db.close()
                        fleet = connect()
                    row = fleet.db.execute("SELECT target,draining FROM rollout").fetchone()
                    check(row==(releases[sequence]["sha"],name),"lost deployment intent")
                    op,sig = request("confirm",sequence,name)
                    proof = _observe_release(workers[name],op,sig,releases[sequence])
                    fleet.refresh(root)
                    fleet.publish(op,sig,{name:proof})
                fleet.refresh(root)
                fleet.apply(*request("finish",sequence))
            check(fleet.db.execute("SELECT stable,target,draining FROM rollout").fetchone()
                  ==(PREVIOUS,None,None),"unfinished rollback")
            if observe is not None:
                observe(fleet)
            return dict(current=manage.checksum(current),previous=PREVIOUS,production=False,
                        journal=fleet.journal(),
                        revisions=fleet.db.execute("SELECT count(*) FROM fleet_events").fetchone()[0],
                        boots=[json.loads(r[0]) for r in fleet.db.execute(
                            "SELECT evidence FROM boot_log ORDER BY revision,name")])
        finally:
            fleet.db.close()


if __name__=="__main__":
    if len(sys.argv)==6 and sys.argv[1]=="--witness":
        _witness(Path(sys.argv[2]),*sys.argv[3:])
    elif len(sys.argv)==3:
        with tempfile.TemporaryDirectory(dir="/tmp") as folder:
            print(json.dumps(exercise(Path(folder),Path(sys.argv[1]).resolve(),Path(sys.argv[2]))))
    else:
        raise SystemExit("usage: python3 -B -m runtime.fleet_install ASSETS PREVIOUS_ZIP")
