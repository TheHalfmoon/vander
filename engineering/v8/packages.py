"""Rebuild both development packages from trusted Git history without host caches."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUILDS = {
    "previous": ("c9cef953fa89ab17ff006e4e5c3997290300ecc6",
                 "11d8927b43a4bf0458418c4dd14a37fc7861cd1e8fefbdaeb44bdd0f626f90e1"),
    "current": ("7db6af1fe26b0b11e0eb29470db7a1c1b9ca90e3",
                "795ba647e2fb9b8ad3c7ae7c2a6f0ff2cb44d2535e8dc6b3294ccf0024e44bfa"),
}
BUILD = """
from pathlib import Path
import sys
sys.path.insert(0, str(Path.cwd()))
from distribution import manage as m
files = {k:(m.ROOT/k).read_bytes() for k in m.ALLOWED if (m.ROOT/k).is_file()}
m.bundle(files, Path(sys.argv[1]))
"""


def check(out):
    inventory = {}
    for label, (revision, digest) in BUILDS.items():
        subprocess.run(["git","merge-base","--is-ancestor",revision,"HEAD"],cwd=ROOT,check=True)
        with tempfile.TemporaryDirectory(dir=out) as temp:
            archive = Path(temp)/"source.tar"
            src = Path(temp)/"src"
            src.mkdir()
            subprocess.run(["git","archive","--format=tar","-o",str(archive),revision],cwd=ROOT,check=True)
            with tarfile.open(archive) as source:
                source.extractall(src,filter="data")
            package = Path(temp)/(label+".zip")
            subprocess.run([sys.executable,"-IB","-c",BUILD,str(package)],cwd=src,check=True)
            if sha256(package.read_bytes()).hexdigest() != digest:
                raise ValueError(label+" digest mismatch")
            with ZipFile(package) as z:
                members = {name:sha256(z.read(name)).hexdigest() for name in z.namelist()}
                if len(members) != len(z.namelist()):
                    raise ValueError("duplicate member")
            if label == "current":
                sys.path.insert(0,str(ROOT))
                from distribution import manage
                actual = {k:sha256(v).hexdigest() for k,v in manage.tracked().items()}
                if members != actual:
                    raise ValueError("current index has drifted from the reviewed package")
            inventory[label] = dict(revision=revision, sha256=digest, members=members)
            print(label, len(members), digest)
            with (out/package.name).open("xb") as dest:
                dest.write(package.read_bytes())
    return (json.dumps(inventory,sort_keys=True,indent=2)+"\n").encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export",type=Path,help="New private output directory")
    parser.add_argument("--record",action="store_true",help="Write the first inventory once")
    args = parser.parse_args()
    if args.export:
        args.export.mkdir(mode=0o700)
        result = check(args.export.resolve())
    else:
        with tempfile.TemporaryDirectory() as tmp:
            result = check(Path(tmp))
    path = HERE/"packages.json"
    if args.record:
        with path.open("xb") as f:
            f.write(result)
    if path.read_bytes() != result:
        raise ValueError("package inventory mismatch")
