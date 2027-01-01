import json
import tempfile
from pathlib import Path
import unittest

from builds.policy import OCI, Volumes, digest, verify_image


class Isolation(unittest.TestCase):
    def setUp(self):
        cfg = b'{"os":"linux","architecture":"amd64"}'
        layer = bytes(10240)
        def desc(media,data):
            return dict(mediaType=OCI+media,digest=digest(data),size=len(data))
        self.image = dict(schemaVersion=2,mediaType=OCI+"manifest.v1+json",
                          config=desc("config.v1+json",cfg),layers=[desc("layer.v1.tar",layer)])
        self.blobs = {digest(x):x for x in (cfg,layer)}

    def check_image(self):
        image = json.dumps(self.image).encode()
        self.assertEqual(verify_image(image,self.blobs,approved={digest(image)}),digest(image))

    def test_integrity(self):
        self.check_image()
        self.blobs[self.image["layers"][0]["digest"]] = b"x"*10240
        with self.assertRaises(ValueError):
            self.check_image()

    def test_no_approval(self):
        with self.assertRaises(PermissionError):
            verify_image(json.dumps(self.image).encode(),self.blobs,approved=set())

    def test_foreign_descriptor(self):
        self.image["layers"][0]["urls"] = ["https://example.invalid/"]
        with self.assertRaises(ValueError):
            self.check_image()

    def test_lease(self):
        with tempfile.TemporaryDirectory() as root:
            one = Volumes(Path(root)/"test.db")
            two = Volumes(Path(root)/"test.db")
            try:
                one.provision("t","disk")
                with self.assertRaises(PermissionError):
                    two.attach("other","disk","w")
                first = one.attach("t","disk","w")
                with self.assertRaises(PermissionError):
                    two.attach("t","disk","w2")
                with self.assertRaises(PermissionError):
                    one.detach("t","disk","w",first,fenced=False)
                one.detach("t","disk","w",first,fenced=True)
                second = two.attach("t","disk","w")
                with self.assertRaises(PermissionError):
                    one.detach("t","disk","w",first,fenced=True)
                self.assertGreater(second,first)
            finally:
                one.close()
                two.close()
