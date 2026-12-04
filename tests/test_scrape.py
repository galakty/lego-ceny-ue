import os
import unittest
from unittest import mock

from lego_prices import scrape

SHOP = {"id": "shop", "name": "Shop", "country": "PL", "currency": "PLN", "ships_to_pl": True,
        "shipping_to_pl": None, "free_shipping_from": None}
with open(os.path.join(os.path.dirname(__file__), "fixtures", "jsonld_product.html"), "rb") as f:
    PAGE = f.read()


def products(n):
    return [{"set_num": str(i), "shop": "shop", "url": f"https://shop/{i}"} for i in range(n)]


class RetryTest(unittest.TestCase):
    def run_shop(self, fetch, items):
        with mock.patch.object(scrape, "fetch", fetch), mock.patch.object(scrape.time, "sleep"):
            return scrape.scrape_shop(items, SHOP, "2026-12-04", {"PLN": 1.0, "EUR": 4.25}, 0.0, retry_pause=0)

    def test_timeouts_are_retried_once_at_the_end(self):
        calls = []

        def fetch(url):
            calls.append(url)
            if url == "https://shop/1" and calls.count(url) == 1:
                raise OSError("<urlopen error _ssl.c:994: The handshake operation timed out>")
            return PAGE

        rows, report = self.run_shop(fetch, products(3))
        self.assertEqual(len(rows), 3)
        self.assertEqual([r["status"] for r in report], ["ok", "ok", "ok"])
        self.assertEqual(calls, ["https://shop/0", "https://shop/1", "https://shop/2", "https://shop/1"])

    def test_forbidden_pages_are_not_retried(self):
        calls = []

        def fetch(url):
            calls.append(url)
            raise OSError("HTTP Error 403: Forbidden")

        rows, report = self.run_shop(fetch, products(2))
        self.assertEqual(rows, [])
        self.assertEqual(len(calls), 2)
        self.assertEqual(report[0]["detail"], "HTTP Error 403: Forbidden")

    def test_retries_stop_when_the_shop_stays_down(self):
        calls = []

        def fetch(url):
            calls.append(url)
            raise OSError("HTTP Error 503: Service Unavailable")

        rows, report = self.run_shop(fetch, products(30))
        self.assertEqual(len(calls), 30 + scrape.RETRY_GIVE_UP)
        self.assertEqual(len(report), 30)

    def test_transient(self):
        self.assertTrue(scrape.is_transient("<urlopen error timed out>"))
        self.assertTrue(scrape.is_transient("HTTP Error 429: Too Many Requests"))
        self.assertTrue(scrape.is_transient("HTTP Error 502: Bad Gateway"))
        self.assertFalse(scrape.is_transient("HTTP Error 404: Not Found"))
        self.assertFalse(scrape.is_transient("HTTP Error 410: Gone"))


if __name__ == "__main__":
    unittest.main()
