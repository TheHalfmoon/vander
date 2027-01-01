"""Offline protocol regressions. No process or VM launch."""
import tempfile
import time
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch
from .smoke import Fixture, await_listener, stage

class Smoke(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.nonce='c'*32
        self.process=Mock(pid=42)
        self.process.poll.return_value=None
        self.guest=Fixture(self.process,self.path,'cold',self.nonce)

    def test_buffered(self):
        tick='VANDER_TICK '+self.nonce+' '
        log=self.guest.console
        log.write_text(tick+'1\n'+tick+'2\n'+tick+'3')
        self.assertEqual(self.guest.ticks(),[1,2])
        cutoff=self.guest.ticks()[-1]
        with log.open('a') as out:
            out.write('\n')
        self.assertEqual(self.guest.wait(cutoff),3)
        with log.open('a') as out:
            out.write('VANDER_READY '+self.nonce+'\n')
        with self.assertRaisesRegex(RuntimeError,'rebooted'):
            self.guest.restored_ok()

    def test_reordered(self):
        self.guest.console.write_text(('VANDER_TICK '+self.nonce+' 1\n')*2)
        with self.assertRaisesRegex(RuntimeError,'order'):
            self.guest.ticks()

    def test_late_handshake(self):
        with patch('lab.smoke.UnixAPI'),patch('lab.smoke.elapsed',side_effect=[2999999,3000000]):
            with self.assertRaisesRegex(RuntimeError,'deadline'):
                self.guest.ping()

    def test_listener(self):
        self.guest.state=Mock(side_effect=[FileNotFoundError(),ConnectionRefusedError(),None])
        await_listener(self.guest,time.monotonic_ns())
        self.assertEqual(self.guest.state.call_count,3)
        self.guest.state=Mock(side_effect=PermissionError())
        with self.assertRaises(PermissionError):
            await_listener(self.guest,time.monotonic_ns())
        self.guest.state.assert_called_once()

    def test_bad_asset(self):
        src=self.path/'input'
        dst=self.path/'candidate'
        src.write_bytes(b'changed')
        with self.assertRaisesRegex(RuntimeError,'mismatch'):
            stage(src,dst,'0'*64,True)
        self.assertFalse(dst.stat().st_mode&0o111)
