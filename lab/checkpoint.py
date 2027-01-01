"""Ephemeral, same-controller Firecracker memory references for trusted siblings."""
import os
from pathlib import Path
import re
import stat


def describe(cell):
    return dict(version=1, root=str(cell.root), hashes=cell.hashes,
                nonce=cell.nonce, tick=cell.tick)


def validate(ref):
    if (type(ref) is not dict or set(ref) != {"version","root","hashes","nonce","tick"}
            or type(ref["version"]) is not int or ref["version"] != 1
            or type(ref["root"]) is not str or not re.fullmatch(r"/tmp/vander-cell-[a-z0-9_]{8}", ref["root"])
            or type(ref["nonce"]) is not str or not re.fullmatch("[a-f0-9]{32}", ref["nonce"])
            or type(ref["tick"]) is not int or not 0 <= ref["tick"] < 2**63
            or type(ref["hashes"]) is not list or len(ref["hashes"]) != 2
            or not all(type(x) is str and re.fullmatch("[a-f0-9]{64}", x) for x in ref["hashes"])):
        raise ValueError("Incompatible checkpoint")


def adopt(cell, ref):
    """Pin immutable files until private restore. Never share a writable guest device."""
    validate(ref)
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
