"""Generate deterministic supplementary link evidence on the pinned Ubuntu builder.

Only read pinned release bytes. Never execute upstream ELF files. Guest linker
maps describe selected archive members, including any subsequently discarded
sections. Rust symbols, source paths and DWARF are positive observations only.
A complete publisher link map and authenticated build statement remain required.
"""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import tomllib
import zlib

from lab.initrd import _archive
from . import dev_modules, origin, provenance

RUST = "20ddd01716a87c0fcf06ae4752d85a4abc15bcdf"
# Rust CI recipe at the compiler commit visible in both binaries. This is
# supporting evidence only. A custom sysroot could use a different musl.
MUSL_RECIPE = {
    "url": f"https://raw.githubusercontent.com/rust-lang/rust/{RUST}/src/ci/docker/scripts/musl-toolchain.sh",
    "sha256": "e3638af5585f105c3ef4daa9b2bf0a5a3316f470d2fd4d58eab652d0a7535add",
    "musl_cross_make": "3635262e4524c991552789af6f36211a335a77b3",
    "recipe_version": "1.2.5",
    "recipe_overlays": ["musl-cve-2026-6042.diff", "musl-cve-2026-40200.diff", "musl-cve-2026-107891.diff"],
    "publisher_revision": "NOASSERTION",
}
ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="0")


def require(value, cause):
    if not value:
        raise ValueError(cause)


def pinned(path, digest, limit=8_000_000):
    require(not path.is_symlink() and path.is_file(), "invalid input")
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    require(len(raw) <= limit and sha256(raw).hexdigest() == digest, "artifact mismatch")
    return raw


def readelf(path, *options):
    return subprocess.check_output(["/usr/bin/readelf", "--wide", "--debug-dump=no-follow-links",
                                    *options, path], env=ENV, timeout=30).decode("utf8", "replace")


def debug_pair(raw, section_headers, debug, name):
    header = re.search(r"\.gnu_debuglink\s+PROGBITS\s+\w+\s+(\w+)\s+(\w+)", section_headers)
    require(header, "debuglink absent")
    start, size = (int(value, 16) for value in header.groups())
    record = raw[start:start + size]
    expected = (name + ".debug").encode() + b"\0"
    require(record == expected + bytes(-len(expected) % 4) + zlib.crc32(debug).to_bytes(4, "little"),
            "debuglink mismatch")


def rust_evidence(raw, symbols, locked):
    paths = sorted({item.decode() for item in re.findall(
        rb"/usr/local/rust/registry/src/index\.crates\.io-[a-f0-9]+/([A-Za-z0-9_.+-]+)/", raw)})
    require(paths and set(paths) <= set(locked), "crate path outside lock")
    standard = sorted({item.decode() for item in re.findall(
        rb"/cargo/registry/[a-f0-9]+/([A-Za-z0-9_.+-]+)(?=/|\0)", raw)})
    # Rust v0 crate-root identifiers carry length-prefixed names. Keep
    # candidate packages separate from versioned paths, especially for
    # repeated crates, dependency aliases and Rust's own library code.
    roots = set()
    for symbol in re.findall(r"\s(_R\S+)", symbols):
        for match in re.finditer(r"Cs[A-Za-z0-9]+_(\d{1,3})_?", symbol):
            n = int(match[1])
            value = symbol[match.end():match.end() + n]
            if len(value) == n and re.fullmatch(r"[A-Za-z_]\w*", value):
                roots.add(value)
    require(roots, "missing Rust symbols")
    candidates = {name: sorted(k for k, package in locked.items() if package.replace("-", "_") == name)
                  for name in sorted(roots)}
    aws = sorted({"aws-lc-sys-" + ".".join(v) for v in re.findall(r"\saws_lc_(\d+)_(\d+)_(\d+)_", symbols)})
    require(set(aws) <= set(locked), "native symbol outside lock")
    return dict(versioned_registry_paths=paths, sysroot_registry_paths=standard,
                native_symbol_versions=aws, symbol_name_candidates=candidates,
                lock_without_path_or_name_signal=sorted(set(locked) - set(paths) - set(aws)
                                                        - set().union(*candidates.values())))


def binary(tmp, name, raw, debug, locked):
    path, companion = tmp / name, tmp / (name + ".symbols")
    path.write_bytes(raw)
    companion.write_bytes(debug)
    header = readelf(path, "-SW", "-n", "-l", "-d", "-p", ".comment")
    require("INTERP" not in header and "(NEEDED)" not in header, "dynamic dependency")
    debug_pair(raw, header, debug, name)
    ids = re.findall(r"Build ID: ([a-f0-9]+)", header)
    require(len(ids) == 1 and ids == re.findall(r"Build ID: ([a-f0-9]+)", readelf(companion, "-n")),
            "debug build ID")
    rust = set(re.findall(rb"/rustc/([0-9a-f]{40})/", raw + debug))
    require(rust == {RUST.encode()} and "rustc version 1.100.1" in header, "compiler revision")
    info = readelf(companion, "--debug-dump=info")
    musl = sorted(set(re.findall(r"DW_AT_name[^\n]*?\.\./src_musl/([A-Za-z0-9_./-]+)", info)))
    require("src/env/__libc_start_main.c" in musl, "musl source evidence missing")
    return dict(sha256=sha256(raw).hexdigest(), debug_sha256=sha256(debug).hexdigest(),
                build_id=ids[0], rust_commit=RUST, musl_dwarf_paths=musl,
                **rust_evidence(raw + debug, readelf(path, "-s"), locked))


