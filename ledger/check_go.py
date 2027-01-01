"""W05 mutation on an isolated copy, followed by uncached clean acceptance."""
from pathlib import Path
import shutil
import subprocess
import tempfile


def run(root, broken):
    packages = ["./control"] if broken else ["./control", "./ledger"]
    pattern = "^TestCapCaller$" if broken else "^TestCap(Caller)?$"
    result = subprocess.run(["go", "test", "-tags", "pg18", *packages, "-count=1", "-run", pattern, "-v"],
                            cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    output = result.stdout
    if any(term in output for term in ("SKIP", "cached", "no tests")):
        raise RuntimeError(output)
    if broken:
        # Both transactions approach the shared ceiling. Removing the Go admission
        # check must still hit the independent SQL budget invariant.
        if not result.returncode or "--- FAIL: TestCapCaller " not in output or "23514" not in output:
            raise RuntimeError(output)
        print("overspend mutant rejected by PostgreSQL constraint", flush=True)
    elif (result.returncode or output.count("=== RUN   TestCap\n") != 2 or
          output.count("--- PASS: TestCap (") != 2 or "=== RUN   TestCapCaller\n" not in output or
          "--- PASS: TestCapCaller (" not in output):
        raise RuntimeError(output)
    else:
        print(output, end="")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        for name in ("control", "ledger", "docs", "runner"):
            shutil.copytree(root/name, tmp/name)
        shutil.copyfile(root/"go.mod", tmp/"go.mod")
        sql = tmp/"ledger/reserve.sql"
        old = "bool_or(cap-held-spent<$4)"
        source = sql.read_text()
        if source.count(old) != 1:
            raise RuntimeError("mutation anchor changed")
        sql.write_text(source.replace(old, "false"))
        run(tmp, True)
    run(root, False)
