import unittest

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
