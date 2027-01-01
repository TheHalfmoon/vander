"""Fail a single disposable copy for each gate, then retest the checkout."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
if not __debug__:
    raise RuntimeError("Assertions required")
assets = Path(os.environ["VANDER_CELL_ASSETS"]).resolve(strict=True)
env = dict(os.environ, VANDER_CELL_ASSETS=str(assets), GOPROXY="off", GOTOOLCHAIN="local")


def check(root, name, broken):
    target = "Test"+name
    run = subprocess.run(["go","test","-v","-count=1","./runtime","-run","^"+target+"$"],
                         cwd=root, env=env, text=True, capture_output=True, timeout=145)
    log = run.stdout + run.stderr
    print(log if not broken else target+" mutation "+str(run.returncode), flush=True)
    assert ("=== RUN   "+target) in log and "SKIP" not in log
    if broken:
        assert run.returncode and "--- FAIL: "+target in log and ("AssertionError" in log or "APIError: HTTP 404 NOT_FOUND" in log), log
    else:
        assert not run.returncode and "--- PASS: "+target in log


with tempfile.TemporaryDirectory() as tmp:
    copy = Path(tmp)
    for folder in ("control","runtime","docs","supply","clients","lab","runner","distribution"):
        shutil.copytree(ROOT/folder,copy/folder)
    shutil.copyfile(ROOT/"go.mod",copy/"go.mod")
    for name, source, replacement in [
        ("Sleep", "if not j and self.auto_wake", "if not j and False"),
        ("ForkGC", "INSERT INTO files SELECT ?,path,content FROM files WHERE box=?",
         "INSERT INTO files SELECT ?,path,content FROM files WHERE box=? AND 0")]:
        path = copy/"control/microvm.py"
        code = path.read_text()
        assert code.count(source) == 1
        path.write_text(code.replace(source,replacement))
        check(copy,name,True)
        path.write_text(code)
        check(ROOT,name,False)
