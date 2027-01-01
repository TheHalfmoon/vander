"""Offline maintainer inventory. Rebuild in the reviewed Ubuntu builder and review the diff."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tarfile
import tempfile
import tomllib

from lab.initrd import build
from . import dev_assets as kernel, dev_modules as modules
from .origin import LOCK, verify

ROOT = Path(__file__).resolve().parents[1]
UBUNTU = "https://archive.ubuntu.com/ubuntu/pool/main/"
MICRO = "0fa811772ef02d99604c580b8ef4c21072792759"
SOURCES = {
    "source.tar.gz": ("https://codeload.github.com/firecracker-microvm/firecracker/tar.gz/" + LOCK["commit"],
                      "9249284efda97c9c2bb2b67e0844227df8664ae86894fedf66c8157c1b1c57f9"),
    "micro.tar.gz": ("https://codeload.github.com/firecracker-microvm/micro-http/tar.gz/" + MICRO,
                     "273916c94c03ed3ab3c632127c47f2ef2b4c8c25dd32defafa5ddde09b62f7b1"),
    "sec.tar.gz": ("https://codeload.github.com/seccomp/libseccomp/tar.gz/refs/tags/v2.6.2",
                   "4e3dfa94dfc4c2aa21e5e707e5bfebc87063f2461b1d22f84e9d1ed507db7e4b"),
    "linux.dsc": (UBUNTU + "l/linux/linux_7.0.0-56.56.dsc",
                  "26b1579f0c6a7f721c1f46314701295d0a5c5b03d41d88856788f35b958460ea"),
    "linux-signed.dsc": (UBUNTU + "l/linux-signed/linux-signed_7.0.0-56.56.dsc",
                         "969204fd8001b3667f1bd55c632b527b59834e8504a6b68de48f5b12c7ec3ce0"),
}
GCC = "/usr/lib/gcc/x86_64-linux-gnu/15/"
LIBC = "/usr/lib/x86_64-linux-gnu/"
TOOLS = {
    "libc6-dev": ("g/glibc", "2.43-2ubuntu2.9", "LGPL-2.1-or-later",
                  "369a136f17d4a6962249a46f6088ef0d9efa9b7f5af495e613aa412d70378aac",
                  [LIBC + f for f in "libc.a crt1.o crti.o crtn.o libc_nonshared.a".split()]),
    "libgcc-15-dev": ("g/gcc-15", "15.2.0-16ubuntu1", "GPL-3.0-or-later WITH GCC-exception-3.1",
                      "32fa5bde1891f46fd4f422e466c863fb78e834b634e1aa08211c8eea68870af5",
                      [GCC + f for f in "crtbeginT.o crtend.o libgcc.a libgcc_eh.a".split()]),
    "gcc-15-x86-64-linux-gnu": ("g/gcc-15", "15.2.0-16ubuntu1", "GPL-3.0-or-later",
                                "df0e5375c9e981b18e396c2e9ec1e359f226576a9b94a311bf07603f3ca6023a",
                                ["/usr/bin/gcc", "/usr/libexec/gcc/x86_64-linux-gnu/15/collect2"]),
    "cpp-15-x86-64-linux-gnu": ("g/gcc-15", "15.2.0-16ubuntu1", "GPL-3.0-or-later",
                                "1649aa71c45b047feda5b9ca303c94799bdba5befa5c9de9735cbfc59c3ef93f",
                                ["/usr/libexec/gcc/x86_64-linux-gnu/15/cc1"]),
    "binutils-x86-64-linux-gnu": ("b/binutils", "2.46-3ubuntu2.2", "GPL-3.0-or-later",
                                  "3ad7cef2e712a96b91d57995c7e81d05c95a30022f490bd5db499ea409cdd5da",
                                  ["/usr/bin/as", "/usr/bin/ld"]),
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked(path, expected):
    if digest(path) != expected:
        raise ValueError(path)
    return path


class Inventory:
    def __init__(self):
        self.packages = []
        self.links = []
        self.notices = {}

    def link(self, source, kind, target):
        self.links.append(dict(spdxElementId=source, relationshipType=kind, relatedSpdxElement=target))

    def package(self, name, version, license, url, pin=None, comment=""):
        key = "SPDXRef-P" + str(len(self.packages))
        item = dict(name=name, SPDXID=key, versionInfo=version, downloadLocation=url, filesAnalyzed=False,
                    licenseDeclared=license, licenseConcluded="NOASSERTION", copyrightText="NOASSERTION")
        if pin:
            item["checksums"] = [dict(algorithm="SHA256", checksumValue=pin)]
        if comment:
            item["comment"] = comment
        self.packages.append(item)
        return key

    def file(self, name, digest, parent=None):
        key = self.package(name, digest, "NOASSERTION", "NOASSERTION", digest, "Content-addressed artifact")
        if parent:
            self.link(key, "GENERATED_FROM", parent)
        return key

    def notice(self, name, data):
        self.notices.setdefault(data.decode("utf8").replace("\r\n", "\n"), []).append(name)

    def cargo(self, cache):
        with tarfile.open(cache / "source.tar.gz") as tar:
            data = tar.extractfile("firecracker-" + LOCK["commit"] + "/Cargo.lock").read()
        self.file("upstream/Cargo.lock", hashlib.sha256(data).hexdigest(), self.source)
        packages = tomllib.loads(data.decode())["package"]
        ids = {}
        for row in packages:
            name, version = row["name"], row["version"]
            if "checksum" in row:
                stem = name + "-" + version
                url = f"https://static.crates.io/crates/{name}/{stem}.crate"
                pin = row["checksum"]
                with tarfile.open(checked(cache / (stem + ".crate"), pin)) as tar:
                    pkg = tomllib.loads(tar.extractfile(stem + "/Cargo.toml").read().decode())["package"]
                    if (pkg["name"], pkg["version"]) != (name, version):
                        raise ValueError(stem)
                    license = pkg["license"].replace("/", " OR ")
                    names = []
                    for f in tar:
                        if f.isfile() and re.match("license|licence|notice|copyright|copying|unlicense",
                                                   Path(f.name).name, re.I):
                            self.notice(f.name, tar.extractfile(f).read())
                            names.append(f.name)
                comment = "Cargo.lock source. " + ("See notices.txt." if names else "No separate notice file found.")
            elif "source" in row:
                if row["source"] != "git+https://github.com/firecracker-microvm/micro-http#" + MICRO:
                    raise ValueError(name)
                url, pin = SOURCES["micro.tar.gz"]
                license, comment = "Apache-2.0", "Cargo.lock git revision " + MICRO
            else:
                url, pin = SOURCES["source.tar.gz"]
                license, comment = "Apache-2.0", "Workspace member. Checksum covers full source tree archive."
            key = self.package(name, version, license, url, pin, comment)
            ids[name + " " + version] = key
            if "source" not in row:
                self.link(self.source, "CONTAINS", key)
        for row in packages:
            for dep in row.get("dependencies", []):
                target, = [key for spec, key in ids.items() if spec == dep or spec.split()[0] == dep]
                self.link(ids[row["name"] + " " + row["version"]], "DEPENDS_ON", target)

    def generate(self, cache, assets, out, publication):
        from .ubuntu_archive import verify as verify_publication
        evidence = verify_publication(publication, cache)
        if evidence != json.loads((ROOT / "supply/ubuntu-proof.json").read_bytes()):
            raise ValueError("Ubuntu publication drift")
        for filename, (_, pin) in SOURCES.items():
            checked(cache / filename, pin)
        verify((cache / "fc.tgz").read_bytes())
        self.source = self.package("firecracker-source", LOCK["commit"], "Apache-2.0", *SOURCES["source.tar.gz"])
        self.cargo(cache)
        release = self.package("firecracker-release", LOCK["tag"], LOCK["license"], LOCK["archive"],
                               LOCK["sha256"], "Upstream publication. Independent rebuild pending.")
        self.link(release, "GENERATED_FROM", self.source)
        for name, pin in LOCK["members"].items():
            self.link(release, "CONTAINS", self.file("release/" + name, pin))
        for tool in ("firecracker", "jailer"):
            self.file("assets/" + tool, LOCK["members"][tool + "-" + LOCK["tag"] + "-x86_64"], release)
        sec = self.package("libseccomp", "2.6.2", "LGPL-2.1-only", *SOURCES["sec.tar.gz"])
        self.link(sec, "BUILD_DEPENDENCY_OF", release)
        rust = self.package("Rust", "1.100.1", "Apache-2.0 OR MIT",
                            "https://static.rust-lang.org/dist/channel-rust-1.100.1.toml",
                            comment="Declared toolchain in tools/devctr/Dockerfile.")
        self.link(rust, "BUILD_TOOL_OF", release)
        musl = self.package("musl", "NOASSERTION", "MIT", "https://musl.libc.org/",
                            comment="x86_64-unknown-linux-musl. Exact release build revision unverified.")
        self.link(release, "DEPENDS_ON", musl)
        with tarfile.open(cache / "sec.tar.gz") as tar:
            self.notice("libseccomp-2.6.2/LICENSE", tar.extractfile("libseccomp-2.6.2/LICENSE").read())
        with tarfile.open(cache / "micro.tar.gz") as tar:
            self.notice("micro_http/LICENSE", tar.extractfile("micro-http-" + MICRO + "/LICENSE").read())
        linux = {}
        for source, package, pin in (("linux", modules.PACKAGE, modules.PIN),
                                     ("linux-signed", kernel.PACKAGE, kernel.PIN)):
            dsc = source + ".dsc"
            src = self.package(source, kernel.VERSION, "GPL-2.0-only", *SOURCES[dsc])
            url = UBUNTU + f"l/{source}/"
            for digest_, filename in re.findall(r"^ ([a-f0-9]{64}) \d+ (\S+)$",
                                                (cache / dsc).read_text(), re.M):
                checked(cache / filename, digest_)
                member = self.package(filename, kernel.VERSION, "GPL-2.0-only", url + filename, digest_)
                self.link(src, "CONTAINS", member)
            deb = self.package(package, kernel.VERSION, "GPL-2.0-only",
                               url + package + "_" + kernel.VERSION + "_amd64.deb", pin)
            self.link(deb, "GENERATED_FROM", src)
            linux[source] = src
            if source == "linux":
                for name, digest_ in modules.PINS.items():
                    self.file("assets/modules/" + name, digest_, deb)
            else:
                self.file("assets/vmlinux", kernel.ELF_PIN, deb)
        self.link(linux["linux-signed"], "DEPENDS_ON", linux["linux"])
        with tarfile.open(cache / ("linux-signed_" + kernel.VERSION + ".tar.xz")) as tar:
            self.notice("linux-signed/debian/copyright", tar.extractfile("linux-signed/debian/copyright").read())
        for license in ["GPL-2", "GPL-3", "LGPL-2.1", "LGPL-3"]:
            self.notice(license, (Path("/usr/share/common-licenses") / license).read_bytes())
        for name, (path, version, license, pin, files) in TOOLS.items():
            package = self.package(name, version, license, UBUNTU + f"{path}/{name}_{version}_amd64.deb", pin,
                                   "Ubuntu build input. See notices for package exceptions and individual terms.")
            self.notice(name + "/copyright", (Path("/usr/share/doc") / name / "copyright").read_bytes())
            for file in files:
                self.file("builder" + file, digest(Path(file)), package)
        notices = out / "notices.txt"
        with notices.open("w", encoding="utf8", newline="\n") as stream:
            for body, files in self.notices.items():
                stream.write("\n".join(files) + "\n" + "=" * 72 + "\n" + body + "\n\n")
        self.file("supply/notices.txt", digest(notices))
        for file in ["supply/components.lock.json", "supply/firecracker/LICENSE", "supply/firecracker/NOTICE",
                     "supply/firecracker/THIRD-PARTY", "supply/firecracker/contract.json", "lab/kernel.json",
                     "lab/initrd.py", "lab/guest.c", "supply/dev_assets.py", "supply/dev_modules.py"]:
            self.file(file, digest(ROOT / file))
        files = {pkg["name"]: pkg["SPDXID"] for pkg in self.packages
                 if pkg.get("comment") == "Content-addressed artifact"}
        self.link(files["supply/components.lock.json"], "METAFILE_OF", release)
        self.link(files["lab/kernel.json"], "METAFILE_OF", files["assets/vmlinux"])
        for name in ("LICENSE", "NOTICE", "THIRD-PARTY"):
            self.link(files["supply/firecracker/" + name], "COPY_OF", files["release/" + name])
        spec = "release/firecracker_spec-" + LOCK["tag"] + ".yaml"
        self.link(files["supply/firecracker/contract.json"], "GENERATED_FROM", files[spec])
        for name in ("assets/vmlinux", "assets/firecracker", "assets/jailer"):
            self.link("SPDXRef-DOCUMENT", "DESCRIBES", files[name])
            self.link(files["supply/dev_assets.py"], "BUILD_TOOL_OF", files[name])
        for name in modules.PINS:
            self.link(files["supply/dev_modules.py"], "BUILD_TOOL_OF", files["assets/modules/" + name])
        self.link(files["supply/notices.txt"], "DOCUMENTATION_OF", release)
        with tempfile.TemporaryDirectory() as tmp:
            for profile in ("plain", "vsock", "workload"):
                image = Path(tmp) / profile
                paths = modules.module_files(assets / "modules") if profile != "plain" else None
                build(image, modules=paths, workload=profile == "workload")
                guest = self.file("initrd/" + profile, digest(image), files["lab/guest.c"])
                self.link("SPDXRef-DOCUMENT", "DESCRIBES", guest)
                self.link(files["supply/notices.txt"], "DOCUMENTATION_OF", guest)
                self.link(files["lab/initrd.py"], "BUILD_TOOL_OF", guest)
                for name, artifact in files.items():
                    if name.startswith("builder/"):
                        # Static archives are build inputs. Individual linked members are unverified.
                        kind = "BUILD_DEPENDENCY_OF" if name.endswith((".a", ".o")) else "BUILD_TOOL_OF"
                        self.link(artifact, kind, guest)
                for module in paths or ():
                    self.link(guest, "CONTAINS", files["assets/modules/" + module.name])
        document = dict(spdxVersion="SPDX-2.3", dataLicense="CC0-1.0", SPDXID="SPDXRef-DOCUMENT",
                        name="Vander x86_64 development runtime",
                        creationInfo=dict(created="2027-01-01T00:00:00Z", creators=["Tool: Vander-inventory-1"]),
                        comment="Source closure includes workspace and dev dependencies. Exact linked subset unverified.",
                        packages=self.packages, relationships=self.links)
        self.link("SPDXRef-DOCUMENT", "DESCRIBES", release)
        document["documentNamespace"] = "https://spdx.org/spdxdocs/vander-" + hashlib.sha256(
            json.dumps(document, sort_keys=True).encode()).hexdigest()
        (out / "runtime.spdx.json").write_text(json.dumps(document, indent=2) + "\n", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["cache", "assets", "output", "publication"]:
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    Inventory().generate(args.cache, args.assets, args.output, args.publication)
