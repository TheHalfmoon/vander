"""Offline framing checks plus an explicit, opt-in trusted WSL guest round trip."""
import json
import os
import subprocess
import sys
import unittest


@unittest.skipUnless(sys.platform == "linux", "Linux sidecar")
class Protocol(unittest.TestCase):
    def test_commands(self):
        from .cell import parse
        for action in ("boot", "run", "pause", "resume", "sample", "stop"):
            self.assertEqual(parse(json.dumps(dict(action=action)).encode()+b"\n"), (action, None))
        self.assertEqual(parse(b'{"action":"run","data":[1,-2]}\n'), ("run", [1, -2]))

    def test_reject(self):
        from .cell import parse
        for bad in (b'{}\n', b'{"action":"run","action":"boot"}\n', b'{"action":"shell"}\n',
                    b'{"action":"run","data":[true]}\n', b'{"action":"run","data":[1000001]}\n',
                    b'{"action":"sample","data":[0]}\n', b'{"action":"boot","file":"x"}\n',
                    b'{"action":"boot"}', b" "*8192 + b"\n"):
            with self.assertRaises(ValueError):
                parse(bad)

    def test_tty_validation(self):
        from .cell import parse, ProtocolError
        for data in (None, [], {}, {"open": 1}, {"open": False}, {"open": True, "input": "sum"},
                     {"input": "sum\n"}, {"input": "sh"}, {"input": ["count"]},
                     {"rows": 0, "cols": 80}, {"rows": 1, "cols": 501}, {"rows": True, "cols": 1},
                     {"rows": 1.0, "cols": 1}, {"rows": 2}, {"rows": 1, "cols": 2, "path": "/"}):
            with self.subTest(data=data), self.assertRaises(ProtocolError):
                parse(json.dumps(dict(action="tty", data=data)).encode() + b"\n")


@unittest.skipUnless(sys.platform == "linux" and os.environ.get("VANDER_CELL_ASSETS"),
                     "set VANDER_CELL_ASSETS to run the trusted KVM round trip")
class Guest(unittest.TestCase):
    def test_terminal_restore_and_reopen(self):
        commands = [("boot", None), ("run", [9]), ("tty", {"open": True}),
                    ("tty", {"input": "sum"}), ("pause", None), ("resume", None),
                    ("tty", {"rows": 37, "cols": 103}), ("tty", {"input": "count"}),
                    ("tty", {"input": "quit"}), ("tty", {"open": True}),
                    ("tty", {"rows": 500, "cols": 1}), ("tty", {"input": "quit"}),
                    ("run", None), ("stop", None)]
        replies = self.round_trip([dict(action=a, data=d) for a, d in commands])
        self.assertEqual(replies[1]["result"], replies[-2]["result"])
        self.assertEqual(replies[1]["result"]["sum"], 9)
        outputs = []
        for (action, _), reply in zip(commands, replies, strict=True):
            if action == "tty":
                self.assertIn("vsock", reply["timing_us"])
                self.assertGreater(reply["pids"], 0)
                outputs.append(reply["result"])
        self.assertEqual(outputs, ["tty ready\n", "21\n", "size 37x103\n", "3\n", "bye\n",
                                   "tty ready\n", "size 500x1\n", "bye\n"])

    def test_restore(self):
        commands = [dict(action=a) for a in
                    ("boot", "run", "pause", "sample", "resume", "run", "pause", "resume", "run", "stop")]
        commands[1]["data"] = [3, 6, -7]
        lines = self.round_trip(commands)
        for i, reply in enumerate(lines):
            self.assertEqual(reply["snapshot_bytes"] > 0, i in (2, 3, 6))
            self.assertEqual(reply["pids"] == 0, i in (2, 3, 6, 9))
        for i in (1, 5, 8):
            self.assertEqual(lines[i]["result"], dict(sum=2, count=3, min=-7, max=6, sequence=1))

    def round_trip(self, commands):
        result = subprocess.run(["systemd-run", "--user", "--scope", "-p", "Delegate=yes",
                                 "-p", "RuntimeMaxSec=60s", "-p", "TimeoutStopSec=2s",
                                 "python3", "-B", "-m", "lab.cell", os.environ["VANDER_CELL_ASSETS"]],
                                input="".join(json.dumps(c)+"\n" for c in commands),
                                text=True, capture_output=True, timeout=65)
        self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
        lines = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(len(lines), len(commands))
        for i, reply in enumerate(lines):
            self.assertTrue(reply["ok"])
            self.assertGreater(reply["peak_bytes"], 0)
            if i:
                self.assertGreaterEqual(reply["cpu_us"], lines[i-1]["cpu_us"])
                self.assertGreater(reply["elapsed_us"], lines[i-1]["elapsed_us"])
        return lines


if __name__ == "__main__":
    unittest.main()
