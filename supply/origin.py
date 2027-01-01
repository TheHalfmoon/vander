"""Check immutable release bytes in memory. Never extract or execute."""
import hashlib
import io
import json
from pathlib import Path
import tarfile
from urllib.request import urlopen

LOCK = json.loads(Path(__file__).with_name("components.lock.json").read_text())


def verify(data):
    if len(data) != LOCK["size"] or hashlib.sha256(data).hexdigest() != LOCK["sha256"]:
        raise ValueError("unrecognized release")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for name, digest in LOCK["members"].items():
            member = archive.getmember("release-v1.19.0-x86_64/" + name)
            if not member.isfile() or member.size > 8_000_000:
                raise ValueError(name)
            if hashlib.sha256(archive.extractfile(member).read()).hexdigest() != digest:
                raise ValueError(name)
    return LOCK["sha256"]


def blockers(checks):
    required = {"artifact_attestation", "sbom", "jailer", "private_listener",
                "meter", "independent_watchdog", "host_qualified",
                "launch_hook", "no_direct_wake", "no_telemetry", "deny_network"}
    return sorted(k for k in required if checks.get(k) is not True)


if __name__ == "__main__":
    with urlopen(LOCK["archive"], timeout=30) as response:
        print(verify(response.read(LOCK["size"] + 1)))
    print("Archive matches. Launch HOLD.")
