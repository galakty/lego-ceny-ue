import os
import tempfile
import time
import unittest
from unittest import mock

from lego_prices import brickset

CSV = "set_num,age_min,age_max,lego_de_eur,exit_date\n10001-1,8,,,\n10002-1,9,,,\n"


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "brickset.csv")
        env = mock.patch.dict(os.environ, {"BRICKSET_API_KEY": "key"})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.dir.cleanup)

    def write_cache(self, age_hours):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(CSV)
        t = time.time() - age_hours * 3600
        os.utime(self.path, (t, t))

    def test_fresh_cache_skips_api(self):
        self.write_cache(1)
        with mock.patch.object(brickset, "fetch_year") as fy:
            self.assertEqual(brickset.download(self.path), (2, "cached"))
        fy.assert_not_called()

    def test_api_limit_keeps_stale_cache(self):
        self.write_cache(30)
        with mock.patch.object(brickset, "fetch_year", side_effect=RuntimeError("Brickset error: API limit exceeded")):
            count, how = brickset.download(self.path)
        self.assertEqual(count, 2)
        self.assertIn("API limit exceeded", how)

    def test_api_error_without_cache_fails(self):
        with mock.patch.object(brickset, "fetch_year", side_effect=RuntimeError("down")):
            with self.assertRaises(RuntimeError):
                brickset.download(self.path)

    def test_stale_cache_is_refreshed(self):
        self.write_cache(30)
        row = {"set_num": "1-1", "age_min": 4, "age_max": "", "lego_de_eur": "", "exit_date": ""}
        with mock.patch.object(brickset, "fetch_year", return_value=[row]):
            count, how = brickset.download(self.path, min_year=2026)
        self.assertEqual(how, "downloaded")
        self.assertEqual(brickset.load(self.path)["1-1"]["age_min"], "4")


if __name__ == "__main__":
    unittest.main()
