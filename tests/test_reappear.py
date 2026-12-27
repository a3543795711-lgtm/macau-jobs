import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scraper"))
import main as M  # noqa: E402


def rec(i):
    return {"id": i, "title": "文員", "company": "甲公司", "text": "", "url": "u"}


class Reappear(unittest.TestCase):
    def setUp(self):
        self.st = {"keys": {}, "klast": {}, "jobs": {}, "pending": {}, "sites": {}}
        M.finalize(self.st, "x.com", rec("1"), "2026-10-01")
        self.key = self.st["jobs"]["x.com:1"]["key"]

    def test_still_listed_keeps_old_date(self):
        self.st["klast"][self.key] = "2026-11-30"          # 一直掛著
        M.finalize(self.st, "x.com", rec("2"), "2026-12-01")
        self.assertEqual(self.st["jobs"]["x.com:2"]["first"], "2026-10-01")

    def test_short_gap_keeps_old_date(self):
        self.st["klast"][self.key] = "2026-10-20"
        M.finalize(self.st, "x.com", rec("2"), "2026-11-10")   # 下架 21 天
        self.assertEqual(self.st["jobs"]["x.com:2"]["first"], "2026-10-01")

    def test_long_gap_counts_as_new(self):
        self.st["klast"][self.key] = "2026-11-10"
        M.finalize(self.st, "x.com", rec("3"), "2026-12-15")   # 下架 35 天
        self.assertEqual(self.st["jobs"]["x.com:3"]["first"], "2026-12-15")


if __name__ == "__main__":
    unittest.main()
