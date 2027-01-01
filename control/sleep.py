"""Opt-in local persistent sleep. One private vault per locked development cell."""
import hmac
import math
import json
import os
import sqlite3
import threading
import time
from pathlib import Path

from lab import portable
from . import jobs, incidents
from .microvm import BOOT, MicroVM, latest, record
from .store import Problem, need, uid
from .vault import Vault


def metadata(db, b, revision):
    seq = db.execute("SELECT sequence FROM vm_sessions WHERE box=?", (b["id"],)).fetchone()["sequence"]
    return json.dumps([b["task"], b["id"], revision, seq, b["expires"]], separators=(",", ":"))


class Continued:
    """Convert a replacement scope's cumulative counters to session totals."""
    def __init__(self, channel, prior):
        self.channel = channel
        self.prior = prior

    def call(self, *args):
        return self.adjust(self.channel.call(*args))

    def adjust(self, reply):
        reply["cpu_us"] += self.prior["cpu"]
        reply["elapsed_us"] += self.prior["elapsed"]
        return reply


class DurableVM(MicroVM):
    profile_prefix = "sleep-v1/"

    def __init__(self, path, *args, custody=None, **kwargs):
        self.custody = custody
        if custody is not None:
            from .custody import Custodian
            keys,witness,identity,head = custody
            directory = Path(str(Path(path).resolve()) + ".sleep")
            directory.mkdir(mode=0o700, exist_ok=True)
            self.custodian = Custodian(directory,keys,witness,identity,head)
            self.profile_prefix = "custody-v1/" + identity + "/"
        super().__init__(path,*args,**kwargs)

    def initialize_profile(self, db):
        self.directory = Path(str(Path(self.path).resolve()) + ".sleep")
        self.directory.mkdir(mode=0o700, exist_ok=True)
        if self.custody is None:
            self.vault = Vault(self.directory)
        else:
            self.vault = self.custodian
            self.vault.bind_cell()
        db.execute("""CREATE TABLE IF NOT EXISTS frozen(
            box text PRIMARY KEY REFERENCES boxes, sid text UNIQUE, binding text,
            saved_us integer, size integer, consuming integer DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS activity(
            box text PRIMARY KEY REFERENCES boxes, until_s integer NOT NULL)""")

        db.execute("""CREATE TABLE IF NOT EXISTS pending_sleep(
            box TEXT PRIMARY KEY REFERENCES boxes, sid TEXT UNIQUE NOT NULL, binding TEXT NOT NULL)""")
        self.vault.reconcile({row["sid"] for row in db.execute("SELECT sid FROM frozen")})

    def protect(self, owner, task, bid, seconds):
        """Trusted scheduler only. Never extend the box or credential lifetime."""
        need(hmac.compare_digest(self.owner, owner), 403, "OWNER")
        need(type(seconds) is int and 0 <= seconds <= 30)
        with self.tx() as db:
            b = self.getbox(db, bid, task)
            need(b["state"] == "READY" and not jobs.active(db, bid), 409, "BUSY")
            now = self.clock()
            until = min(b["expires"], math.ceil(now + seconds) if seconds else int(now))
            db.execute("INSERT OR REPLACE INTO activity VALUES(?,?)", (bid, until))
            self.audit(db, "scheduler", "activity/"+str(until), bid)
            return until

    def idle_due(self, db, b, now):
        return super().idle_due(db, b, now) and not db.execute(
            "SELECT 1 FROM activity WHERE box=? AND until_s>?", (b["id"], now)).fetchone()

    def suspend(self, channel, bid, payload, timeout):
        if not portable.fits(self.directory):
            return dict(channel.call("sample", None, timeout), refusal="SNAPSHOT_SPACE")
        reply = super().suspend(channel, bid, payload, timeout)
        if reply.get("refusal"):
            return reply
        with self.tx() as db:
            b = db.execute("SELECT * FROM boxes WHERE id=?", (bid,)).fetchone()
            binding = metadata(db, b, b["revision"]+1)
        sid, key = uid(), os.urandom(32)
        saved = time.time_ns()//1000
        try:
            size = portable.save(self.directory, sid, key, reply["checkpoint"],
                                 self.template.initrd_sha256, binding=binding)
            with self.tx() as db:
                db.execute("INSERT INTO pending_sleep VALUES(?,?,?)",(bid,sid,binding))
            self.vault.register(sid, key, binding, b["expires"], size)
        except FileExistsError:
            raise
        except (OSError, sqlite3.OperationalError):
            with self.tx() as db:
                self._discard_pending(db,bid)
            portable.remove(self.directory, sid)
            return dict(channel.call("resume", None, timeout), refusal="SNAPSHOT_SPACE")
        return dict(reply, detach=True, snapshot_bytes=size, frozen=(bid,sid,binding,saved,size))

    def _discard_pending(self, db, bid):
        row = db.execute("SELECT * FROM pending_sleep WHERE box=?", (bid,)).fetchone()
        if row:
            self.vault.discard_pending(row["sid"],row["binding"])
            db.execute("DELETE FROM pending_sleep WHERE box=?", (bid,))
            self.audit(db,"vault","discarded/"+row["sid"],bid)

    def paused(self, db, b, reply):
        need(db.execute("DELETE FROM pending_sleep WHERE box=? AND sid=? AND binding=?",
                        reply["frozen"][:3]).rowcount==1,503,"PENDING_SLEEP")
        db.execute("INSERT INTO frozen(box,sid,binding,saved_us,size) VALUES(?,?,?,?,?)", reply["frozen"])
        db.execute("DELETE FROM activity WHERE box=?", (b["id"],))

    def _forget(self, db, row, reason):
        receipt = self.vault.destroy(row["sid"], row["binding"], reason)
        need(self.vault.verify(receipt), 503, "DELETION_RECEIPT")
        db.execute("DELETE FROM frozen WHERE box=?", (row["box"],))
        self.audit(db, "vault", "removed/"+row["sid"], row["box"])

    def seal(self, db, bid):
        self._discard_pending(db,bid)
        row = db.execute("SELECT * FROM frozen WHERE box=?", (bid,)).fetchone()
        if row:
            reason = "expired" if int(self.clock()) >= json.loads(row["binding"])[-1] else "stopped"
            self._forget(db, row, reason)
        db.execute("DELETE FROM activity WHERE box=?", (bid,))
        super().seal(db, bid)

    def _advance(self, db, b, row, stop, boot_us=0):
        # Bill logical encrypted bytes until wake or TTL. Never infer CPU during sleep.
        prev = latest(db, b["id"])
        need(prev["pids"] == 0 and prev["size"] == row["size"], 503, "SLEEP_METER")
        end = min(time.time_ns()//1000, b["expires"]*1000000)
        delta = end-row["saved_us"]-boot_us
        need(0 <= delta <= 60_000_000, 503, "SLEEP_CLOCK")
        delta = max(1, delta)
        while delta > 0:
            step = min(10_000_000, delta)
            delta -= step
            final = stop and not delta
            prev = record(self,db,b["id"],"stop" if final else "sample",dict(
                cpu_us=prev["cpu"], elapsed_us=prev["elapsed"]+step,
                snapshot_bytes=0 if final else row["size"], peak_bytes=0, pids=0))
        return prev

    def recover(self, db, b, *, wake_error="WAKE_INTERRUPTED"):
        bid = b["id"]
        row = db.execute("SELECT * FROM frozen WHERE box=?", (bid,)).fetchone()
        if not row or b["state"] != "PAUSED":
            return super().recover(db, b)
        v = db.execute("SELECT * FROM vm_sessions WHERE box=?", (bid,)).fetchone()
        if not self.fenced(db, v):
            return
        now = int(self.clock())
        j = jobs.active(db, bid)
        stop = j and db.execute("SELECT 1 FROM operations WHERE id=? AND action='terminate'",
                                (j["id"],)).fetchone()
        valid = db.execute("SELECT 1 FROM credentials WHERE id=? AND revoked=0 AND expires>?",
                           (v["owner"], now)).fetchone()
        if not stop and valid and not incidents.blocked(db,b["task"]) and b["expires"] > now:
            if row["consuming"]:
                # A guest was never authorized to execute a command until the
                # wake transaction committed. The replacement scope is fenced.
                if j:
                    jobs.fail(self,db,j,j["reason"] or wake_error)
                db.execute("UPDATE frozen SET consuming=0 WHERE box=?", (bid,))
                self.audit(db,"supervisor","wake-recovered",bid)
            return
        if j:
            if stop:
                jobs.append(db,j["id"],"exit","",0)
                db.execute("UPDATE jobs SET state='succeeded', payload=NULL WHERE id=?", (j["id"],))
            else:
                jobs.fail(self,db,j,j["reason"] or "EXPIRED")
        self.finish(db,b,self._advance(db,b,row,True))

    def sweep(self):
        super().sweep()
        with self.tx() as db:
            waiting = [r["box"] for r in db.execute("SELECT box FROM frozen WHERE consuming=0")]
        self.vault.sweep(int(self.clock()))
        for bid in waiting:
            self.dispatch(bid)

    def dispatch(self, bid):
        super().dispatch(bid)
        with self.guard:
            if self.shutdown.is_set() or bid in self.threads:
                return
            with self.tx() as db:
                b = db.execute("SELECT * FROM boxes WHERE id=? AND state='PAUSED'", (bid,)).fetchone()
                if not b or not jobs.active(db,bid):
                    return
                self.recover(db,b)
                v = db.execute("SELECT * FROM vm_sessions WHERE box=?", (bid,)).fetchone()
                if not jobs.active(db,bid) or not self.fenced(db,v):
                    return
            thread = threading.Thread(target=self._restore, args=(bid,))
            self.threads[bid] = thread
            thread.start()

    def _restore(self, bid):
        channel = None
        phase = "wake"
        try:
            channel = self.next_channel()
            group, epoch, key = channel.bind(), uid(), os.urandom(32)
            boot = BOOT.read_text().strip()
            channel.claim(self.receipts, key, epoch, boot, group)
            with self.tx() as db:
                b = db.execute("SELECT * FROM boxes WHERE id=?", (bid,)).fetchone()
                row = db.execute("SELECT * FROM frozen WHERE box=? AND consuming=0", (bid,)).fetchone()
                v = db.execute("SELECT * FROM vm_sessions WHERE box=?", (bid,)).fetchone()
                j = jobs.active(db,bid)
                now = int(self.clock())
                need(row and not incidents.blocked(db,b["task"]) and b["state"]=="PAUSED" and b["expires"]>now and self.fenced(db,v)
                     and j and j["state"]=="queued" and jobs.valid(db,j,now),409,"FENCED")
                need(row["binding"] == metadata(db,b,b["revision"]),409,"STALE")
                op = db.execute("SELECT action FROM operations WHERE id=?", (j["id"],)).fetchone()["action"]
                need(op in ("resume","commands"),409,"WAKE")
                db.execute("UPDATE frozen SET consuming=1 WHERE box=?", (bid,))
                db.execute("UPDATE vm_sessions SET scope=?,boot=?,epoch=? WHERE box=?", (group,boot,epoch,bid))
                db.execute("UPDATE vm_guardians SET secret=? WHERE box=?", (key,bid))
                self.audit(db,"supervisor","wake-claim",bid)
            secret = self.vault.authorize(row["sid"],row["binding"],int(self.clock()))
            with portable.restore(self.directory,row["sid"],secret,self.template.initrd_sha256,
                                  binding=row["binding"]) as ref:
                with self.tx() as db:
                    current = jobs.active(db,bid)
                    now = int(self.clock())
                    need(current and not incidents.blocked(db,b["task"]) and current["id"]==j["id"] and current["state"]=="queued"
                         and jobs.valid(db,current,now) and b["expires"]>now and db.execute(
                         "SELECT 1 FROM credentials WHERE id=? AND revoked=0 AND expires>?",
                         (v["owner"],now)).fetchone(),409,"FENCED")
                reply = channel.call("boot",ref,15)
            with self.tx() as db:
                current = jobs.active(db,bid)
                need(current and not incidents.blocked(db,b["task"]) and current["id"]==j["id"] and current["state"]=="queued"
                     and jobs.valid(db,current,int(self.clock())),409,"FENCED")
                # Retain ciphertext until boot acknowledgement. The final
                # interval includes both allocated RAM and snapshot storage.
                prior = self._advance(db,b,row,False,reply["elapsed_us"])
                continued = Continued(channel,prior)
                record(self,db,bid,"restart",continued.adjust(reply))
                db.execute("UPDATE boxes SET state='READY', revision=revision+1,touched=? WHERE id=?",
                           (int(self.clock()),bid))
                db.execute("DELETE FROM sleepers WHERE box=?", (bid,))
                if op=="resume":
                    jobs.append(db,j["id"],"exit","",0)
                    db.execute("UPDATE jobs SET state='succeeded',payload=NULL WHERE id=?", (j["id"],))
                self.audit(db,"supervisor","restored",bid)
            with self.tx() as db:
                self._forget(db,row,"consumed")
            phase = "resumed"
            self.drive(bid,continued)
        except Exception as error:
            with self.tx() as db:
                code = error.body["code"] if isinstance(error, Problem) else type(error).__name__
                self.audit(db,"supervisor",phase+"-failure/"+code,bid)
                current = jobs.active(db,bid)
                # Do not expose an idle job slot before the failed replacement
                # has drained. Otherwise recovery can fail a new retry instead.
                draining = db.execute("SELECT 1 FROM frozen WHERE box=? AND consuming=1", (bid,)).fetchone()
                if current and not draining:
                    failure = "WAKE_FAILED" if phase=="wake" else "RESUMED_"+code
                    jobs.fail(self,db,current,current["reason"] or failure)
        finally:
            try:
                if channel:
                    channel.close()
                with self.tx() as db:
                    b = db.execute("SELECT * FROM boxes WHERE id=?", (bid,)).fetchone()
                    if b["state"] != "TERMINATED":
                        self.recover(db,b,wake_error="WAKE_FAILED")
            finally:
                with self.guard:
                    self.threads.pop(bid,None)
