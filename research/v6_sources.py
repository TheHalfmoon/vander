"""Run python -B -m research.v6_sources to verify public source pins without execution."""
import hashlib
import json
from pathlib import Path
from .replay import read, require


def main():
    entries = json.loads(Path(__file__).with_suffix('.json').read_bytes())
    require(len({(e['source'], e['path']) for e in entries}) == len(entries) == 6, 'coverage')
    for e in entries:
        data = read(f"https://raw.githubusercontent.com/{e['source']}/{e['commit']}/{e['path']}")
        header = ('blob %d' % len(data)).encode() + bytes(1)
        require(hashlib.sha1(header + data).hexdigest() == e['blob'], e['path'])
        require(hashlib.sha256(data).hexdigest() == e['sha256'], e['path'])
        print(e['blob'], e['path'])


if __name__ == '__main__':
    main()
