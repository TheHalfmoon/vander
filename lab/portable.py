"""Encrypted local Firecracker checkpoints for trusted, same-profile restarts.

The controller supplies a fresh key and ID per save, binds durable ownership and
expiry, and revokes the key before unlinking. No key enters the guest or cell.
Only active guardian workspaces and anonymous sealed descriptors see plaintext.
"""
from contextlib import contextmanager, ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import tempfile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import checkpoint, smoke
from .cell import SEALS

# Authenticated fixed header followed by independently authenticated blocks.
# A new random nonce prefix separates even failed save attempts. Block zero
# contains nonce, tick, state length and the hashes from the original pause.
HEADER = struct.Struct(">16sQI32s32s")
CHUNK = smoke.MIB
MAX_STATE = 32 * smoke.MIB
TAG = 16


def _directory(directory):
    path = Path(directory)
    info = path.lstat()
    if (not path.is_absolute() or path.resolve(strict=True) != path
            or not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        raise PermissionError("private snapshot directory required")
    return path


def _path(directory, snapshot_id):
    if type(snapshot_id) is not str or not re.fullmatch("[0-9a-f]{32}", snapshot_id):
        raise ValueError("invalid snapshot identifier")
    return _directory(directory) / (snapshot_id + ".sleep")


def _sync(directory):
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def remove(directory, snapshot_id):
    """Idempotent after durable revocation. Physical media erasure is not implied."""
    path = _path(directory, snapshot_id)
    path.unlink(missing_ok=True)
    _sync(path.parent)


def fits(directory):
    return shutil.disk_usage(_directory(directory)).free >= (smoke.RAM + 64) * smoke.MIB


def _identity(snapshot_id, secret, initrd, binding):
    if (type(secret) is not bytes or len(secret) != 32 or type(initrd) is not str
            or not re.fullmatch("[0-9a-f]{64}", initrd) or type(binding) is not str):
        raise ValueError("invalid snapshot profile")
    cpu = Path("/proc/cpuinfo").read_text().split("\n\n", 1)[0]
    features = [line for line in cpu.splitlines() if line.split(":")[0].strip()
                in {"vendor_id", "cpu family", "model", "stepping", "flags", "microcode"}]
    if not features:
        raise ValueError("unknown CPU profile")
    profile = ["vander.summary.sleep.v1", snapshot_id, binding, os.getuid(),
               os.uname().machine, os.uname().release, features, smoke.RAM, 1,
               smoke.LOCK["members"]["firecracker-v1.19.0-x86_64"], smoke.ELF_PIN, initrd]
    return AESGCM(secret), hashlib.sha256(json.dumps(profile).encode()).digest()


def _open(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    stream = os.fdopen(fd, "rb")
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        stream.close()
        raise PermissionError("private snapshot file required")
    return stream


def _blocks(length):
    for offset in range(0, length, CHUNK):
        yield min(CHUNK, length - offset)


def _members(size):
    if not 0 < size <= MAX_STATE:
        raise ValueError("invalid VM state length")
    return (("state", size), ("memory", smoke.RAM * smoke.MIB))


def save(directory, snapshot_id, secret, ref, initrd_sha256, *, binding=""):
    """Publish only verified bytes without replacing an earlier generation."""
    path = _path(directory, snapshot_id)
    checkpoint.validate(ref)
    if ref["version"] != 1:
        raise ValueError("expected paused VM")
    root = _directory(ref["root"])
    cipher, identity = _identity(snapshot_id, secret, initrd_sha256, binding)
    prefix = os.urandom(8)
    hashes = [bytes.fromhex(value) for value in ref["hashes"]]
    size = (root / "state").lstat().st_size
    members = _members(size)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".sleep-") as out:
        out.write(prefix)
        header = HEADER.pack(bytes.fromhex(ref["nonce"]), ref["tick"], size, *hashes)
        out.write(cipher.encrypt(prefix + bytes(4), header, identity))
        index = 0
        for (name, length), expected in zip(members, hashes, strict=True):
            digest = hashlib.sha256()
            with _open(root / name) as src:
                for count in _blocks(length):
                    block = src.read(count)
                    if len(block) != count:
                        raise ValueError("short snapshot")
                    digest.update(block)
                    index += 1
                    out.write(cipher.encrypt(prefix + index.to_bytes(4, "big"), block, identity))
                if src.read(1) or digest.digest() != expected:
                    raise ValueError("changed snapshot")
        out.flush()
        os.fsync(out.fileno())
        stored = out.tell()
        os.link(out.name, path)
    _sync(path.parent)
    return stored


@contextmanager
def restore(directory, snapshot_id, secret, initrd_sha256, *, binding=""):
    """Yield an ephemeral boot frame only after authenticating the whole pair."""
    path = _path(directory, snapshot_id)
    cipher, identity = _identity(snapshot_id, secret, initrd_sha256, binding)
    with ExitStack() as resources:
        with _open(path) as src:
            prefix = src.read(8)
            index = 0

            def read(count):
                nonlocal index
                encoded = src.read(count + TAG)
                if len(encoded) != count + TAG:
                    raise ValueError("truncated snapshot")
                try:
                    block = cipher.decrypt(prefix + index.to_bytes(4, "big"), encoded, identity)
                except InvalidTag as exc:
                    raise ValueError("incompatible or corrupted snapshot") from exc
                index += 1
                return block

            nonce, tick, size, *hashes = HEADER.unpack(read(HEADER.size))
            fds = []
            for (name, length), expected in zip(_members(size), hashes, strict=True):
                fd = os.memfd_create("vander-" + name, os.MFD_ALLOW_SEALING | os.MFD_CLOEXEC)
                resources.callback(os.close, fd)
                fds.append(fd)
                digest = hashlib.sha256()
                with os.fdopen(fd, "wb", closefd=False) as out:
                    for count in _blocks(length):
                        block = read(count)
                        digest.update(block)
                        out.write(block)
                if digest.digest() != expected:
                    raise ValueError("snapshot digest mismatch")
                fcntl.fcntl(fd, fcntl.F_ADD_SEALS, SEALS)
            if src.read(1):
                raise ValueError("trailing snapshot data")
        ref = dict(version=2, pid=os.getpid(), fds=fds, nonce=nonce.hex(),
                   tick=tick, hashes=[value.hex() for value in hashes])
        checkpoint.validate(ref)
        yield ref
