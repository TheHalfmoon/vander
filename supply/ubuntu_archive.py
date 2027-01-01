"""Verify the frozen Ubuntu publication, not the current update channel."""
import argparse
import hashlib
import json
import lzma
from pathlib import Path
import subprocess
import tempfile
from urllib.request import urlopen

from . import dev_assets, dev_modules

SNAPSHOT = "https://snapshot.ubuntu.com/ubuntu/20270101T040000Z/dists/resolute-updates/"
KEY = "F6ECB3762474EDA9D21B7022871920D1991BC93C"
RELEASE = "14456a7c452690bdca65cda46f8c0a200b94874c8a3ce900e54e7ff0f8c24633"
INDEXES = ("main/source/Sources.xz", "main/binary-amd64/Packages.xz")


def require(condition, label):
    if not condition:
        raise ValueError(label)


def fields(raw):
    result = {}
    current = None
    for line in raw.splitlines():
        if line.startswith((" ", "\t")):
            require(current, "unexpected continuation")
            result[current] += "\n" + line.strip()
        else:
            current, sep, value = line.partition(":")
            require(sep and current and current not in result, "invalid or duplicate field")
            result[current] = value.strip()
    return result


def checksums(record):
    output = {}
    for row in record["Checksums-Sha256"].strip().splitlines():
        digest, size, name = row.split()
        require(name not in output and Path(name).name == name and name not in (".", ".."),
                "invalid member")
        output[name] = [digest, int(size)]
    return output


def one(raw, name):
    matches = [fields(p) for p in raw.split("\n\n") if p.startswith("Package: " + name + "\n")]
    require(len(matches) == 1 and matches[0]["Version"] == dev_assets.VERSION, "ambiguous publication")
    return matches[0]


def checked(path, expected):
    digest, size = expected
    require(not path.is_symlink() and path.is_file() and path.stat().st_size == size, "size or type")
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest, "content mismatch")


def indexes(directory, fetch=False):
    def read(relative):
        target = directory / Path(relative).name
        if fetch:
            with urlopen(SNAPSHOT + relative, timeout=30) as response:
                data = response.read(2**21 + 1)
            require(len(data) <= 2**21, "index too large")
            with target.open("xb") as stream:
                stream.write(data)
        require(not target.is_symlink() and target.is_file()
                and target.stat().st_size <= 2**21, "index type or size")
        return target.read_bytes()

    release = read("InRelease")
    require(hashlib.sha256(release).hexdigest() == RELEASE, "unreviewed release")
    # Only consume the authenticated cleartext returned by gpgv.
    with tempfile.TemporaryDirectory() as home:
        verified = subprocess.run(["/usr/bin/gpgv", "--homedir", home, "--keyring",
            "/usr/share/keyrings/ubuntu-archive-keyring.gpg", "--status-fd", "2", "--output", "-", "-"],
            input=release, capture_output=True, check=True)
    valid = [line.split()[2] for line in verified.stderr.decode().splitlines()
             if line.startswith("[GNUPG:] VALIDSIG ")]
    require(valid == [KEY], "unexpected archive signer")
    meta = fields(verified.stdout.decode().strip())
    require(meta["Origin"] == "Ubuntu" and meta["Suite"] == "resolute-updates", "wrong suite")
    rows = [line.split() for line in meta["SHA256"].strip().splitlines()]
    result = []
    for name in INDEXES:
        compressed = read(name)
        require([r for r in rows if r[-1] == name] ==
                [[hashlib.sha256(compressed).hexdigest(), str(len(compressed)), name]], "index mismatch")
        result.append(lzma.decompress(compressed).decode())
    return result


def verify(directory, cache, fetch=False):
    from .inventory import SOURCES
    sources, binaries = indexes(directory, fetch)
    proof = {}
    for source, binary in (("linux", dev_modules), ("linux-signed", dev_assets)):
        directory_name = "pool/main/l/" + source
        src = one(sources, source)
        package = one(binaries, binary.PACKAGE)
        version = dev_assets.VERSION
        require(src["Directory"] == directory_name and package["Source"] == source
                and package["Architecture"] == "amd64" and package["SHA256"] == binary.PIN
                and package["Filename"] == f"{directory_name}/{binary.PACKAGE}_{version}_amd64.deb",
                "binary source mismatch")
        entries = checksums(src)
        descriptor = source + ".dsc"
        expected = entries.pop(f"{source}_{version}.dsc")
        require(expected[0] == SOURCES[descriptor][1], "descriptor pin mismatch")
        path = cache / descriptor
        checked(path, expected)
        body = path.read_text().split("\n\n", 1)[1].split("\n-----BEGIN PGP SIGNATURE-----", 1)[0]
        record = fields(body.strip())
        require(record["Source"] == source and record["Version"] == version
                and entries and checksums(record) == entries, "source inventory mismatch")
        for name, spec in entries.items():
            checked(cache / name, spec)
        proof[source] = dict(version=version, descriptor=expected[0], members=entries,
                             binary=binary.PACKAGE, sha256=binary.PIN)
    return dict(snapshot=SNAPSHOT, inrelease=RELEASE, archive_signer=KEY, packages=proof)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--fetch", action="store_true", help="Fetch into a new directory")
    args = parser.parse_args()
    if args.fetch:
        args.directory.mkdir(mode=0o700)
    print(json.dumps(verify(args.directory, args.cache, args.fetch), indent=2, sort_keys=True))
