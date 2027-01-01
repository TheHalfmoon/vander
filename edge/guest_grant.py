"""Synthetic one-use proof in a dedicated, never-snapshotted KVM guest."""
from contextlib import closing
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import time

from lab import smoke
from runtime.guest import PORT, line
from supply.dev_modules import module_files
from supply.provenance import verify_assets, verify_initrd
from .policy import Edge, Workload, digest


def _deliver(peer, edge, w, owner, token):
    with edge.lock:
        try:
            item = edge.tokens.get(digest(token))
            if (not item or item[:3] != (w,owner,"preview")
                    or not 0 <= edge.clock()-item[3] < 30*10**9
                    or not edge._valid(w,owner,"preview")):
                raise PermissionError()
            with peer.connect("guest.sock") as channel:
                deadline = time.monotonic()+1
                channel.settimeout(1)
                channel.sendall(f"CONNECT {PORT}\n".encode())
                ok = line(channel,deadline)
                if not re.fullmatch(rb"OK [1-9][0-9]{0,9}",ok) or int(ok[3:]) >= 2**32:
                    raise ConnectionError()
                # Spend before dispatch. Never leave a reusable credential in RAM.
                if not edge._consume(w,owner,"preview",token):
                    raise PermissionError()
                with edge.db:
                    edge._audit(w,"guest-dispatch",True)
                channel.sendall(b"PING "+token.encode()+b"\n")
                if not hmac.compare_digest(line(channel,deadline),b"PONG "+token.encode()):
                    raise ConnectionError()
                if not edge._valid(w,owner,"preview") or not 0 <= edge.clock()-item[3] < 30*10**9:
                    raise PermissionError()
                with edge.db:
                    edge._audit(w,"guest-proof",True)
        except PermissionError:
            with edge.db:
                edge._audit(w,"guest-denied",False)
            raise
        finally:
            edge.tokens.pop(digest(token),None)


def drill(assets):
    smoke.require(os.getuid()!=0,"ordinary Linux account required")
    smoke.bounded_unit()
    verify_assets(assets,require_modules=True)
    report = {}
    with smoke.delegated() as scope, tempfile.TemporaryDirectory(dir="/tmp") as folder:
        root = Path(folder)
        smoke.stage(assets/"firecracker",root/"firecracker",
                    smoke.LOCK["members"]["firecracker-v1.19.0-x86_64"],True)
        smoke.stage(assets/"vmlinux",root/"kernel",smoke.ELF_PIN)
        smoke.build(root/"initrd",modules=module_files(assets/"modules"))
        verify_initrd(root/"initrd",workload=False)
        owner = secrets.token_hex(32)
        w = Workload("local","fixture","preview",secrets.token_hex(16),1)
        offset = 0
        edge = Edge(root/"audit",lambda *_:False,
                    lambda target,p,a: target==w and p==owner and a=="preview",
                    lambda:time.monotonic_ns()+offset)
        canaries = []
        with closing(edge.db), smoke.instance(scope,root,"grant",secrets.token_hex(16),report) as guest:
            guest.boot(True)
            guest.wait()
            guest.ping()
            smoke.require(edge._admit(w,True,"development-only"),"enrollment failed")
            def issue():
                value = edge.issue(w,owner)
                smoke.require(value is not None,"issue failed")
                canaries.append(value.encode())
                return value
            def denied(value,actor):
                try:
                    _deliver(guest.peer,edge,w,actor,value)
                except PermissionError:
                    return
                raise RuntimeError("unexpected permission")
            try:
                denied(issue(),"other")
                stale = issue()
                offset += 30*10**9
                denied(stale,owner)
                value = issue()
                _deliver(guest.peer,edge,w,owner,value)
                denied(value,owner)
                revoked = issue()
                edge.revoke(w)
                denied(revoked,owner)
                smoke.require(not edge.tokens and edge.db.execute(
                    "SELECT count(*) FROM audit WHERE event='guest-dispatch'").fetchone()==(1,),
                    "grant count")
                smoke.require(edge.db.execute(
                    "SELECT count(*) FROM audit WHERE event='guest-denied' AND allowed=0").fetchone()==(4,),
                    "denial count")
            except Exception:
                # Exit normally through the fixture to suppress guest error-tail printing.
                report["failed"] = True
            finally:
                edge.shutdown()
        smoke.require(report["reaped"] and not smoke.clean(scope)["pids_current"],"guest survived")
        smoke.require(not any((root/name).exists() for name in ("state","memory")),"unexpected save")
        for path in root.iterdir():
            if path.is_file():
                data = path.read_bytes()
                smoke.require(all(c not in data for c in canaries),"canary retained")
        smoke.require(all(c not in json.dumps(report).encode() for c in canaries),"receipt retained grant")
        smoke.require("failed" not in report,"guest proof failed")
    return dict(reaped=True,deliveries=1,denials=4,production=False)


if __name__ == "__main__":
    print(json.dumps(drill(Path(os.environ["VANDER_CELL_ASSETS"]))))