def map_inputs(report, pins, scratch):
    selected = {}
    objects = []
    require(report.startswith("Archive member included to satisfy reference by file (symbol)"), "map format")
    for item in re.findall(r"^LOAD (\S+)$", report, re.M):
        path = Path(item).resolve()
        if path.parent == scratch and re.fullmatch(r"cc\w+\.o", path.name):
            continue  # only compiler-produced guest object in our private TMPDIR
        key = "builder" + str(path)
        require(key in pins and path.suffix in (".a", ".o"), "unknown linker input")
        if path.suffix == ".a":
            selected[key] = set()
        else:
            objects.append(key)
    head, sep, _ = report.partition("\nDiscarded input sections")
    require(sep, "incomplete linker map")
    for filename, member in re.findall(r"^((?:[A-Za-z]:)?/\S+\.a)\(([^()\s]+)\)", head, re.M):
        key = "builder" + str(Path(filename).resolve())
        require(key in selected, "unexpected archive")
        selected[key].add(member)
    expected = {key for key in pins if key.startswith("builder") and key.endswith((".o", ".a"))
                and not key.endswith("/libc_nonshared.a")}
    require(set(objects) | set(selected) == expected and all(selected.values()), "incomplete member evidence")
    return dict(objects=sorted(objects), archives={k: sorted(v) for k, v in selected.items()})


def guest(tmp, profile, assets, pins):
    flags, modules = [], []
    if profile == "workload":
        flags.append("-DVANDER_WORKLOAD")
    if profile != "plain":
        modules = [p.read_bytes() for p in dev_modules.module_files(assets / "modules")]
        flags.append(f"-DVANDER_MODULE_COUNT={len(modules)}")
    exe, report = tmp / "init", tmp / "link.map"
    subprocess.run(["/usr/bin/gcc", "-std=c11", "-m64", "-Os", "-Wall", "-Wextra", "-Werror",
                    "-static", "-no-pie", "-s", "-Wl,--build-id=none", "-Wl,-Map=" + str(report),
                    *flags, "-o", exe, provenance.ROOT / "lab/guest.c"],
                   check=True, timeout=30, env=dict(ENV, TMPDIR=str(tmp)))
    digest = sha256(_archive(exe.read_bytes(), modules)).hexdigest()
    require(digest == pins["initrd/" + profile], "guest differs from reviewed image")
    return dict(initrd_sha256=digest, **map_inputs(report.read_text(), pins, tmp))


def audit(assets, cache):
    sbom = provenance.verify_assets(assets)
    pins = provenance._manifest()
    cargo = pinned(cache / "Cargo.lock", pins["upstream/Cargo.lock"])
    locked = {p["name"] + "-" + p["version"]: p["name"] for p in tomllib.loads(cargo.decode())["package"]}
    archive = pinned(cache / "fc.tgz", origin.LOCK["sha256"])
    release = origin.verify(archive)
    products = {}
    with tempfile.TemporaryDirectory() as directory, tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tmp = Path(directory).resolve()
        for name in ("firecracker", "jailer"):
            raw = pinned(assets / name, pins["assets/" + name])
            member = tar.getmember(f"release-{origin.LOCK['tag']}-x86_64/{name}-{origin.LOCK['tag']}-x86_64.debug")
            require(member.isfile() and member.size <= 8_000_000, "debug member")
            products[name] = binary(tmp, name, raw, tar.extractfile(member).read(), locked)
        guests = {p: guest(tmp, p, assets, pins) for p in ("plain", "vsock", "workload")}
    return dict(schema=1, sbom_sha256=sbom, release_sha256=release, binaries=products,
                guests=guests, musl=MUSL_RECIPE, publisher_link_map="unverified", redistribution="HOLD")


def canonical(report):
    return (json.dumps(report, sort_keys=True, indent=2) + "\n").encode()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("assets", type=Path)
    cli.add_argument("cache", type=Path, help="contains fc.tgz and Cargo.lock")
    cli.add_argument("--check", type=Path, help="require byte-identical prior evidence")
    args = cli.parse_args()
    data = canonical(audit(args.assets, args.cache))
    if args.check:
        pinned(args.check, sha256(data).hexdigest())
    else:
        import sys
        sys.stdout.buffer.write(data)
