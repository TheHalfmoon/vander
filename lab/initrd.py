"""Build an uncompressed Linux newc archive with a static x86-64 init."""
from pathlib import Path
import stat
import subprocess
import sys
import tempfile


def _archive(binary, modules=()):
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
    for index, payload in enumerate(modules):
        entry(6 + index, f"{index}.ko", stat.S_IFREG | 0o400, payload)
    entry(0, "TRAILER!!!", 0)
    pad(512)
    return bytes(data)


def build(path, modules=None, *, workload=False):
    """Optional vsock variant takes trusted raw .ko files in dependency order.

    Only guest PID 1 loads them. The caller verifies kernel and module pins.
    An explicit empty list selects vsock built into the guest kernel.
    """
    target = Path(path)
    flags, payloads = [], []
    if type(workload) is not bool or (workload and modules is None):
        raise ValueError("workload requires explicit vsock configuration")
    if workload:
        flags.append("-DVANDER_WORKLOAD")
    if modules is not None:
        for module in modules:
            if len(payloads) >= 32:
                raise ValueError("too many guest modules")
            with Path(module).open("rb") as stream:
                data = stream.read(8 * 1024**2 + 1)
            if (data[:6] != b"\x7fELF\x02\x01" or data[16:20] != b"\x01\x00\x3e\x00"
                    or len(data) > 8 * 1024**2):
                raise ValueError("expected raw x86-64 guest module")
            payloads.append(data)
        flags.append(f"-DVANDER_MODULE_COUNT={len(payloads)}")
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "init"
        subprocess.run(["/usr/bin/gcc", "-std=c11", "-m64", "-Os", "-Wall", "-Wextra", "-Werror",
                        "-static", "-no-pie", "-s", "-Wl,--build-id=none",
                        *flags, "-o", exe, Path(__file__).resolve().with_name("guest.c")],
                       check=True, env=dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", SOURCE_DATE_EPOCH="0"))
        binary = exe.read_bytes()
        if binary[:6] != b"\x7fELF\x02\x01" or binary[18:20] != b"\x3e\x00":
            raise RuntimeError("expected Linux x86-64 ELF")
        target.write_bytes(_archive(binary, payloads))
    return target


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 -B lab/initrd.py OUTPUT")
    print(build(sys.argv[1]))
