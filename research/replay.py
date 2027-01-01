"""Read-only public upstream inspection. No checkout, import or test of upstream code."""
import argparse
import concurrent.futures
import hashlib
import io
import zipfile
import json
from pathlib import Path
import re
import time
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DOC = ROOT / "docs/vander"
REGISTER = (DOC/"sources.md").read_text("utf8")
BASE = "01c502bb1f1ff8f2885d0cd490e043736083dca8"
HEAD = "3a0af2b34cf789ce5cb9385ef1d8b17cc65c977c"
RUNTIME = "c775685f83091842c5887ef5a14116efda6a157b"
EMBED = "cce5db33df163c56ef5aff40b4cf79773b0e36c6"
PATTERN = r"\[([^\]]+)\]\(https://github.com/([\w.-]+/[\w.-]+)/blob/([a-f0-9]{40})/([^#)]+)(?:#L(\d+))?\)"
FILE = HERE/"observations.json"
POOL = "psycopg/psycopg/c45ab2a76fcc58387f557c5e1903371439aef448/psycopg_pool/psycopg_pool/pool.py"
WHEEL = "be97c68ac0bf7c9eb95cd9640a5844e0eff3c5151df8805894d8873f30a8cecd"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read(url):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=30) as stream:
                data = stream.read(8_000_001)
                require(0 < len(data) <= 8_000_000, url)
                return data
        except OSError:
            if attempt == 2:
                raise
            time.sleep(1+attempt)


def api(path):
    return json.loads(read("https://api.github.com/repos/"+path))


def ancestry():
    tag = api("daytonaio/daytona/commits/v0.190.0")["sha"]
    comparison = api(f"nightona-co/nightona/compare/{BASE}...{HEAD}")
    return dict(tag=tag, merge_base=comparison["merge_base_commit"]["sha"],
                ahead=comparison["ahead_by"], behind=comparison["behind_by"],
                commits={c["sha"]:c["commit"]["message"].splitlines()[0]
                         for c in comparison["commits"]})


def targets():
    links = {}
    for symbol, repo, sha, path, line in re.findall(PATTERN, REGISTER):
        key = f"{repo}/{sha}/{path}"
        links.setdefault(key, [])
        if line:
            links[key].append((symbol, int(line)))
    for path in tuple(links):
        if RUNTIME in path and path.endswith(("sandbox_resume.go", ".env")):
            links[path.replace(RUNTIME, EMBED)] = []
    for path in ("api-client-java/src/main/java/io/nightona/api/client/api/SandboxApi.java",
                 "api-client-python/nightona_api_client/api/sandbox_api.py",
                 "api-client-ruby/lib/nightona_api_client/api/sandbox_api.rb",
                 "api-client/src/api/sandbox-api.ts"):
        links[f"nightona-co/nightona/{HEAD}/libs/{path}"] = []
    links["firecracker-microvm/firecracker/2877ca690fcb45557ec9322bd5cca36a5883d941/src/firecracker/swagger/firecracker.yaml"] = []
    links[POOL] = []
    return links


def inspect(pair):
    key, symbols = pair
    body = read("https://raw.githubusercontent.com/"+key)
    if key == POOL:
        release = json.loads(read("https://pypi.org/pypi/psycopg-pool/3.3.4/json"))
        url, = [f["url"] for f in release["urls"] if f["digests"]["sha256"]==WHEEL]
        require(url.startswith("https://files.pythonhosted.org/"), "wheel origin")
        wheel = read(url)
        require(hashlib.sha256(wheel).hexdigest()==WHEEL, "wheel digest")
        with zipfile.ZipFile(io.BytesIO(wheel)) as archive:
            require(archive.read("psycopg_pool/pool.py")==body, "pool source parity")
    lines = body.decode("utf8").splitlines()
    result = {"sha256":hashlib.sha256(body).hexdigest(), "bytes":len(body)}
    for symbol, index in symbols:
        require(symbol.lower() in lines[index-1].lower(), (key, index, symbol))
        result["anchor"] = [symbol, index]
    if "/libs/api-client" in key and key.endswith((".py",".rb",".java",".ts")):
        require(re.search(rb"create_?sandbox\s*\(", body, re.I), key)
    if key.endswith("/executor/sandbox.go"):
        require(b"pause is not supported for sandbox type" in body, key)
    if key.endswith("/docker-compose.yaml"):
        require(body.count(b"image: daytonaio/") >= 4, key)
    if key.endswith("/sandbox_resume.go"):
        require((b"a.startSandbox(" if EMBED in key else b"a.startSandboxInternal(") in body, key)
    if key.endswith("/.env") and RUNTIME in key:
        require(EMBED.encode() in body, key)
    return key, result


def collect():
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        files = dict(pool.map(inspect, targets().items()))
    return dict(files=files, ancestry=ancestry())


def verify(report):
    lock = json.loads((ROOT/"supply/components.lock.json").read_text("utf8"))
    contract = json.loads((ROOT/"supply/firecracker/contract.json").read_text("utf8"))
    spec = f'firecracker-microvm/firecracker/{lock["commit"]}/src/firecracker/swagger/firecracker.yaml'
    require(report["files"][spec]["sha256"] == contract["source"] ==
            lock["members"][f'firecracker_spec-{lock["tag"]}.yaml'], "stock API drift")
    for name in ("LICENSE","NOTICE"):
        content = (ROOT/"supply/firecracker"/name).read_bytes().replace(b"\r\n", b"\n")
        require(hashlib.sha256(content).hexdigest()==lock["members"][name], name)
    tree = report["ancestry"]
    require(tree["tag"] == tree["merge_base"] == BASE, "ancestry")
    require((tree["ahead"],tree["behind"]) == (29,0), "range")
    commits = list(tree["commits"])
    selected = re.findall(r"/commit/([a-f0-9]{40})", REGISTER)
    require(len(commits)==29 and commits[-1]==HEAD and len(selected)==10 and
            [c for c in commits if c in selected]==selected, "history")
    require("rename" in tree["commits"][selected[0]], "rename")
    require(set(report["files"])==set(targets()), "path coverage")
    for key, symbols in targets().items():
        entry = report["files"][key]
        require(entry["bytes"]>0 and re.fullmatch("[a-f0-9]{64}",entry["sha256"]),key)
        if symbols:
            require(list(symbols[0])==entry["anchor"], key)
    print(len(report["files"]), "files,", len(commits), "commits")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    saved = json.loads(FILE.read_text("utf8"))
    verify(saved)
    if args.live:
        current = collect()
        verify(current)
        require(current == saved, "upstream drift")
