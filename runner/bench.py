"""Run from the checkout root with python3 -B -m runner.bench."""
import json
import platform
from .worker import run


def main():
    samples = []
    for _ in range(100):
        frames = []
        result = run(["python", "hello.py"], {"hello.py": "print('ok')"}, 2,
                     lambda *line: frames.append(line))
        if result["exit_code"] or frames != [("stdout", "ok\n")]:
            raise RuntimeError("Quickstart failed")
        samples.append(result)
    summary = {}
    for metric in ("cpu_us", "wall_us", "peak_kib"):
        values = sorted(row[metric] for row in samples)
        summary[metric] = {f"p{p}": values[p-1] for p in (50, 95, 99)}
    print(json.dumps(dict(profile="trusted-linux-quickstart", kernel=platform.release(),
                          summary=summary, samples=samples)))


if __name__ == "__main__":
    main()
