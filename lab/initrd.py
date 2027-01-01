"""Build an uncompressed Linux newc archive with a static x86-64 init."""
from pathlib import Path
import os
import stat
import subprocess
import sys
import tempfile


def _archive(binary):
    data = bytearray()

    def pad(alignment):
        data.extend(bytes(-len(data) % alignment))

    def entry(ino, name, mode, payload=b"", major=0, minor=0):
        encoded = name.encode("ascii") + b"\0"
        fields = (ino, mode, 0, 0, 2 if stat.S_ISDIR(mode) else 1, 0,
                  len(payload), 0, 0, major, minor, len(encoded), 0)
        data.extend(b"070701")
        data.extend("".join(f"{v:08x}" for v in fields).encode("ascii"))
        data.extend(encoded)
        pad(4)
        data.extend(payload)
        pad(4)

    entry(1, "dev", stat.S_IFDIR | 0o755)
    entry(2, "proc", stat.S_IFDIR | 0o555)
    entry(3, "dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
    entry(4, "dev/ttyS0", stat.S_IFCHR | 0o600, major=4, minor=64)
    entry(5, "init", stat.S_IFREG | 0o755, binary)
    entry(0, "TRAILER!!!", 0)
    pad(512)
    return bytes(data)


def build(path):
    """Write the initrd to path. Reproducibility assumes the same GCC and libc."""
    target = Path(path)
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "init"
        subprocess.run(["gcc", "-std=c11", "-m64", "-Os", "-Wall", "-Wextra", "-Werror",
                        "-static", "-no-pie", "-s", "-Wl,--build-id=none",
                        "-o", exe, Path(__file__).resolve().with_name("guest.c")],
                       check=True, env=dict(os.environ, SOURCE_DATE_EPOCH="0"))
        binary = exe.read_bytes()
        if binary[:6] != b"\x7fELF\x02\x01" or binary[18:20] != b"\x3e\x00":
            raise RuntimeError("expected Linux x86-64 ELF")
        target.write_bytes(_archive(binary))
    return target


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 -B lab/initrd.py OUTPUT")
    print(build(sys.argv[1]))
