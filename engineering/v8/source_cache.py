"""Verify a private provenance cache. --fetch fills missing objects only, never executes them."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from supply.inventory import LOCK, SOURCES, digest
from supply.origin import verify


def ensure(ok, label):
    if not ok:
        raise ValueError(label)


def obtain(path, expected, limit, reader=None):
    if reader is not None and not path.exists():
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp)/"input"
            size = 0
            with reader() as source, staged.open("xb") as out:
                while chunk := source.read(1<<18):
                    size += len(chunk)
                    ensure(size<=limit,path.name+" too large")
                    out.write(chunk)
            ensure(digest(staged)==expected,path.name+" digest")
            os.link(staged,path)
    ensure(not path.is_symlink() and path.is_file() and path.stat().st_size<=limit
           and digest(path)==expected,path.name+" missing or changed")


def populate(cache,fetch):
    if fetch:
        cache.mkdir(mode=0o700,exist_ok=True)
    ensure(not cache.is_symlink() and cache.is_dir() and cache.stat().st_uid==os.getuid()
           and not cache.stat().st_mode & 0o022,"use a private cache")
    def pull(name,url,pin,limit=32<<20):
        ensure(Path(name).name==name and name not in ("",".",".."),"filename")
        def read():
            response = urlopen(url,timeout=60)
            if not response.geturl().startswith("https://"):
                response.close()
                raise ValueError("insecure redirect")
            return response
        obtain(cache/name,pin,limit,read if fetch else None)

    proof = json.loads((ROOT/"supply/ubuntu-proof.json").read_bytes())
    snapshot = proof["snapshot"].split("/dists/")[0]+"/pool/main/"
    for name,(url,pin) in SOURCES.items():
        pull(name,url.replace("https://archive.ubuntu.com/ubuntu/pool/main/",snapshot),pin)
    for source,record in proof["packages"].items():
        ensure(record["descriptor"]==SOURCES[source+".dsc"][1],"descriptor drift")
        for name,(pin,size) in record["members"].items():
            pull(name,snapshot+"l/"+source+"/"+name,pin,size)
    pull("fc.tgz",LOCK["archive"],LOCK["sha256"],LOCK["size"])
    verify((cache/"fc.tgz").read_bytes())
    packages = json.loads((ROOT/"supply/runtime.spdx.json").read_bytes())["packages"]
    lock, = [p for p in packages if p["name"]=="upstream/Cargo.lock"]
    with tarfile.open(cache/"source.tar.gz") as archive:
        member = archive.getmember("firecracker-"+LOCK["commit"]+"/Cargo.lock")
        ensure(member.isfile() and member.size < 1<<20,"lock format")
        data = archive.extractfile(member).read()
        expected = lock["checksums"][0]["checksumValue"]
        ensure(hashlib.sha256(data).hexdigest()==expected,"source lock drift")
        obtain(cache/"Cargo.lock",expected,1<<20,(lambda:io.BytesIO(data)) if fetch else None)
    crates = set()
    for package in packages:
        url = package["downloadLocation"]
        if url.startswith("https://static.crates.io/crates/"):
            name = package["name"]+"-"+package["versionInfo"]+".crate"
            ensure(name not in crates and url.endswith("/"+name),"registry name")
            crates.add(name)
            check, = package["checksums"]
            ensure(check["algorithm"]=="SHA256","registry hash")
            pull(name,url,check["checksumValue"])
    ensure(len(crates)==197,"registry count")
    print("Verified 197 crates, Cargo.lock, Firecracker release, five source inputs and Ubuntu source members")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache",type=Path)
    parser.add_argument("--fetch",action="store_true")
    parser.add_argument("--publication",type=Path,help="Also authenticate a staged signed Ubuntu index")
    args=parser.parse_args()
    populate(args.cache,args.fetch)
    if args.publication:
        from supply import ubuntu_archive
        proof=ubuntu_archive.verify(args.publication,args.cache,False)
        ensure(proof==json.loads((ROOT/"supply/ubuntu-proof.json").read_bytes()),"publication drift")
        print("Signed Ubuntu publication matches")
