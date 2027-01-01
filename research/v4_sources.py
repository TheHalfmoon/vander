"""Verify public source bytes against pinned Git objects, without executing upstream code."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path

from .replay import api, read, HEAD, RUNTIME

ROOT = Path(__file__).resolve().parents[1]
PLACEMENT = "packages/api/internal/orchestrator/placement/"
SOURCES = {
    "e2b-dev/runtime": (RUNTIME, ["LICENSE", PLACEMENT + "memory_compatibility.go",
                                 PLACEMENT + "memory_compatibility_test.go",
                                 "packages/shared/pkg/units/units.go"]),
    "nightona-co/nightona": (HEAD, ["LICENSE", "apps/api/src/sandbox/managers/sandbox.manager.ts"]),
}


def inspect(repo):
    commit, paths = SOURCES[repo]
    tree = api(f"{repo}/git/trees/{commit}?recursive=1")
    if tree["truncated"]:
        raise ValueError("incomplete tree")
    blobs = {e["path"]: e["sha"] for e in tree["tree"] if e["type"] == "blob"}

    def verify(path):
        data = read(f"https://raw.githubusercontent.com/{repo}/{commit}/{path}")
        blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if blob != blobs[path]:
            raise ValueError("Git blob mismatch")
        if path == "LICENSE" and repo == "e2b-dev/runtime":
            if data != (ROOT / "runtime/upstream_LICENSE").read_bytes().replace(b"\r\n", b"\n"):
                raise ValueError("license differs")
        return path, dict(blob=blob, sha256=hashlib.sha256(data).hexdigest())

    with ThreadPoolExecutor(4) as pool:
        files = dict(pool.map(verify, paths))
    notices = sorted(p for p in blobs if Path(p).name.upper().startswith(("LICENSE", "NOTICE"))
                     and any(Path(p).parent in Path(path).parents for path in paths))
    return dict(commit=commit, files=files, license_and_notice_paths=notices)


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        observations = dict(zip(SOURCES, pool.map(inspect, SOURCES)))
    expected = json.loads(Path(__file__).with_name("v4_sources.json").read_text("utf8"))
    if observations != expected:
        raise ValueError("source or attribution changed")
    print("Verified six pinned public source files")
