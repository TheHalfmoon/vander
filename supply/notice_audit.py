"""Reconcile the seven V7 registry notice gaps without inferring binary membership.

Verify the committed bundle offline. Add --cache DIR for Cargo.lock archive checks
or --upstream for HTTPS comparison with pinned repository files (no credentials).
Run --rebuild --cache DIR in a maintainer checkout to regenerate the register and
archive excerpts, then review and pin any intended change. No distribution grant.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tarfile
import tomllib
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
REGISTER = "notice-register.json"
EXCERPTS = "notice-crates.txt"
PIN = "2386b6472f36139808c02d8c4176e02a90325d1768f36091ed3c7b93ef65b5d2"
WIN = ("retep998/winapi-rs", "9497609ef44cc9bcd16cd2411c0ee6ccaf5483aa",
       ("LICENSE-APACHE", "LICENSE-MIT"))
# The import crates predate Cargo VCS metadata. Compare their three published
# source files with each architectural subdirectory, excluding generated .a files.
ORIGINS = {
    "anes": ("zrzka/anes-rs", "378ac7461ecac29fde9e10df7b08359d1315a9ad",
             ("LICENSE-APACHE", "LICENSE-MIT")),
    "bitcode_derive": ("SoftbearStudios/bitcode", "f41da053c08178189aaee8c62f4c6e738add6eda",
                       ("LICENSE-MIT",)),
    "device_tree": ("mbr/device_tree-rs", None, ()),
    "r-efi": ("r-efi/r-efi", "7e1b0322d31d625f81a5656096330934f9cd835d", ("AUTHORS",)),
    "vhost": ("rust-vmm/vhost", "a3a6b988cb4c3b8530278e80b44590c59697793b",
              ("LICENSE", "LICENSE-BSD-3-Clause")),
    "winapi-i686-pc-windows-gnu": WIN,
    "winapi-x86_64-pc-windows-gnu": WIN,
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    require(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size < 16 << 20, path.name)
    return path.read_bytes()


def packages(root):
    rows = json.loads(read(root / "runtime.spdx.json"))["packages"]
    gaps = [p["name"] for p in rows if "No separate notice file found." in p.get("comment", "")]
    require(sorted(gaps) == sorted(ORIGINS), "registry notice list changed")
    result = {}
    for p in rows:
        name = p["name"]
        if name in ORIGINS or name == "bitcode":
            require(name not in result and p["checksums"][0]["algorithm"] == "SHA256", name)
            result[name] = dict(version=p["versionInfo"], license=p["licenseDeclared"],
                                archive_sha256=p["checksums"][0]["checksumValue"])
    require(set(result) == set(ORIGINS) | {"bitcode"}, "missing crate")
    return result


def archive(cache, name, row):
    stem = name + "-" + row["version"]
    data = read(cache / (stem + ".crate"))
    require(sha256(data).hexdigest() == row["archive_sha256"], stem)
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as tar:
        files = {m.name[len(stem)+1:]: tar.extractfile(m).read() for m in tar
                 if m.isfile() and m.name.startswith(stem + "/") and not m.name.endswith(".a")}
    pkg = tomllib.loads(files["Cargo.toml"].decode())["package"]
    require((pkg["name"], pkg["version"], pkg["license"].replace("/", " OR ")) ==
            (name, row["version"], row["license"]), stem)
    repo, rev, _ = ORIGINS["bitcode_derive" if name == "bitcode" else name]
    require(pkg["repository"].rstrip("/") == "https://github.com/" + repo, "repository mismatch")
    if rev and not name.startswith("winapi-"):
        require(json.loads(files[".cargo_vcs_info.json"])["git"]["sha1"] == rev, "revision mismatch")
    return files


def build(cache, root=HERE):
    indexed = packages(root)
    excerpts = ["Registry source excerpts. These inputs are not proof of linkage or redistribution rights.\n"]
    report = dict(redistribution="HOLD", unresolved=["device_tree"], packages={}, files={}, upstream={})
    for name, (repo, rev, docs) in ORIGINS.items():
        row = report["packages"][name] = dict(indexed[name], repository=repo, revision=rev, notices=[])
        files = archive(cache, name, row)
        excerpts.append("\n=== " + name + " " + row["version"] + " | " + row["license"] + " ===\n")
        url = f"https://raw.githubusercontent.com/{repo}/{rev}/"
        if name == "device_tree":
            row["gap"] = ("MIT declared. No separate notice or VCS metadata. Repository manifest at "
                          "bed843c6f5904abd3bc397df221925c8252478e6 specifies 1.0.3, not 1.1.0. "
                          "Obtain authoritative license text and attribution for the packaged release.")
            excerpts.append(row["gap"] + "\n" + files["Cargo.toml"].decode())
        if name == "anes":
            excerpts.append(files["README.md"].decode().split("## License", 1)[1].split("\n##", 1)[0].split("\n[actions-", 1)[0])
        if name.startswith("winapi-"):
            for path in ("Cargo.toml", "build.rs", "src/lib.rs"):
                content = files["Cargo.toml.orig" if path == "Cargo.toml" else path]
                report["upstream"][url + name.split("-")[1] + "/" + path] = sha256(content).hexdigest()
            row["scope"] = "Source comparison only. Generated import archives require separate review."
        for line in sorted({line for path, content in files.items() if path.endswith(".rs")
                            for line in content.decode().splitlines() if "copyright" in line.lower()}):
            excerpts.append(line + "\n")
        for doc in docs:
            if name in ("bitcode_derive", "r-efi"):
                source = "bitcode" if name == "bitcode_derive" else name
                data = archive(cache, source, indexed[source])[doc]
                label = source + "-" + indexed[source]["version"] + "/" + doc
                excerpts.append("\n" + label + "\n" + data.decode())
                row["notices"].append(EXCERPTS + "#" + label)
                row["source_archive"] = indexed[source]["archive_sha256"]
            else:
                filename = "notice-" + name.split("-")[0] + "-" + doc + ".txt"
                data = read(root / filename)
                report["files"][filename] = sha256(data).hexdigest()
                row["notices"].append(filename)
            report["upstream"][url + doc] = sha256(data).hexdigest()
    raw = "".join(excerpts).encode()
    report["files"][EXCERPTS] = sha256(raw).hexdigest()
    return {EXCERPTS: raw, REGISTER: (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()}


def verify(root=HERE, *, cache=None, upstream=False):
    raw = read(root / REGISTER)
    require(sha256(raw).hexdigest() == PIN, "notice register mismatch")
    report = json.loads(raw)
    indexed = packages(root)
    for name, row in report["packages"].items():
        require(indexed[name].items() <= row.items(), name)
    require(indexed["bitcode"]["archive_sha256"] == report["packages"]["bitcode_derive"]["source_archive"],
            "parent crate mismatch")
    for filename, digest in report["files"].items():
        require(sha256(read(root / filename)).hexdigest() == digest, filename)
    if cache is not None:
        for filename, data in build(cache, root).items():
            require(read(root / filename) == data, filename)
    if upstream:
        for url, digest in report["upstream"].items():
            with urlopen(url, timeout=20) as response:
                require(response.url == url and sha256(response.read(1 << 20)).hexdigest() == digest, url)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--upstream", action="store_true")
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    if args.rebuild:
        if not args.cache:
            parser.error("--rebuild requires --cache")
        for filename, data in build(args.cache).items():
            (HERE / filename).write_bytes(data)
            print(filename, sha256(data).hexdigest())
    result = verify(cache=args.cache, upstream=args.upstream)
    print("Notice register verified. Redistribution HOLD. Open:", ", ".join(result["unresolved"]))
