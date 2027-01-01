"""Firecracker 1.19 lab adapter. The real mutation gate stays closed."""
from dataclasses import dataclass
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import socket
import sqlite3
import stat
import struct
import time
from typing import Callable, Protocol

from .adapter import cold_config, Launch
from .contract import validate
from .guardian import authorize as launch
from .guest import check


@dataclass(frozen=True)
class Peer:
    root: Path  # operator-managed private jail root
    uid: int
    pid: int

    def connect(self, name: str) -> socket.socket:
        path = self.root / name
        if (self.uid <= 0 or self.pid <= 1 or path.resolve(strict=True) != path
                or not stat.S_ISSOCK(path.lstat().st_mode)
                or path.stat().st_uid != self.uid):
            raise PermissionError("untrusted socket")
        channel = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            channel.settimeout(1)
            channel.connect(str(path))
            pid, uid, _ = struct.unpack("iII", channel.getsockopt(
                socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if (pid, uid) != (self.pid, self.uid):
                raise PermissionError("unexpected peer")
            return channel
        except BaseException:
            channel.close()
            raise


class Transport(Protocol):
    def request(self, method: str, path: str, body: dict | None) -> dict: ...
    def ready(self) -> None: ...


class UnixAPI:
    def __init__(self, peer: Peer, key: Launch | None = None):
        self.peer = peer
        self.key = key

    def request(self, method: str, path: str, body: dict | None) -> dict:
        # Freeze mutable input before validation and external approval.
        data = None if body is None else json.dumps(body, allow_nan=False).encode()
        body = json.loads(data) if data is not None else None
        if (method, path, body) != ("GET", "/", None):
            launch(self.key, self.peer, method, path, body)
        accepted = validate(method, path, body)
        conn = HTTPConnection("localhost", timeout=1)
        conn.sock = self.peer.connect("api.socket")
        try:
            conn.request(method, path, data, {"Content-Type": "application/json"})
            with conn.getresponse() as response:
                if response.status not in accepted:
                    raise ConnectionError(f"unexpected Firecracker status {response.status}")
                if method != "GET":
                    return {}
                if response.length is None or not 0 < response.length <= 16384:
                    raise ValueError("invalid instance response length")
                return json.loads(response.read())
        finally:
            conn.close()

    def ready(self) -> None:
        with self.peer.connect("guest.sock") as channel:
            check(channel)


class Machine:
    def __init__(self, api: Transport, key: Launch, grant: Callable[[Launch], bool]):
        if not re.fullmatch("[A-Za-z0-9-]{1,64}", key.identity) or not key.boot or (
                type(key.epoch) is not int or key.epoch < 1):
            raise ValueError("invalid execution")
        self.api, self.key, self.grant = api, key, grant

    def inspect(self) -> str:
        info = self.api.request("GET", "/", None)
        if (info["id"] != self.key.identity or info["vmm_version"] != "1.19.0"
                or info["state"] not in ("Running", "Paused", "Not started")):
            raise ValueError("unknown VMM")
        return info["state"]

    def authorize(self) -> None:
        if self.grant(self.key) is not True:
            raise PermissionError("grant inactive")

    def create(self) -> None:
        if self.inspect() != "Not started":
            raise RuntimeError("already started")
        spec = cold_config()
        for path, body in (
            ("/machine-config", spec["machine-config"]),
            ("/boot-source", spec["boot-source"]),
            ("/drives/rootfs", spec["drives"][0]),
            ("/vsock", {"guest_cid": 3, "uds_path": "/guest.sock"}),
            ("/actions", {"action_type": "InstanceStart"}),
        ):
            self.authorize()
            self.api.request("PUT", path, body)
        self.confirm()

    def checkpoint(self) -> None:
        if self.inspect() != "Paused":
            raise RuntimeError("pause before checkpoint")
        self.authorize()
        self.api.request("PUT", "/snapshot/create", {
            "snapshot_type": "Full", "snapshot_path": "/checkpoint/state",
            "mem_file_path": "/checkpoint/memory", "sync_snapshot_files": True})
        if self.inspect() != "Paused":
            raise RuntimeError("checkpoint raced resume")

    def restore(self) -> None:
        if self.inspect() != "Not started":
            raise RuntimeError("restore requires fresh jail")
        self.authorize()
        self.api.request("PUT", "/snapshot/load", {
            "snapshot_path": "/checkpoint/state", "resume_vm": False,
            "mem_backend": {"backend_type": "File", "backend_path": "/checkpoint/memory"}})
        self.resume()

    def pause(self) -> None:
        if self.inspect() != "Running":
            raise RuntimeError("cannot pause")
        self.api.request("PATCH", "/vm", {"state": "Paused"})
        if self.inspect() != "Paused":
            raise RuntimeError("unconfirmed pause")

    def resume(self) -> None:
        if self.inspect() != "Paused":
            raise RuntimeError("cannot resume")
        self.authorize()
        self.api.request("PATCH", "/vm", {"state": "Resumed"})
        self.confirm()

    def confirm(self) -> None:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            self.authorize()
            if self.inspect() != "Running":
                raise RuntimeError("not running")
            if time.monotonic() >= deadline:
                break
            try:
                self.api.ready()
            except PermissionError:
                raise
            except OSError:
                time.sleep(max(0, min(.1, deadline - time.monotonic())))
                continue
            self.authorize()
            if time.monotonic() < deadline:
                return
            break
        raise TimeoutError("guest readiness deadline")

    def stop(self) -> None:
        if self.inspect() != "Running":
            raise RuntimeError("independent fence needed")
        self.api.request("PUT", "/actions", {"action_type": "SendCtrlAltDel"})


class Journal:
    """One trusted operator per host. Immutable execution IDs survive restarts."""
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path, timeout=0.1)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA locking_mode=EXCLUSIVE")
        self.db.execute("""CREATE TABLE IF NOT EXISTS claims(
          id TEXT PRIMARY KEY, epoch INTEGER NOT NULL, boot TEXT NOT NULL,
          state TEXT NOT NULL)""")

    def reserve(self, *keys: Launch) -> None:
        with self.db:
            self.db.executemany("INSERT INTO claims VALUES(?,?,?,'RESERVED')",
                                [(k.identity, k.epoch, k.boot) for k in keys])

    def begin(self, key: Launch) -> None:
        with self.db:
            changed = self.db.execute("""UPDATE claims SET state='STARTING'
                WHERE id=? AND epoch=? AND boot=? AND state='RESERVED'""",
                (key.identity, key.epoch, key.boot))
            if changed.rowcount != 1:
                raise PermissionError("missing unused reservation")

    def claim(self, vm: Machine, *, restore=False) -> None:
        self.reserve(vm.key)
        self.begin(vm.key)
        if restore:
            vm.restore()
        else:
            vm.create()  # even a lost ACK consumes the only start attempt

    def state(self, key: Launch) -> str:
        row = self.db.execute("SELECT state FROM claims WHERE id=? AND epoch=? AND boot=?",
                              (key.identity, key.epoch, key.boot)).fetchone()
        if not row:
            raise PermissionError("unknown execution")
        return row[0]

    def _set(self, key: Launch, state: str) -> str:
        with self.db:
            self.db.execute("UPDATE claims SET state=? WHERE id=? AND epoch=? AND boot=?",
                            (state, key.identity, key.epoch, key.boot))
        return state

    def admitted(self, vm: Machine, inventory: list[Launch]) -> None:
        if inventory != [vm.key] or self.state(vm.key) != "STARTING":
            raise RuntimeError("ambiguous inventory")
        vm.authorize()
        self._set(vm.key, "READY")

    def stop(self, vm: Machine) -> None:
        if self.state(vm.key) != "READY":
            raise RuntimeError("independent fence needed")
        self._set(vm.key, "STOPPING")
        vm.stop()

    def recover(self, vm: Machine, inventory: list[Launch], fenced: bool = False) -> str:
        key = vm.key
        current = self.state(key)
        if fenced is True and inventory == []:
            return self._set(key, "RETIRED")
        if (fenced is False and inventory == [key]
                and current in ("STARTING", "READY")):
            try:
                vm.confirm()
            except (OSError, ValueError, RuntimeError, KeyError, TypeError):
                pass
            else:
                return self._set(key, "READY")
        return self._set(key, "QUARANTINE")
