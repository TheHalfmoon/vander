"""Local controls only. Run migration.sdk_live separately for upstream SDKs."""
from io import StringIO
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from .sdk_live import DAYTONA, E2B, SPEC, cancellation, data_plane, journey, lab


class LocalControls(unittest.TestCase):
    def test_reject_changed_sdk_request_before_reply(self):
        trace = json.loads(Path(__file__).with_name("sdk-wire.json").read_text())
        for profile, name in ((E2B, "e2b"), (DAYTONA, "daytona")):
            with self.subTest(profile=profile):
                create = trace[profile]["lifecycle"][0]
                create[2]["public"] = True
                pipe = SimpleNamespace(stdout=StringIO(json.dumps([name, create])), stdin=StringIO())
                with self.assertRaisesRegex(ValueError, "Unexpected SDK"):
                    journey(pipe, profile)
                self.assertEqual(pipe.stdin.getvalue(), "")

    def test_native_data_plane(self):
        with lab() as (client, owner, key_id):
            with client.sandbox(**SPEC) as box:
                data_plane(client, box)
            self.assertEqual(client.usage(box)["held_u"], 0)
            owner.revoke(key_id)

    def test_cancel_unclaimed(self):
        cancellation()
