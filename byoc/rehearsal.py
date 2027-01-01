"""Linux-only offline host rehearsal. Transport is restricted to loopback fixtures."""
from contextlib import closing, contextmanager
import http.client
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from distribution import manage
from enterprise.provider import SignedInventory
from .operator import digest, plan, require
from .provider import EC2, OfflineOperator, OpenStack, current


def _unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate field")
    return obj


def fetch(port, provider, policy):
    """Fixture collector protocol. Authentication is by signed inventory at admission."""
    policy.validate()
    adapters = {"ec2": EC2, "nova": OpenStack}
    require(provider in adapters and type(port) is int and 1024 <= port <= 65535,
            "local collector required")
    with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=3)) as conn:
        conn.request("GET", f"/v1/{provider}/{policy.account}/{policy.cell}",
                     headers={"Accept": "application/json"})
        response = conn.getresponse()
        lengths = response.headers.get_all("Content-Length", [])
        require(response.status == 200 and response.headers.get_all("Content-Type") == ["application/json"]
                and "Transfer-Encoding" not in response.headers and "Content-Encoding" not in response.headers
                and len(lengths) == 1 and 0 < int(lengths[0]) <= 65536, "invalid collector response")
        data = json.loads(response.read().decode("utf-8"), object_pairs_hook=_unique)
    require(set(data) == {"instance","outbound","cpu","mib","disk_mib","observed","signature"},
            "unexpected fields")
    data["signature"] = bytes.fromhex(data["signature"])
    return adapters[provider](**data)


_PROBE = """
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from distribution.cell import preflight
from control.policy import Limits
args = json.loads(Path('../deployment.json').read_text())['setup_args']
assert args[::2] == ['--mode','--workers','--slots'] and args[1] == 'linux-dev'
preflight(args[1], Path('..'), Limits(workers=int(args[3]), slots=int(args[5])))
"""


def _probe(parent, package, expected, deployment):
    """Only trusted fixture bundles may execute. Nothing is left running."""
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        root = Path(tmp)
        archive = root/"bundle.zip"
        archive.write_bytes(package)
        manage.install(archive, root/"host", expected)
        (root/"deployment.json").write_text(json.dumps(deployment), encoding="utf-8")
        subprocess.run([sys.executable, "-I", "-B", "-c", _PROBE], timeout=20, check=True,
                       cwd=root/"host", stdin=subprocess.DEVNULL,
                       env={"PATH": "/usr/bin:/bin", "LANG": "C", "TMPDIR": str(root)})


def _publish(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            os.replace(temp, path)
            directory = os.open(path.parent, os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temp.unlink(missing_ok=True)


def transition(scope, previous, current):
    return b"vander-checkpoint-v1\n"+json.dumps([scope,previous,current],separators=(",",":")).encode()


def reconcile_receipt(path, scope, previous, current, signature, key):
    """Authenticate a separately retained transition before reopening the witness."""
    key.verify(signature,transition(scope,previous,current))
    require(digest(path.read_bytes())==current,"checkpoint substitution")
    return current


class Rehearsal:
    """The private witness is authoritative. The host DB is a replaceable projection."""
    def __init__(self, database, witness, policy, roots, key_available, clock, *, trusted_until, revoked=(), retain=None):
        self.retain = retain
        self.database, self.witness = Path(database), Path(witness)
        a, b = self.database.parent.resolve(strict=True), self.witness.parent.resolve(strict=True)
        require(a != b and a not in b.parents and b not in a.parents and self.witness.name != "operator.lock",
                "separate recovery directory")
        require(not self.database.is_symlink() and not self.witness.is_symlink(), "regular paths required")
        for folder in (a, b):
            require(folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077,
                    "private directory required")
        self.policy, self.roots = policy, tuple(roots)
        self.key_available, self.clock = key_available, clock
        self.until, self.revoked = trusted_until, frozenset(revoked)

    @contextmanager
    def _open(self, head):
        import fcntl
        with (self.witness.parent/"operator.lock").open("ab") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            op = OfflineOperator(":memory:", self.policy, self.roots, self.key_available, self.clock,
                                 trusted_until=self.until, revoked=self.revoked)
            with closing(op.db):
                if head is None:
                    require(not self.witness.exists() and not self.database.exists(), "already enrolled")
                    op.db.execute("CREATE TABLE anchor(scope TEXT, roots TEXT, withdrawn TEXT)")
                    with op.db:
                        op.db.execute("INSERT INTO anchor VALUES(?,?,?)",
                                      (op.scope, json.dumps(sorted(op.signers)), "[]"))
                else:
                    data = self.witness.read_bytes()
                    require(digest(data) == head, "stale or damaged checkpoint")
                    op.db.deserialize(data)
                scope, roots, withdrawn = op.db.execute("SELECT * FROM anchor").fetchone()
                require(scope == op.scope and json.loads(roots) == sorted(op.signers), "trust domain changed")
                op.revoked = self.revoked.union(json.loads(withdrawn))
                op.prior_checkpoint = head
                yield op

    def _commit(self, op):
        with op.db:
            op.db.execute("UPDATE anchor SET withdrawn=?", (json.dumps(sorted(op.revoked)),))
        data = op.db.serialize()
        if self.retain is not None:
            # The custodian atomically checks its own prior head and stores the
            # exact bytes before acknowledging. Lost replies require recovery.
            self.retain(op.scope,op.prior_checkpoint,data)
        _publish(self.witness, data)
        # If interrupted here, recover the new digest from trusted custody before retry.
        self._project(op)
        return digest(data)

    def _project(self, op):
        with closing(sqlite3.connect(self.database)) as db:
            op.db.backup(db)

    def delegate(self, head, identity, grant, signatures):
        """None is allowed only for first enrollment in two fresh directories."""
        with self._open(head) as op:
            op.delegate(identity, grant, signatures)
            return self._commit(op)

    def deploy(self, head, identity, snapshot, release, package, signatures, *, rollback_from=None):
        require(head is not None, "checkpoint required")
        with self._open(head) as op:
            result = op.install(identity, snapshot, release, package, signatures, rollback_from=rollback_from)
            _probe(self.database.parent, package, release.sha256, result["plan"])
            op.recover(identity)
            grant = current(op)
            source = SignedInventory(self.policy,bytes.fromhex(grant.inventory_key),
                                     snapshot.inventory(),snapshot.signature)
            require(plan(self.policy,source,grant.workers,self.clock)==result["plan"],"inventory changed")
            return self._commit(op), result

    def recover(self, head, identity, snapshot):
        require(head is not None, "checkpoint required")
        with self._open(head) as op:
            seq = op.recover(identity)
            grant = current(op)
            key = bytes.fromhex(grant.inventory_key)
            require(digest(key) not in op.revoked.union(grant.revoked), "inventory key withdrawn")
            source = SignedInventory(self.policy, key, snapshot.inventory(), snapshot.signature)
            deployment = plan(self.policy, source, grant.workers, self.clock)
            package, expected = op.db.execute("SELECT package,hash FROM versions WHERE seq=?", (seq,)).fetchone()
            _probe(self.database.parent, package, expected, deployment)
            op.recover(identity)
            require(plan(self.policy,source,grant.workers,self.clock)==deployment,"inventory changed")
            self._project(op)
            return seq

    def erase(self, head, identity, record):
        require(head is not None, "checkpoint required")
        with self._open(head) as op:
            op.erase(identity, record)
            return self._commit(op)

    def restore(self, head, identity, backup, expected):
        require(head is not None, "checkpoint required")
        with self._open(head) as op:
            op.restore(identity, backup, expected)
            return self._commit(op)
