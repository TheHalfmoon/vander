"""Maintainer-only import from the reviewed release. Requires PyYAML."""
import io
import json
from pathlib import Path
import tarfile
from urllib.request import urlopen

import yaml

from .origin import LOCK, verify


def import_contract(data):
    verify(data)
    prefix = "release-" + LOCK["tag"] + "-x86_64/"
    folder = Path(__file__).parent / "firecracker"
    folder.mkdir(exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for name in ("LICENSE", "NOTICE"):
            (folder / name).write_bytes(archive.extractfile(prefix + name).read())
        name = "firecracker_spec-" + LOCK["tag"] + ".yaml"
        spec = yaml.safe_load(archive.extractfile(prefix + name))
    routes = {}
    for route in ("/", "/actions", "/boot-source", "/machine-config", "/drives/{drive_id}",
                  "/vm", "/vsock", "/snapshot/create", "/snapshot/load"):
        for method, operation in spec["paths"][route].items():
            if method not in ("put", "patch", "get"):
                continue
            routes[method.upper() + " " + route] = {
                "success": [int(s) for s in operation["responses"] if str(s).startswith("2")],
                "body": next((p["schema"] for p in operation.get("parameters", [])
                              if p.get("in") == "body"), None)}
    contract = {"modified": "Vander subset of Firecracker Swagger, see README.md",
                "source": LOCK["members"][name], "routes": routes,
                "definitions": spec["definitions"]}
    (folder / "contract.json").write_text(
        json.dumps(contract, indent=2, sort_keys=True) + "\n", encoding="utf8", newline="\n")


if __name__ == "__main__":
    with urlopen(LOCK["archive"], timeout=30) as response:
        import_contract(response.read(LOCK["size"] + 1))
