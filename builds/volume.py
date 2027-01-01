"""Offline Python fixture image and tenant-scoped SQLite snapshot volumes."""
import io
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tarfile
import tempfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from builds.catalog import PINS, _package, _stage, manifest
from builds.catalog_release import PUBLIC, SIGNATURE
from builds.policy import MAX, OCI, Volumes, digest, verify_image


_BUILD = """
import sys
with open('/out/root.tar', 'xb') as layer:
    for name in sys.argv[1:]:
        data = open(name, 'rb').read()
        layer.write(sys.stdin.buffer.read(512))
        layer.write(data)
        layer.write(bytes(-len(data) % 512))
    layer.write(bytes(1024))
"""
_RUN = """
import sys
sys.path.insert(0, '/app')
import score
path = '/data/total'
total = int(open(path).read()) + score.score(sum(range(7)))
with open(path, 'w') as f:
    f.write(str(total))
"""
_PY = ["/usr/bin/python3", "-I", "-S", "-B", "-c"]
_LIMITS = ["--cpu=3:3", "--as=134217728:134217728", "--nofile=64:64", "--core=0:0"]
_APPROVED = {
    1: "sha256:d19c0b5d828733eeac66430f4e24adf568c66dd679c343e8ae7c98dbcd3b8da4",
    2: "sha256:2a9efadd40f7f7aba8ae74bf0fe566309a3f2189e81573b1788309f9e6cc0132",
}


def _guest(root, writable, target, args, headers=b""):
    if os.geteuid() == 0:
        raise PermissionError("unprivileged Linux required")
    for path in ("proc", "dev", "out", "data", "usr/lib/python3.14/lib-dynload"):
        (root / path).mkdir(parents=True, exist_ok=True)
    limit = MAX if target == "/out" else 32
    subprocess.run([
        "/usr/bin/prlimit", *_LIMITS, f"--fsize={limit}:{limit}", "--",
        "/usr/bin/bwrap", "--die-with-parent", "--unshare-all", "--new-session",
        "--cap-drop", "ALL", "--clearenv", "--ro-bind", str(root), "/",
        "--proc", "/proc", "--dev", "/dev", "--bind", str(writable), target,
        *_PY, *args,
    ], input=headers, env={}, timeout=10, check=True, stdout=subprocess.DEVNULL)


def _files(version):
    approved = manifest()
    Ed25519PublicKey.from_public_bytes(PUBLIC).verify(SIGNATURE, approved)
    name, package = _package("python3", version)
    return approved, "/app/" + name, package


def _json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def _image(version, layer=None):
    """Construct or check the complete deterministic layer against signed inputs."""
    approved, app, package = _files(version)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "root"
        out = Path(temp) / "out"
        out.mkdir()
        _stage(root, "python3")
        (root / "app").mkdir()
        (root / app[1:]).write_bytes(package)
        paths = sorted([*PINS["python3"], app])
        expected = io.BytesIO()
        headers = bytearray()
        for path in paths:
            data = (root / path[1:]).read_bytes()
            item = tarfile.TarInfo(path[1:])
            item.mode = 0o555
            item.size = len(data)
            header = item.tobuf(tarfile.USTAR_FORMAT)
            headers.extend(header)
            expected.write(header)
            expected.write(data)
            expected.write(bytes(-len(data) % 512))
        expected.write(bytes(1024))
        if expected.tell() > MAX:
            raise ValueError("layer limit")
        if layer is None:
            _guest(root, out, "/out", [_BUILD, *paths], bytes(headers))
            layer = (out / "root.tar").read_bytes()
        if layer != expected.getvalue():
            raise PermissionError("image drift")

    def descriptor(kind, data):
        return dict(mediaType=OCI + kind, digest=digest(data), size=len(data))

    provenance = dict(catalog=digest(approved), package=digest(package),
                      builder=digest(_BUILD.encode()), version=str(version))
    config = _json(dict(os="linux", architecture="amd64",
                        config=dict(Entrypoint=[*_PY, _RUN], Labels=provenance),
                        rootfs=dict(type="layers", diff_ids=[digest(layer)])))
    metadata = _json(dict(schemaVersion=2, mediaType=OCI + "manifest.v1+json",
                          layers=[descriptor("layer.v1.tar", layer)],
                          config=descriptor("config.v1+json", config)))
    blobs = {digest(config): config, digest(layer): layer}
    key = verify_image(metadata, blobs, approved={_APPROVED[version]})
    return layer, dict(provenance, image=key, layer=digest(layer))


def _execute(layer, total, version):
    with tempfile.TemporaryDirectory() as temp:
        data = Path(temp) / "data"
        root = Path(temp) / "guest"
        data.mkdir()
        root.mkdir()
        path = data / "total"
        path.write_bytes(str(total).encode())
        # Only called on exact, deterministic USTAR bytes from _image.
        with tarfile.open(fileobj=io.BytesIO(layer), mode="r:") as archive:
            for member in archive:
                dest = root / member.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(archive.extractfile(member).read())
                dest.chmod(0o555)
        _guest(root, data, "/data", [_RUN])
        result = total + 21 * version
        if (list(data.iterdir()) != [path] or path.is_symlink() or not path.is_file()
                or path.read_bytes() != str(result).encode()):
            raise PermissionError("unexpected volume output")
        return result


