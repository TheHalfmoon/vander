"""Firecracker 1.19 requests and read-only inspection. No live launch path."""
from dataclasses import dataclass
from http.client import HTTPConnection
import json
import socket


class UnixControl(HTTPConnection):
    def __init__(self, socket_path):
        super().__init__("localhost", timeout=1)
        self.socket_path = socket_path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


def inspect(socket_path, transport=UnixControl):
    """Trusted operator-provisioned socket inside private management tree only."""
    conn = transport(socket_path)
    try:
        conn.request("GET", "/")
        response = conn.getresponse()
        if response.status != 200:
            raise ConnectionError("cannot confirm VM state")
        data = response.read(16385)
        if len(data) > 16384:
            raise ValueError("oversized VMM response")
        result = json.loads(data)
        if result["state"] not in ("Running", "Paused", "Not started"):
            raise ValueError("unrecognized VMM state")
        return result["id"], result["state"]
    finally:
        conn.close()


def cold_config():
    # Network interfaces and host-mounted data are deliberately absent.
    return {"machine-config": {"vcpu_count": 2, "mem_size_mib": 4096, "smt": False},
            "boot-source": {"kernel_image_path": "/kernel", "boot_args": "console=ttyS0 panic=1 reboot=k pci=off"},
            "drives": [{"drive_id": "rootfs", "path_on_host": "/rootfs",
                        "is_root_device": True, "is_read_only": True}]}


def launch(*args, **kwargs):
    raise PermissionError("HOLD: host, jailer, grant and release gates unqualified")


@dataclass(frozen=True)
class Launch:
    identity: str
    epoch: int
    boot: str


def reconcile(expected, observed, durable_fence=False):
    """A missing response cannot safely authorize launching a second computer."""
    if durable_fence is True and observed == []:
        return "RETIRED"
    if durable_fence is False and len(observed) == 1 and observed[0] == expected:
        return "ADOPT"
    return "QUARANTINE"
