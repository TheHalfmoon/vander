"""Offline checks with the golden requests. Execute migration.sdk_check to recapture."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .adapter import UnsupportedFeature
from .sdk_check import DAYTONA, E2B, recipe, stage, verify

TRACES = json.loads(Path(__file__).with_name("sdk-wire.json").read_text())


class ClientWire(unittest.TestCase):
    def test_http_and_negative_controls(self):
        verify(TRACES)

    def test_no_implicit_widening(self):
        for name, trace in TRACES.items():
            ttl = 600 if name == DAYTONA else None
            for extra in (dict(public=True), dict(token="secret"), dict(networkBlockAll=1),
                          dict(allow_internet_access=0), dict(env={"A":"x"})):
                calls = deepcopy(trace["lifecycle"])
                calls[0][2].update(extra)
                with self.assertRaises(UnsupportedFeature):
                    recipe(name, calls, daytona_ttl=ttl)
            wrong = deepcopy(trace["lifecycle"])
            wrong[1][1] += "-another"
            with self.assertRaises(UnsupportedFeature):
                recipe(name, wrong, daytona_ttl=ttl)
            with self.assertRaises(UnsupportedFeature):
                recipe(name, [trace["lifecycle"][0], trace["unsupported"], trace["lifecycle"][1]],
                       daytona_ttl=ttl)
        with self.assertRaises(UnsupportedFeature):
            recipe(DAYTONA, TRACES[DAYTONA]["lifecycle"])
        with self.assertRaises(UnsupportedFeature):
            recipe(E2B, TRACES[E2B]["lifecycle"], daytona_ttl=60)

    def test_wire_drift(self):
        wrong = deepcopy(TRACES)
        wrong[E2B]["lifecycle"][0][2]["timeout"] = 599
        with self.assertRaisesRegex(ValueError, "drift"):
            verify(wrong)

    def test_hash_drift(self):
        first = json.loads(Path(__file__).with_name("sdk-lock.json").read_text())[0]
        with TemporaryDirectory() as tmp:
            (Path(tmp)/first["name"]).write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "integrity"):
                next(stage(Path(tmp)))
