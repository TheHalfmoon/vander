"""Same-controller fork references and ephemeral authenticated restore handles."""
import os
from pathlib import Path
import re
import stat


def describe(cell):
    return dict(version=1, root=str(cell.root), hashes=cell.hashes,
                nonce=cell.nonce, tick=cell.tick)


def validate(ref):
    common = {"version", "hashes", "nonce", "tick"}
    if (type(ref) is not dict or not common <= ref.keys() or type(ref["version"]) is not int
            or type(ref["nonce"]) is not str or not re.fullmatch("[a-f0-9]{32}", ref["nonce"])
            or type(ref["tick"]) is not int or not 0 <= ref["tick"] < 2**63
            or type(ref["hashes"]) is not list or len(ref["hashes"]) != 2
            or not all(type(x) is str and re.fullmatch("[a-f0-9]{64}", x) for x in ref["hashes"])):
        raise ValueError("Incompatible checkpoint")
    if ref["version"] == 1:
        if (ref.keys() == common | {"root"} and type(ref["root"]) is str
                and re.fullmatch(r"/tmp/vander-cell-[a-z0-9_]{8}", ref["root"])):
            return
    elif ref["version"] == 2:
        if (ref.keys() == common | {"pid", "fds"} and type(ref["pid"]) is int
                and 1 < ref["pid"] < 2**31 and type(ref["fds"]) is list and len(ref["fds"]) == 2
                and all(type(x) is int and 2 < x < 2**31 for x in ref["fds"])
                and ref["fds"][0] != ref["fds"][1]):
            return
    raise ValueError("Incompatible checkpoint")


def _copy(cell, ref):
    import fcntl
    import shutil
    from .cell import SEALS
    from . import smoke
    for dest, fd in zip(cell.files, ref["fds"], strict=True):
        path = f"/proc/{ref['pid']}/fd/{fd}"
        source = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(source, "rb") as src:
            info = os.fstat(source)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or fcntl.fcntl(source, fcntl.F_GET_SEALS) & SEALS != SEALS
                    or not 0 < info.st_size <= smoke.RAM * smoke.MIB):
                raise ValueError("Invalid sealed snapshot")
            with dest.open("xb") as out:
                shutil.copyfileobj(src, out, smoke.MIB)


def adopt(cell, ref):
    """Pin immutable files until private restore. Never share a writable guest device."""
    validate(ref)
    if ref["version"] == 2:
        _copy(cell, ref)
    else:
        root = Path(ref["root"])
        info = root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("Checkpoint ownership")
        for dest in cell.files:
            os.link(root / dest.name, dest, follow_symlinks=False)
            info = dest.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("Checkpoint member")
    cell.hashes = ref["hashes"]
    cell.nonce = ref["nonce"]
    cell.tick = ref["tick"]
    # Cell.launch(True) rehashes both before load and unlinks our references
    # after successful resume. Firecracker maps guest RAM privately.