def _seal(tenant, volume, total, current, previous):
    return digest(_json([tenant, volume, total, current, previous]))


class FixtureVolumes(Volumes):
    """One verified template and one numeric snapshot per volume."""
    def __init__(self, path):
        super().__init__(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS snapshots(
                id TEXT PRIMARY KEY, total INTEGER NOT NULL, current INTEGER NOT NULL,
                previous INTEGER, checksum TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS changes(
                id TEXT, operation TEXT, action TEXT, result TEXT, PRIMARY KEY(id,operation));
            CREATE TABLE IF NOT EXISTS images(
                id TEXT, version INTEGER, layer BLOB NOT NULL, receipt BLOB NOT NULL,
                PRIMARY KEY(id,version));
        """)

    def provision(self, tenant, volume):
        for value in (tenant, volume):
            if type(value) is not str or not re.fullmatch("[A-Za-z0-9_-]{1,64}", value):
                raise ValueError("invalid identity")
        layer, receipt = _image(1)
        with self.db:
            self.db.execute("INSERT INTO volumes(id,tenant) VALUES (?,?)", (volume, tenant))
            self.db.execute("INSERT INTO images VALUES (?,?,?,?)", (volume, 1, layer, _json(receipt)))
            self.db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?)",
                            (volume, 0, 1, None, _seal(tenant, volume, 0, 1, None)))
        return receipt

    def change(self, tenant, volume, action, *, operation=None):
        if type(tenant) is not str or type(volume) is not str:
            raise PermissionError("identity required")
        if action not in ("run", "upgrade", "rollback", "delete"):
            raise ValueError("unsupported action")
        if operation is not None and (action=="delete" or type(operation) is not str
                                      or not re.fullmatch("[a-f0-9]{32}", operation)):
            raise ValueError("invalid operation")
        writer = secrets.token_hex(16)
        # Only a private copy is mounted. No subprocess can commit to SQLite.
        # Attach, publish and detach in one transaction so a dead controller
        # cannot leave a committed lease or publish a partial guest write.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            lease = self.db.execute("""UPDATE volumes SET writer=?,epoch=epoch+1
                WHERE id=? AND tenant=? AND writer IS NULL RETURNING epoch""",
                (writer, volume, tenant)).fetchone()
            if not lease:
                raise PermissionError("volume unavailable")
            if operation:
                prior = self.db.execute("SELECT action,result FROM changes WHERE id=? AND operation=?",
                                        (volume, operation)).fetchone()
                if prior:
                    if prior[0] != action:
                        raise ValueError("operation conflict")
                    self.db.execute("UPDATE volumes SET writer=NULL WHERE id=?", (volume,))
                    return tuple(json.loads(prior[1]))
            if action == "delete":
                for table in ("changes", "snapshots", "images", "volumes"):
                    self.db.execute(f"DELETE FROM {table} WHERE id=?", (volume,))
                return
            state = self.db.execute(
                "SELECT total,current,previous,checksum FROM snapshots WHERE id=?", (volume,)
            ).fetchone()
            if not state or state[-1] != _seal(tenant, volume, *state[:-1]):
                raise PermissionError("volume drift")
            total, current, previous, _ = state
            if action == "rollback":
                if previous != 1 or current != 2:
                    raise PermissionError("no rollback")
                self.db.execute("DELETE FROM images WHERE id=? AND version=2", (volume,))
                current, previous = previous, None
            row = self.db.execute(
                "SELECT layer,receipt FROM images WHERE id=? AND version=?", (volume, current)
            ).fetchone()
            if not row:
                raise PermissionError("image missing")
            layer, receipt = _image(current, row[0])
            if _json(receipt) != row[1]:
                raise PermissionError("provenance drift")
            if action == "upgrade":
                if current != 1:
                    raise PermissionError("already upgraded")
                current, previous = 2, current
                layer, receipt = _image(current)
                self.db.execute("INSERT INTO images VALUES (?,?,?,?)",
                                (volume, current, layer, _json(receipt)))
            result = _execute(layer, total, current)
            # Upgrade and rollback probes discard their private writes.
            if action == "run":
                total = result
            self.db.execute("UPDATE snapshots SET total=?,current=?,previous=?,checksum=? WHERE id=?",
                            (total, current, previous, _seal(tenant, volume, total, current, previous), volume))
            if self.db.execute("""UPDATE volumes SET writer=NULL
                  WHERE id=? AND tenant=? AND writer=? AND epoch=?""",
                  (volume, tenant, writer, lease[0])).rowcount != 1:
                raise PermissionError("lease lost")
            if operation:
                self.db.execute("INSERT INTO changes VALUES(?,?,?,?)",
                                (volume, operation, action, json.dumps([total, receipt])))
            return total, receipt
