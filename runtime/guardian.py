"""Local host-agent protocol. No in-process authorization or launch fallback."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import secrets
import socket
import struct
import time

from supply.origin import LOCK, blockers
from .qualification import inventory, blockers as reject, Profile


def exchange(operation, key, **params):
    """Root service on a fixed private path, one sequenced packet per decision."""
    if LOCK["launch"] != "QUALIFIED":
        raise PermissionError("release HOLD")
    if Path("/proc/sys/kernel/random/boot_id").read_text().strip() != key.boot:
        raise PermissionError("boot changed")
    query = dict(version=1, operation=operation, launch=asdict(key), params=params,
                 challenge=secrets.token_hex(32))
    data = json.dumps(query, sort_keys=True, allow_nan=False).encode()
    deadline = time.monotonic() + 1
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as channel:
        channel.settimeout(1)
        channel.connect("/run/vander/guardian.socket")
        pid, uid, _ = struct.unpack("iII", channel.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != 0 or pid <= 1:
            raise PermissionError("guardian identity")
        if len(data) > 16384 or channel.send(data) != len(data):
            raise ConnectionError("guardian frame")
        packet = channel.recv(16385)
        if len(packet) > 16384:
            raise ConnectionError("oversized decision")
        result = json.loads(packet)
    if (time.monotonic() >= deadline or result["approved"] is not True
            or result["request_sha256"] != hashlib.sha256(data).hexdigest()):
        raise PermissionError("missing fresh decision")
    return result


def provision(key, host, image):
    report = inventory()
    if key.boot != report.get("boot") or reject(report) != ["approved_profile"]:
        raise PermissionError("host ineligible")
    approval = exchange("qualify", key, host=host, image=image, inventory=report, members=LOCK["members"])
    profile = Profile(**approval["profile"])
    def verified(p):
        return exchange("verify-profile", key, host=host, profile=p,
                        ticket=approval["ticket"])["valid"] is True

    if (profile.image_sha256 != image or blockers(approval["checks"])
            or reject(report, profile, verified)):
        raise PermissionError("profile or independent acceptance missing")
    result = exchange("provision", key, host=host, ticket=approval["ticket"])
    if blockers(result["checks"]):
        raise PermissionError("jailer or watchdog missing")
    return result


def authorize(key, peer, method, path, body):
    result = exchange("authorize", key, pid=peer.pid, uid=peer.uid, root=str(peer.root),
                      method=method, path=path, body=body)
    if blockers(result["checks"]) or result["grant_active"] is not True:
        raise PermissionError("inactive execution")
