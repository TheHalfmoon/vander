"""Offline content verification for bounded Linux OCI inputs and exclusive volume leases."""
import hashlib
import json
import re
import sqlite3

OCI = "application/vnd.oci.image."
MAX = 16 * 1024 * 1024


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _object(blob):
    if type(blob) is not bytes or len(blob)>262144:
        raise ValueError("metadata limit")
    obj = json.loads(blob.decode("utf-8"), object_pairs_hook=_unique)
    if type(obj) is not dict:
        raise ValueError("invalid metadata")
    return obj


def verify_image(manifest, blobs, *, approved):
    """Caller supplies trusted out-of-band allowlist. No fetch or decompression."""
    meta = _object(manifest)
    if digest(manifest) not in approved:
        raise PermissionError("unapproved manifest")
    if meta.get("schemaVersion") != 2 or meta.get("mediaType") != OCI+"manifest.v1+json":
        raise ValueError("unsupported manifest")
    layers = meta.get("layers")
    if type(layers) is not list or not 1<=len(layers)<=16:
        raise ValueError("layer count")
    seen = set()
    total = 0
    for n, desc in enumerate([meta.get("config"), *layers]):
        expected = (OCI+"config.v1+json",) if n==0 else (OCI+"layer.v1.tar", OCI+"layer.v1.tar+gzip")
        if type(desc) is not dict or set(desc)!={"mediaType","size","digest"} or desc["mediaType"] not in expected:
            raise ValueError("unsupported descriptor")
        key = desc["digest"]
        if type(key) is not str or not re.fullmatch(r"sha256:[a-f0-9]{64}",key):
            raise ValueError("invalid digest")
        blob = blobs.get(key)
        if type(blob) is not bytes or type(desc["size"]) is not int or not 0<len(blob)==desc["size"]:
            raise ValueError("blob size")
        total += len(blob)
        if total>MAX or digest(blob)!=key:
            raise ValueError("size or integrity failure")
        if n==0:
            cfg = _object(blob)
            if cfg.get("os")!="linux" or cfg.get("architecture")!="amd64":
                raise ValueError("unsupported platform")
        seen.add(key)
    if set(blobs)!=seen:
        raise ValueError("unexpected blobs")
    return digest(manifest)


class Volumes:
    """One local SQLite writer grant per provisioned tenant volume. Never mount data."""
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=3)
        self.db.execute("""CREATE TABLE IF NOT EXISTS volumes(
            id TEXT PRIMARY KEY, tenant TEXT NOT NULL, writer TEXT,
            epoch INTEGER NOT NULL DEFAULT 0, CHECK(length(id)>0 AND length(tenant)>0))""")

    def provision(self, tenant, volume):
        with self.db:
            self.db.execute("INSERT INTO volumes(id,tenant) VALUES (?,?)",(volume,tenant))

    def attach(self, tenant, volume, writer):
        if not writer:
            raise ValueError("writer required")
        with self.db:
            row = self.db.execute("""UPDATE volumes SET writer=?,epoch=epoch+1
                WHERE id=? AND tenant=? AND writer IS NULL RETURNING epoch""",
                (writer,volume,tenant)).fetchone()
            if not row:
                raise PermissionError("volume unavailable")
            return row[0]

    def detach(self, tenant, volume, writer, epoch, *, fenced):
        if fenced is not True:
            raise PermissionError("stop evidence required")
        with self.db:
            count = self.db.execute("""UPDATE volumes SET writer=NULL
                WHERE id=? AND tenant=? AND writer=? AND epoch=?""",
                (volume,tenant,writer,epoch)).rowcount
            if count != 1:
                raise PermissionError("stale lease")

    def close(self):
        self.db.close()
