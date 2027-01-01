"""Offline guest initramfs inputs. No module installation or loading."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

from .dev_assets import INDEX, KERNEL, VERSION, checked

PACKAGE = "linux-modules-" + KERNEL
PIN = "2434e3476eb8f77d37905fd3faddf87026507e4a66aa3e04d12ddccf2e3d34ae"
PINS = {
    "vsock.ko": "1f5a5b62acadfabfe8b5d07e1cb445973b3b1936d955ac60953c2ec4df21f4eb",
    "vmw_vsock_virtio_transport_common.ko": "9271ed6bdca3b4b14a08580b53169ff154c2b84242fbcc23b484275c5d3f2022",
    "vmw_vsock_virtio_transport.ko": "c5a8a5e586bb30651f9278270fd2bdac864269cc2a25203999c0af6e2426bacb",
}


def module_files(folder) -> list[Path]:
    """Validate an operator-owned private directory and return only pinned paths in dependency order."""
    root = Path(folder)
    if root.is_symlink() or not root.is_dir() or {p.name for p in root.iterdir()} != set(PINS):
        raise ValueError("unexpected module directory")
    paths = []
    for name, digest in PINS.items():
        path = root / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 8 << 20:
            raise ValueError("invalid module file")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("module digest mismatch")
        paths.append(path)
    return paths


def metadata():
    release = subprocess.check_output(
        ["gpgv", "--keyring", "/usr/share/keyrings/ubuntu-archive-keyring.gpg", "--output", "-", "-"],
        input=Path(INDEX + "InRelease").read_bytes())
    match = re.search(rb"^ ([0-9a-f]{64}) +([0-9]+) main/binary-amd64/Packages$",
                      release, re.MULTILINE)
    if not match:
        raise ValueError("unsigned package index")
    index = checked(Path(INDEX + "main_binary-amd64_Packages").read_bytes(),
                    match[2], match[1].decode())
    for entry in index.decode().split("\n\n"):
        if entry.startswith("Package: " + PACKAGE + "\n"):
            fields = dict(s.split(": ", 1) for s in entry.splitlines() if ": " in s and not s.startswith(" "))
            if (fields.get("SHA256") == PIN and fields.get("Architecture") == "amd64"
                    and fields.get("Version") == VERSION and fields.get("Source") == "linux"):
                return int(fields["Size"])
    raise ValueError("guest kernel modules pin unavailable")


def unpack(deb, target):
    base = f"./usr/lib/modules/{KERNEL}/"
    required = {f"kernel/drivers/virtio/{name}.ko" for name in ("virtio", "virtio_ring", "virtio_mmio")}
    with subprocess.Popen(["dpkg-deb", "--fsys-tarfile", deb], stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
            for item in tar:
                if item.name == base + "modules.builtin" and item.isfile():
                    required.difference_update(tar.extractfile(item).read().decode().splitlines())
                name = Path(item.name).name.removesuffix(".zst")
                if (name not in PINS or not item.isfile()
                        or item.name != base + "kernel/net/vmw_vsock/" + name + ".zst"):
                    continue
                data = subprocess.check_output(["zstd", "-dq", "-c"], input=tar.extractfile(item).read())
                path = target / name
                with path.open("xb") as stream:
                    stream.write(data)
        if proc.wait():
            raise ValueError("package stream failed")
    if required:
        raise ValueError("virtio builtins missing")
    seen = set()
    for path in module_files(target):
        deps = subprocess.check_output(["modinfo", "-F", "depends", path], text=True).strip()
        abi = subprocess.check_output(["modinfo", "-F", "vermagic", path], text=True).split()[0]
        if abi != KERNEL or (deps and not set(deps.split(",")) <= seen):
            raise ValueError("kernel module dependency or ABI mismatch")
        seen.add(path.stem)


def stage(dest):
    if os.geteuid() == 0 or dest.exists() or dest.is_symlink():
        raise PermissionError("ordinary operator and fresh destination required")
    size = metadata()
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        subprocess.run(["apt-get", "download", PACKAGE + "=" + VERSION], cwd=folder, check=True)
        deb, = folder.glob("*.deb")
        with deb.open("rb") as stream:
            if deb.stat().st_size != size or hashlib.file_digest(stream, "sha256").hexdigest() != PIN:
                raise ValueError("invalid package")
        target = folder / "result"
        target.mkdir(mode=0o700)
        unpack(deb, target)
        target.rename(dest)
        for path in module_files(dest):
            print(PINS[path.name], path.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    os.umask(0o077)
    stage(parser.parse_args().destination.absolute())
