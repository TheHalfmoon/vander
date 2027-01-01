import unittest

if __package__:
    from .origin import verify, blockers, LOCK
else:
    from origin import verify, blockers, LOCK


class Provenance(unittest.TestCase):
    def test_unknown_archive(self):
        with self.assertRaises(ValueError):
            verify(bytes(LOCK["size"]))

    def test_no_bypass(self):
        all_checks = dict.fromkeys(blockers({}), True)
        for key in ("launch_hook", "no_direct_wake", "independent_watchdog"):
            self.assertEqual(blockers({**all_checks, key: 1}), [key])
        self.assertEqual(LOCK["launch"], "HOLD")


if __name__ == "__main__":
    unittest.main()
