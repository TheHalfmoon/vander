"""Opt-in offline browser and guest recording exercises with a synthetic OIDC issuer."""
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from control import owners
from control.service import Service
from enterprise.oidc import OIDC, b64
from enterprise.test_oidc import Provider, jwt
from .enrolled import Clip
from .test_recording import PNG


class Enrolled(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.now = 500
        self.service = Service(root/"control", secrets.token_hex(32), clock=lambda: self.now)
        for name in ("alice", "bob"):
            owners.enroll(self.service, "demo", name)
        root_key = Ed25519PrivateKey.generate()
        provider = Provider()
        self.issuer = OIDC(self.service, root/"trust", provider.issuer, provider.client,
                           root_key.public_key().public_bytes_raw(),
                           {("operator","demo"):"alice", ("reviewer","demo"):"bob"})
        key = dict(kid=provider.kid, kty="OKP", crv="Ed25519", alg="EdDSA", use="sig",
                   x=b64(provider.signer.public_key().public_bytes_raw()))
        policy = dict(iss=provider.issuer, aud=provider.client, scope=self.issuer.scope,
                      iat=500, exp=800, generation=1, keys=[key])
        self.issuer.rotate(jwt(root_key, dict(alg="EdDSA", typ="vander-jwks+jwt"), policy))

        def login(subject):
            session, request = self.issuer.begin(subject, "demo", "demo-task")
            code = provider.authorize(request, sub=subject)
            return self.issuer.complete(session, session.state, code, provider.redeem, owner=True)

        self.owner = login("operator")["token"]
        self.viewer = login("reviewer")
        self.media = root/"frames"/"archive"
        self.keys = root/"keys"/"custody"
        for path in (self.media.parent, self.keys.parent):
            path.mkdir(mode=0o700)
        self.clip = self.new()

    def new(self):
        clip = Clip(self.service, self.media, self.keys)
        self.addCleanup(clip.close)
        return clip

    def start(self, source="browser", page=None):
        clip = self.clip
        if page is None:
            page = SimpleNamespace(screenshot=lambda: PNG)
        with self.assertRaises(PermissionError):
            clip.enroll(self.viewer["token"], self.viewer["id"], source, page, 60)
        invite = clip.enroll(self.owner, self.viewer["id"], source, page, 60)
        with self.assertRaises(PermissionError):
            clip.join(self.owner, invite)
        args = self.viewer["token"], clip.join(self.viewer["token"], invite)
        with self.assertRaises(PermissionError):
            clip.join(args[0], invite)
        clip.record(*args, True)
        return args

    def exercise(self, source, page, change):
        clip = self.clip
        args = self.start(source, page)
        with clip.watching():
            first = clip.frame(*args)
            change()
            second = clip.frame(*args)
            self.assertNotEqual(first, second)
            self.assertTrue(first.startswith(b"\x89PNG"))
            clip.record(*args, False)
            self.assertEqual(clip.playback(*args), (first,second))
            self.assertNotIn(first, self.media.read_bytes())
            with self.assertRaises(PermissionError):
                clip.playback(self.owner, args[1])
        ref = clip.ref
        clip.close()
        backups = []
        for path in (self.media, self.keys):
            backup = path.with_suffix(".old")
            shutil.copyfile(path, backup)
            backups.append((backup,path))
        recovered = self.new()
        recovered.reopen(ref)
        with self.assertRaises(PermissionError):
            recovered.playback(*args)
        with self.assertRaises(PermissionError):
            recovered.recover(args[0])
        self.assertEqual(recovered.recover(self.owner), (first,second))
        recovered.withdraw(self.owner)
        with self.assertRaises(PermissionError):
            recovered.recover(self.owner)
        for backup,path in backups:
            shutil.copyfile(backup,path)
            with self.assertRaises(PermissionError):
                self.new().reopen(ref)
        with self.service.tx() as db:
            events = [r[0] for r in db.execute(
                "SELECT action FROM audit WHERE resource=? ORDER BY rowid", (ref,))]
        self.assertEqual(events, ["clip-consent","clip-binding","clip-join","clip-record","clip-capture-start",
                                  "clip-capture","clip-capture-start","clip-capture","clip-pause",
                                  "clip-playback","clip-recover","clip-withdrawn","clip-erased"])
        self.new().finish_erasure(ref)
        db = sqlite3.connect(self.keys)
        try:
            self.assertIsNone(db.execute("SELECT secret FROM clip").fetchone()[0])
        finally:
            db.close()

    def test_custody_interrupted(self):
        args = self.start()
        self.clip.frame(*args)
        ref = self.clip.ref
        unavailable = self.keys.with_suffix(".offline")
        self.keys.rename(unavailable)
        with self.assertRaises(PermissionError):
            self.clip.withdraw(self.owner)
        unavailable.rename(self.keys)
        with self.assertRaises(PermissionError):
            self.new().reopen(ref)
        self.new().finish_erasure(ref)
        self.new().finish_erasure(ref)
        with self.service.tx() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM audit WHERE action='clip-erased' "
                                        "AND resource=?", (ref,)).fetchone()[0], 1)

    def test_lifecycle(self):
        frames = iter((PNG+b"one",PNG+b"two"))
        self.exercise("browser", SimpleNamespace(screenshot=lambda: next(frames)), lambda: None)

    def test_offboard(self):
        args = self.start()
        self.clip.frame(*args)
        self.issuer.disable("reviewer")
        with self.assertRaises(PermissionError):
            self.clip.playback(*args)
        with self.assertRaises(PermissionError):
            self.new().reopen(self.clip.ref)

    def test_retention(self):
        args = self.start()
        self.clip.frame(*args)
        with self.clip.watching():
            self.now += 60
            until = time.monotonic()+2
            while self.clip.store and time.monotonic() < until:
                time.sleep(.02)
            self.assertIsNone(self.clip.store)
        with self.assertRaises(PermissionError):
            self.new().reopen(self.clip.ref)

    def _detached(self,expired):
        args = self.start()
        self.clip.frame(*args)
        ref = self.clip.ref
        self.clip.close()
        backup = self.media.read_bytes()
        self.media.unlink()
        fresh = self.new()
        with self.assertRaises(PermissionError):
            fresh.retire(ref,owner_token=self.viewer["token"])
        with self.assertRaises(PermissionError):
            fresh.retire(ref)
        if expired:
            self.now += 60
            fresh.retire(ref)
        else:
            fresh.retire(ref,owner_token=self.owner)
        with sqlite3.connect(self.keys) as db:
            self.assertEqual(db.execute("SELECT secret FROM clip").fetchone(),(None,))
        db.close()
        self.media.write_bytes(backup)
        with self.assertRaises(PermissionError):
            self.new().reopen(ref)

    def test_detached_expiry(self):
        self._detached(True)

    def test_detached_withdrawal(self):
        self._detached(False)

    def test_concurrent_withdrawal(self):
        def screenshot():
            self.clip.withdraw(self.owner)
            return PNG
        args = self.start(page=SimpleNamespace(screenshot=screenshot))
        with self.assertRaises(PermissionError):
            self.clip.frame(*args)
        with self.assertRaises(PermissionError):
            self.new().reopen(self.clip.ref)

    @unittest.skipUnless(os.getenv("VANDER_BROWSER_CAPTURE")=="1", "private Chromium fixture")
    def test_browser(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, chromium_sandbox=True,
                                        channel="msedge" if sys.platform=="win32" else None,
                                        args=["--disable-background-networking"])
            try:
                context = browser.new_context(offline=True, java_script_enabled=False,
                                              accept_downloads=False, service_workers="block",
                                              viewport=dict(width=480,height=240))
                context.route("**/*", lambda route: route.abort())
                page = context.new_page()
                page.set_default_timeout(3000)
                page.set_content("<label>Version <input maxlength=8></label>")
                field = page.get_by_label("Version")
                field.fill("v1")
                self.exercise("browser", page, lambda: field.fill("v2"))
            finally:
                browser.close()

    @unittest.skipUnless(os.getenv("VANDER_GUEST_CAPTURE")=="1", "trusted Firecracker desktop")
    def test_guest(self):
        from .guest import panel, build, smoke, delegated
        smoke.bounded_unit()
        metrics = dict(frames=0, edits=0, png_bytes=0, recoveries=0)
        with delegated() as scope, tempfile.TemporaryDirectory(dir="/tmp") as folder:
            root = Path(folder)
            build(Path(os.environ["VANDER_CELL_ASSETS"]), root)
            with panel(scope, root, metrics) as page:
                self.exercise("guest", page, lambda: page.fill("v2"))
            self.assertEqual(smoke.clean(scope)["pids_current"], 0)
        self.assertEqual(metrics["frames"], 2)
        self.assertEqual(metrics["edits"], 1)
