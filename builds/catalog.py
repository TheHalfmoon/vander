"""Offline synthetic package store. The trusted application owns the SQLite file."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from builds.catalog_pins import PINS


def _package(runtime, version):
    if type(runtime) is not str or runtime not in PINS or type(version) is not int or version not in (1, 2):
        raise PermissionError("unsupported template")
    if runtime == "python3":
        return "score.py", f"def score(x): return x * {version}\n".encode()
    return "score.js", f"module.exports = x => x * {version};\n".encode()


_COMMAND = {
    "python3": ["-I", "-B", "-S", "-c",
                "import sys; sys.path.insert(0,'/app'); import score; print(score.score(sum(range(7))))"],
    "node": ["-e", "console.log(require('/app/score.js')([1,2,3,4,5,6].reduce((a,b)=>a+b)))"],
}


def manifest():
    releases = []
    for runtime in sorted(PINS):
        for version in (1, 2):
            name, data = _package(runtime, version)
            releases.append(dict(runtime=runtime, version=version, package=name,
                                 sha256=hashlib.sha256(data).hexdigest(), args=_COMMAND[runtime]))
    return json.dumps(dict(schema="vander.synthetic.v1", dependencies=PINS, templates=releases),
                      sort_keys=True, separators=(",", ":")).encode()


def _stage(root, runtime):
    for path, digest in PINS[runtime].items():
        target = root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "rb") as src:
            data = src.read((128 << 20) + 1)
        if len(data) > 128 << 20 or hashlib.sha256(data).hexdigest() != digest:
            raise PermissionError("guest dependency drift")
        target.write_bytes(data)
        target.chmod(0o555)


def _probe(runtime, version, payload):
    if os.geteuid() == 0:
        raise PermissionError("requires unprivileged Linux")
    name, approved = _package(runtime, version)
    if approved != payload:
        raise PermissionError("package drift")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        _stage(root, runtime)
        for subdir in ("proc", "dev", "app", "usr/lib/python3.14/lib-dynload"):
            (root / subdir).mkdir(parents=True, exist_ok=True)
        (root / "app" / name).write_bytes(payload)
        result = subprocess.run([
            "/usr/bin/bwrap", "--unshare-all", "--new-session", "--die-with-parent",
            "--cap-drop", "ALL", "--clearenv", "--ro-bind", directory, "/",
            "--proc", "/proc", "--dev", "/dev", "--chdir", "/app",
            "/usr/bin/" + runtime, *_COMMAND[runtime],
        ], env={}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True, timeout=10)
        if result.stdout != f"{21 * version}\n".encode():
            raise RuntimeError("guest result mismatch")
        return int(result.stdout)


class Catalog:
    """Supply an independently trusted Ed25519 key and detached signature."""
    def __init__(self, path, public_key, metadata, signature):
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, metadata)
        if metadata != manifest():
            raise PermissionError("unknown release set")
        self._approved = metadata
        self.db = sqlite3.connect(path, timeout=12)
        self.db.execute("""CREATE TABLE IF NOT EXISTS templates(
            runtime TEXT PRIMARY KEY, current INTEGER NOT NULL, payload BLOB NOT NULL,
            previous INTEGER, backup BLOB)""")

    def close(self):
        self.db.close()

    def install(self, runtime, version, package):
        return self._change(runtime, "install", version, package)

    def upgrade(self, runtime, version, package):
        return self._change(runtime, "upgrade", version, package)

    def rollback(self, runtime):
        return self._change(runtime, "rollback")

    def run(self, runtime):
        return self._change(runtime, "run")

    def _change(self, runtime, action, version=None, package=None):
        if manifest() != self._approved:
            raise PermissionError("catalog drift")
        _package(runtime, 1)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT current,payload,previous,backup FROM templates WHERE runtime=?",
                                  (runtime,)).fetchone()
            if (action == "install") != (row is None):
                raise PermissionError("installation conflict")
            previous = backup = None
            if action in ("run", "rollback"):
                version, data = row[:2] if action == "run" else row[2:]
            else:
                name, data = _package(runtime, version)
                if package != name:
                    raise PermissionError("package denied")
                if action == "upgrade":
                    previous, backup = row[:2]
                    if version <= previous or _package(runtime, previous)[1] != backup:
                        raise PermissionError("invalid upgrade")
            result = _probe(runtime, version, data)
            if action != "run":
                self.db.execute("INSERT OR REPLACE INTO templates VALUES(?,?,?,?,?)",
                                (runtime, version, data, previous, backup))
            return result
