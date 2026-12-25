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


class MagentoTest(unittest.TestCase):
    URL = "https://www.swiatksiazki.pl/lego-technic-batmobile-tumbler-42239-7626159-zabawki.html"

    def test_query_url_uses_the_url_key(self):
        from urllib.parse import parse_qs, urlparse
        from lego_prices.price_parser import magento_query_url
        query = parse_qs(urlparse(magento_query_url("https://www.swiatksiazki.pl/graphql", self.URL)).query)["query"][0]
        self.assertIn('url_key:{eq:"lego-technic-batmobile-tumbler-42239-7626159-zabawki"}', query)

    def test_offer_from_api_answer(self):
        from lego_prices.price_parser import magento_offer
        body = ('{"data":{"products":{"items":[{"stock_status":"IN_STOCK","price_range":{"minimum_price":'
                '{"final_price":{"value":665.61,"currency":"PLN"}}}}]}}}')
        offer = magento_offer(body)
        self.assertEqual((offer.price, offer.currency, offer.in_stock), (665.61, "PLN", True))
        self.assertFalse(magento_offer(body.replace("IN_STOCK", "OUT_OF_STOCK")).in_stock)
        self.assertIsNone(magento_offer('{"data":{"products":{"items":[]}}}'))  # no longer sold
        self.assertIsNone(magento_offer("<html>error</html>"))

    def test_scrape_asks_the_api(self):
        calls = []

        def fetch(url):
            calls.append(url)
            return b'{"data":{"products":{"items":[]}}}'

        shop = {**SHOP, "magento_graphql": "https://www.swiatksiazki.pl/graphql"}
        with mock.patch.object(scrape, "fetch", fetch):
            row, rep = scrape.scrape_product({"set_num": "42239", "shop": "shop", "url": self.URL}, shop, "2026-12-25", {"PLN": 1.0})
        self.assertIsNone(row)
        self.assertEqual(rep["status"], "no_price")
        self.assertTrue(calls[0].startswith("https://www.swiatksiazki.pl/graphql?query="))
