"""Local controls only. Run migration.sdk_live separately for upstream SDKs."""
from io import StringIO
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from .sdk_live import DAYTONA, E2B, SPEC, VM_SPEC, cancellation, data_plane, guest_result, journey, lab


class LocalControls(unittest.TestCase):
    def test_wire_refuses_request_drift(self):
        from .sdk_live import require_call
        command = ["POST","/toolbox/box/toolbox/process/execute",dict(command="json-summary data.json")]
        good = json.dumps(["daytona",command])
        require_call(good,"daytona",command)
        for message in (good.replace("daytona","e2b"),good.replace("/box/","/peer/"),
                        good.replace("json-summary","other"),good.replace('"command":','"command":"other","command":'),
                        good+" "*4096, ""):
            with self.assertRaisesRegex(ValueError,"Unexpected SDK"):
                require_call(message,"daytona",command)

    def test_wire_requires_assets(self):
        from .sdk_live import run
        with self.assertRaisesRegex(ValueError,"guest assets"):
            run(Path("unused"),wire=True)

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

    def test_guest_rejects_incorrect_summary(self):
        client = Mock()
        client.read.return_value = "[3]"
        client.start.return_value = {"id": "op"}
        frames = [dict(channel="stdout", data='{"sum":4,"count":1,"min":3,"max":3,"sequence":1}'),
                  dict(channel="exit", exit_code=0)]
        client.events.side_effect = [frames, frames[1:]]
        with self.assertRaises(AssertionError):
            guest_result(client, "box", [3])
        client.start.assert_called_once_with("box", ["json-summary", "data.json"], timeout_s=3)

    @unittest.skipUnless(os.getenv("VANDER_CELL_ASSETS"), "requires trusted Linux KVM assets")
    def test_native_guest(self):
        with lab(assets=os.environ["VANDER_CELL_ASSETS"]) as (client, owner, key_id):
            self.assertEqual(client.system()["mode"], "firecracker-dev")
            with client.sandbox(**VM_SPEC) as box:
                result = guest_result(client, box, [-3, 4, 7])
                client.pause(box)
                client.resume(box)
                self.assertEqual(guest_result(client, box), result)
            self.assertEqual(client.usage(box)["held_u"], 0)
            owner.revoke(key_id)
