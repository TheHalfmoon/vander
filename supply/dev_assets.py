"""Stage pinned local development assets only. Never install or execute binaries."""
import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tarfile
import tempfile
from urllib.request import urlopen

from .origin import LOCK, verify

KERNEL = "7.0.0-56-generic"
PACKAGE = "linux-image-" + KERNEL
VERSION = "7.0.0-56.56"
PIN = "8151b2f53785fdd46b228b1765ab64bc4ba43e6f5b700e83357f5844a3bbfdba"
ELF_PIN = "9ed984b2913e7203479845d7dc26126d66c995306684ed26655386bd1df7e2f2"
INDEX = "/var/lib/apt/lists/archive.ubuntu.com_ubuntu_dists_resolute-updates_"


def checked(data, size, digest):
    if len(data) != int(size) or sha256(data).hexdigest() != digest:
        raise ValueError("size or digest mismatch")
    return data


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
    record = next((s for s in index.decode().split("\n\n") if s.startswith("Package: " + PACKAGE + "\n")), None)
    if not record:
        raise ValueError("kernel package unavailable")
    fields = dict(s.split(": ", 1) for s in record.splitlines() if ": " in s and not s.startswith(" "))
    if (fields.get("SHA256") != PIN or fields.get("Architecture") != "amd64"
            or fields.get("Version") != VERSION or fields.get("Source") != "linux-signed"):
        raise ValueError("kernel pin changed")
    return fields


def extract(image):
    if image[0x202:0x206] != b"HdrS":
        raise ValueError("unsupported kernel")
    offset, length = struct.unpack_from("<II", image, 0x248)
    start = ((image[0x1f1] or 4) + 1) * 512 + offset
    payload = image[start:start + length]
    if len(payload) != length or not payload.startswith(b"\x28\xb5\x2f\xfd"):
        raise ValueError("expected Zstandard kernel payload")
    size = int.from_bytes(payload[-4:], "little")
    if not 0 < size <= 256 << 20:
        raise ValueError("kernel size")
    elf = subprocess.check_output(["zstd", "-dq", "-c"], input=payload[:-4])
    if len(elf) != size or elf[:6] != b"\x7fELF\x02\x01" or elf[18:20] != b"\x3e\0":
        raise ValueError("expected amd64 ELF")
    return checked(elf, size, ELF_PIN)


def kernel(folder):
    fields = metadata()
    subprocess.run(["apt-get", "download", PACKAGE + "=" + fields["Version"]], cwd=folder, check=True)
    deb, = folder.glob("*.deb")
    checked(deb.read_bytes(), fields["Size"], PIN)
    stream = subprocess.check_output(["dpkg-deb", "--fsys-tarfile", deb])
    with tarfile.open(fileobj=io.BytesIO(stream)) as tar:
        image = tar.extractfile("./boot/vmlinuz-" + KERNEL).read()
    return extract(image)


def stage(dest):
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    if os.geteuid() == 0:
        raise PermissionError("run as ordinary user")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        artifacts = {"vmlinux": kernel(folder)}
        with urlopen(LOCK["archive"], timeout=45) as response:
            data = response.read(LOCK["size"] + 1)
        verify(data)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            for tool in ("firecracker", "jailer"):
                artifacts[tool] = tar.extractfile("release-v1.19.0-x86_64/" + tool + "-v1.19.0-x86_64").read()
        result = folder / "staged"
        result.mkdir(mode=0o700)
        hashes = {}
        for name, data in artifacts.items():
            (result / name).write_bytes(data)
            hashes[name] = sha256(data).hexdigest()
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        result.rename(dest)
        print(json.dumps(hashes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    os.umask(0o077)
    stage(parser.parse_args().destination.absolute())
