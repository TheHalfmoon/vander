"""Verify the reviewed development profile before staging and again after guest assembly."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SBOM = "ee002bae37b1342231c71dd98cf32f97781a6484206a2aa1f112ad002215d545"


def _check(path, expected, *, tool=False):
    if (not tool and path.is_symlink()) or not path.is_file() or not 0 < path.stat().st_size <= 128 << 20:
        raise ValueError(f"invalid artifact {path.name}")
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"unrecognized artifact {path.name}")
    return expected


def _manifest():
    path = ROOT / "supply/runtime.spdx.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError("invalid manifest")
    with path.open("rb") as stream:
        raw = stream.read(1 << 20)
        if stream.read(1) or sha256(raw).hexdigest() != SBOM:
            raise ValueError("unrecognized manifest")
    document = json.loads(raw)
    pins = {p["name"]: p["checksums"][0]["checksumValue"] for p in document["packages"]
            if p.get("comment") == "Content-addressed artifact"}
    return pins


def verify_assets(assets, *, require_modules=True):
    assets = Path(assets)
    pins = _manifest()
    if assets.is_symlink() or not assets.is_dir():
        raise ValueError("asset directory")
    expected = {"vmlinux", "firecracker", "jailer"}
    if require_modules or (assets / "modules").exists():
        expected.add("modules")
    if {p.name for p in assets.iterdir()} != expected:
        raise ValueError("unrecognized asset set")
    if "modules" in expected:
        modules = assets / "modules"
        names = {k.removeprefix("assets/modules/") for k in pins if k.startswith("assets/modules/")}
        if modules.is_symlink() or not modules.is_dir() or {p.name for p in modules.iterdir()} != names:
            raise ValueError("unrecognized module set")
    for name, pin in pins.items():
        if name.startswith("assets/"):
            if "modules" in expected or not name.startswith("assets/modules/"):
                _check(assets / name.removeprefix("assets/"), pin)
        elif name.startswith(("lab/", "supply/")):
            _check(ROOT / name, pin)
        elif name.startswith("builder/"):
            _check(Path(name.removeprefix("builder")), pin, tool=True)
    return SBOM


def verify_initrd(path, *, workload):
    if workload is not None and type(workload) is not bool:
        raise ValueError("invalid guest profile")
    profile = "plain" if workload is None else "workload" if workload else "vsock"
    return _check(Path(path), _manifest()["initrd/" + profile])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    print(verify_assets(parser.parse_args().assets))
