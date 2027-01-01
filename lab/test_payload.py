"""Bounded wire fixtures only. No VM, guest executable or module loading."""
import struct
import unittest
from unittest.mock import MagicMock

from .initrd import build
from .payload import execute, terminal


class Payload(unittest.TestCase):
    def setUp(self):
        self.guest = MagicMock()
        self.guest.process.poll.return_value = None
        self.channel = self.guest.peer.connect.return_value.__enter__.return_value

    def response(self, data):
        self.channel.recv.side_effect = [bytes([byte]) for byte in data] + [b""]

    def sent(self):
        return [call.args[0] for call in self.channel.sendall.call_args_list]

    def test_data_then_last(self):
        expected = dict(sum=-4, count=3, min=-1000000, max=1000000, sequence=1)
        for data in ([-1000000, -4, 1000000], None):
            self.response(b"OK 32\nRESULT -4 3 -1000000 1000000 1\n")
            self.assertEqual(execute(self.guest, data), expected)
        self.guest.peer.connect.assert_called_with("guest.sock")
        self.assertEqual(self.sent(), [
            b"CONNECT 5210\n", b"DATA" + struct.pack("<Hiii", 3, -1000000, -4, 1000000),
            b"CONNECT 5210\n", b"LAST"])

    def test_maximum_file(self):
        self.response(b"OK 1\nRESULT 256000000 256 1000000 1000000 4294967295\n")
        self.assertEqual(execute(self.guest, [1000000]*256)["sum"], 256000000)
        self.assertEqual(len(self.sent()[1]), 1030)

    def test_terminal_frames(self):
        for data, frame, output in [
                ({"open": True}, b"TTYO", b"tty ready\n"),
                ({"input": "count"}, b"TTYC", b"3\n"),
                ({"input": "sum"}, b"TTYS", b"21\n"),
                ({"rows": 1, "cols": 500}, b"TTYR\x01\x00\xf4\x01", b"size 1x500\n"),
                ({"input": "quit"}, b"TTYQ", b"bye\n")]:
            self.response(b"OK 2\n" + output)
            self.assertEqual(terminal(self.guest, data), output.decode())
            self.assertEqual(self.sent()[-2:], [b"CONNECT 5210\n", frame])

    def test_terminal_reject_and_no_retry(self):
        for data in ({"input": "sum;quit"}, {"open": 1}, {"rows": 501, "cols": 1}):
            with self.assertRaises(ValueError):
                terminal(self.guest, data)
        self.guest.peer.connect.assert_not_called()
        for output in (b"3\n", b"21\x1b\n", b"A"*97):
            self.response(b"OK 2\n" + output)
            with self.assertRaises(ValueError):
                terminal(self.guest, {"input": "sum"})
        self.response(b"OK 2\n")
        with self.assertRaises(ConnectionError):
            terminal(self.guest, {"input": "quit"})
        self.assertEqual(self.sent().count(b"TTYQ"), 1)

    def test_reject_before_connect(self):
        for data in ([], [0]*257, [-1000001], [1000001], [False], [1.0], [None],
                     "1", {"argv": ["pwd"]}, [b"1"], (1,)):
            with self.subTest(data=data), self.assertRaises(ValueError):
                execute(self.guest, data)
        self.guest.process.poll.return_value = 0
        with self.assertRaises(ConnectionError):
            execute(self.guest, [1])
        self.guest.peer.connect.assert_not_called()

    def test_bad_port_cannot_send_file(self):
        self.response(b"OK 4294967296\n")
        with self.assertRaises(ConnectionError):
            execute(self.guest, [1])
        self.assertEqual(self.sent(), [b"CONNECT 5210\n"])

    def test_reject_untrusted_output(self):
        for reply in (b"RESULT 1 1 1 1 0", b"RESULT 1 1 1 1 4294967296",
                      b"RESULT 7 1 7 7 1", b"RESULT 1 2 0 1 1",
                      b"RESULT 1 1 2 1 1", b"RESULT 1 1 1 1 1 extra",
                      b"RESULT 1 257 0 1 1", b"X"*97):
            self.response(b"OK 2\n"+reply+b"\n")
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                execute(self.guest, [1])

    def test_lost_reply_no_resubmit(self):
        self.response(b"OK 2\n")
        with self.assertRaises(ConnectionError):
            execute(self.guest, [1])
        self.guest.peer.connect.assert_called_once_with("guest.sock")
        self.assertEqual(len(self.sent()), 2)

    def test_opt_in(self):
        for options in (dict(workload=True), dict(workload=1, modules=[])):
            with self.assertRaises(ValueError):
                build("unused", **options)
