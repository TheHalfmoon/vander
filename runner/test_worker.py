import hashlib
import json
import os
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

from .worker import run


@unittest.skipUnless(sys.platform == "linux" and os.geteuid() != 0, "Unprivileged Linux required")
class Workloads(unittest.TestCase):
    def invoke(self, cmd, files=None, code=0):
        lines = []
        result = run(cmd, files or {}, 2, lambda *line: lines.append(line))
        self.assertEqual(result["exit_code"], code)
        for key in ("wall_us", "cpu_us", "peak_kib"):
            self.assertIsInstance(result[key], int)
            # Fast coreutils tasks may finish below the kernel's sampling resolution.
            if key == "wall_us" or cmd[0] == "python":
                self.assertGreater(result[key], 0)
            else:
                self.assertGreaterEqual(result[key], 0)
        return lines

    def test_workloads(self):
        self.assertEqual(self.invoke(["python", "hello.py"], {"hello.py": "print('ok')"}),
                         [("stdout", "ok\n")])
        self.assertEqual(self.invoke(["pwd"]), [("stdout", "/workspace\n")])
        self.assertEqual(self.invoke(["echo", "-n", "hi"]), [("stdout", "-n hi\n")])
        files = {"x": "abc\ndef", "json.py": "raise Exception()"}
        self.assertEqual(self.invoke(["cat", "x"], files), [("stdout", "abc\n"), ("stdout", "def")])
        self.assertEqual(self.invoke(["wc", "x"], files)[0][1].split(), ["1", "2", "7", "x"])
        digest = hashlib.sha256(files["x"].encode()).hexdigest()
        self.assertEqual(self.invoke(["sha256sum", "x"], files), [("stdout", digest + "  x\n")])
        self.assertEqual(self.invoke(["json-summary", "x"], files, 65)[0][0], "stderr")
        files["x"] = "[5,1,-2]"
        self.assertEqual(json.loads(self.invoke(["json-summary", "x"], files)[0][1]),
                         dict(count=3, min=-2, max=5, sum=4))

    def test_refusals(self):
        for cmd, files in [(["python", "hello.py"], {"hello.py": "print('ok')\npass"}),
                           (["cat", "../x"], {"../x": "x"}), (["sh"], {}),
                           (["wc", "--help"], {"--help": ""})]:
            with self.assertRaises(ValueError):
                self.invoke(cmd, files)

    def test_deadline(self):
        start = time.monotonic()
        result = run(["wait"], {}, .1, print)
        self.assertEqual(result["exit_code"], 124)
        self.assertLess(time.monotonic() - start, 1.5)

    def test_cancel(self):
        start = time.monotonic()
        with self.assertRaisesRegex(RuntimeError, "Lease cancelled"):
            run(["wait"], {}, 5, print, cancelled=lambda: time.monotonic() - start > .12)
        self.assertLess(time.monotonic() - start, 1.5)

    def test_live(self):
        frames = []
        run(["stream-demo"], {}, 2, lambda *line: frames.append((line, time.monotonic())))
        self.assertEqual([x for x, _ in frames], [("stdout", "first\n"), ("stderr", "second\n"),
                                                ("stdout", "last\n")])
        self.assertGreater(frames[-1][1] - frames[0][1], .12)

    def test_concurrent(self):
        with ThreadPoolExecutor(4) as pool:
            jobs = [pool.submit(self.invoke, ["cat", "x"], {"x": str(i)}) for i in range(8)]
            for i, job in enumerate(jobs):
                self.assertEqual(job.result(), [("stdout", str(i))])

    def test_terminal(self):
        frames = []
        def answer():
            self.assertEqual(frames[-1], ("stdout", "choose sum, count or quit\n"))
            return {2:"count", 4:"sum", 6:"quit"}[len(frames)]
        result = run(["pty-demo"], {}, 2, lambda *line: frames.append(line), reply=answer)
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual([line for _, line in frames[::2]], ["tty ready\n", "3\n", "21\n", "closed\n"])
        self.assertGreater(result["peak_kib"], 0)

    def test_terminal_limits(self):
        before = set(os.listdir("/proc/self/fd"))
        for argv in (["pty-demo","sh"], ["pty-demo","sum\nquit"], ["pty-demo"]+["count"]*8):
            with self.assertRaises(ValueError):
                self.invoke(argv)
        for value in ("\x03", "quit\n", "sum", 1):
            with self.assertRaises(ValueError):
                run(["pty-demo"], {}, 2, lambda *_: None, reply=lambda: value)
        frames = []
        start = time.monotonic()
        with self.assertRaisesRegex(RuntimeError, "Lease cancelled"):
            run(["pty-demo","wait"], {}, 3, lambda *line: frames.append(line),
                cancelled=lambda: len(frames)>=2)
        self.assertLess(time.monotonic()-start, 1.5)
        self.assertEqual(run(["pty-demo","wait"], {}, .25, lambda *_: None)["exit_code"], 124)
        self.assertEqual(set(os.listdir("/proc/self/fd")), before)
