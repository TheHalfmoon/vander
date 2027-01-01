import unittest
import time

from interactive.session import Session

FRAME = b"\x89PNG\r\n\x1a\nfixture"


class Consent(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.gate = Session("t","o",clock=lambda:self.now)
        self.token = self.gate.invite("t","o","v")
        self.args = ("t","v",self.gate.exchange("t","v",self.token))

    def test_view_only(self):
        self.assertEqual(self.gate.frame(*self.args,lambda:FRAME),FRAME)
        with self.assertRaises(PermissionError):
            self.gate.input(*self.args,lambda:self.fail())
        with self.assertRaises(PermissionError):
            self.gate.frame(*self.args,lambda:self.fail(),screenshot=True)
        with self.assertRaises(PermissionError):
            self.gate.set_recording(*self.args,True)

    def test_expiry(self):
        self.now = 60
        with self.assertRaises(PermissionError):
            self.gate.frame(*self.args,lambda:self.fail())

    def test_disconnected_recording_is_purged_without_requests(self):
        with self.gate.watch_expiry():
            grant = self.gate.invite("t","o","v",scopes=["record"],seconds=60)
            args = ("t","v",self.gate.exchange("t","v",grant))
            self.gate.set_recording(*args,True)
            self.gate.frame(*args,lambda:FRAME)
            self.assertEqual(self.gate.frames,[FRAME])
            # Viewer disconnects. No gate calls, including report(), after this point.
            with self.gate.lock:
                self.now = 61
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                with self.gate.lock:
                    if not self.gate.frames:
                        break
                time.sleep(.01)
            with self.gate.lock:
                self.assertEqual(self.gate.frames,[])
                self.assertIsNone(self.gate.handle)
                self.assertFalse(self.gate.recording)
                self.assertEqual(self.gate.audit[-1][2],"expired")

    def test_expired_recording(self):
        grant = self.gate.invite("t","o","v",scopes=["record","input"],seconds=5)
        args = ("t","v",self.gate.exchange("t","v",grant))
        self.gate.set_recording(*args,True)
        self.gate.frame(*args,lambda:FRAME)
        self.now = 5
        with self.assertRaises(PermissionError):
            self.gate.input(*args,lambda:self.fail())
        with self.assertRaises(PermissionError):
            self.gate.playback(*args)
        self.assertEqual(self.gate.report("t","o")["retained"],0)

    def test_recording_interrupt_and_ring(self):
        grant = self.gate.invite("t","o","v",scopes=["record"])
        args = ("t","v",self.gate.exchange("t","v",grant))
        self.gate.set_recording(*args,True)
        def interrupted():
            self.gate.set_recording(*args,False)
            self.gate.set_recording(*args,True)
            return FRAME
        self.gate.frame(*args,interrupted)
        self.assertEqual(self.gate.playback(*args),())
        for _ in range(17):
            self.gate.frame(*args,lambda:FRAME)
        self.assertEqual(len(self.gate.playback(*args)),16)
        self.assertEqual(self.gate.report("t","o")["dropped"],2)

    def test_identity_and_replay(self):
        with self.assertRaises(PermissionError):
            self.gate.exchange("t","v",self.token)
        with self.assertRaises(PermissionError):
            self.gate.revoke("t","v")
        with self.assertRaises(PermissionError):
            self.gate.frame("other",*self.args[1:],lambda:self.fail())

    def test_revoke_during_capture(self):
        def interrupted():
            self.gate.revoke("t","o")
            return FRAME
        with self.assertRaises(PermissionError):
            self.gate.frame(*self.args,interrupted)

    def test_takeover(self):
        token = self.gate.invite("t","o","w",scopes=["input","record"])
        args = ("t","w",self.gate.exchange("t","w",token))
        with self.assertRaises(PermissionError):
            self.gate.frame(*self.args,lambda:self.fail())
        self.gate.set_recording(*args,True)
        self.gate.frame(*args,lambda:FRAME)
        self.assertEqual(self.gate.playback(*args),(FRAME,))
        self.gate.revoke("t","o")
        self.assertFalse(self.gate.frames)
        with self.assertRaises(PermissionError):
            self.gate.playback(*args)
        self.assertNotIn(token,repr(self.gate.audit))
