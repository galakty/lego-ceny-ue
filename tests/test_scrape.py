import os
import tempfile
import unittest
from unittest import mock

from lego_prices import price_parser, scrape, site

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



def named_page(name, price="334.79"):
    return (f'<script type="application/ld+json">{{"@type":"Product","name":"{name}","offers":{{"@type":"Offer",'
            f'"price":"{price}","priceCurrency":"PLN","availability":"InStock"}}}}</script>').encode()


class ReusedAddressTest(unittest.TestCase):
    """Planeta Klocków, Dec 2026: the page at .../lego-71872-... sold set 71871."""
    ITEMS = [{"set_num": n, "shop": "shop", "url": f"https://shop/lego-{n}"} for n in ("71871", "71872")]

    def scrape(self, names, items=None):
        with mock.patch.object(scrape, "fetch", lambda url: named_page(names[url[-5:]])), mock.patch.object(scrape.time, "sleep"):
            return scrape.scrape_shop(items or self.ITEMS, SHOP, "2026-12-26", {"PLN": 1.0}, 0.0, retry_pause=0)

    def test_price_goes_to_the_set_in_the_name(self):
        rows, report = self.scrape({"71871": "LEGO 71870 Mechy", "71872": "LEGO 71871 Bitwa o smocze ostrze"})
        self.assertEqual([(r["set_num"], r["url"][-5:]) for r in rows], [("71870", "71871"), ("71871", "71872")])
        self.assertEqual(report[1]["moved_to"], "71871")

    def test_own_page_wins(self):
        rows, report = self.scrape({"71871": "LEGO 71871 Bitwa", "71872": "LEGO 71871 Bitwa"})
        moved = {(r["set_num"], r["url"]) for r in report if r["moved_to"]}
        kept = scrape.one_row_per_offer(rows, moved)
        self.assertEqual([r["url"][-5:] for r in kept], ["71871"])

    def test_misleading_names_are_ignored(self):
        items = [{"set_num": str(n), "shop": "shop", "url": f"https://shop/lego-{n}"} for n in range(60000, 60010)]
        rows, report = self.scrape({str(n): "Produkt 12345" for n in range(60000, 60010)}, items)
        self.assertEqual(rows[3]["set_num"], "60003")
        self.assertFalse(any(r["moved_to"] for r in report))

    def test_wrong_history_is_removed(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "prices.csv")
            row = dict.fromkeys(scrape.FIELDS, "")
            scrape.save_rows(path, [{**row, "date": "2026-12-25", "set_num": n, "shop": "shop", "url": "https://shop/lego-71872"}
                                    for n in ("71871", "71872")])
            self.assertEqual(scrape.drop_wrong_history(path, {("71872", "https://shop/lego-71872")}), 1)
            self.assertEqual([r["set_num"] for r in site.load_prices(path)], ["71871"])

    def test_names_are_kept_between_runs(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "shop_names.csv")
            scrape.save_names(path, {("71871", "a"): "Stara", ("71872", "a"): "Smok"})
            scrape.save_names(path, {("71871", "a"): "Bitwa o smocze ostrze"})
            self.assertEqual([r["name"] for r in site.load_prices(path)], ["Bitwa o smocze ostrze", "Smok"])


class StaleOfferTest(unittest.TestCase):
    def test_offers_not_seen_for_days_are_hidden(self):
        row = {"price": "100", "currency": "PLN", "in_stock": "1", "price_pln": "100", "shipping_pln": "", "total_pln": "", "url": "u"}
        prices = [{**row, "set_num": "1", "shop": "gone", "date": "2026-11-08"}, {**row, "set_num": "1", "shop": "shop", "date": "2026-12-26"},
                  {**row, "set_num": "2", "shop": "shop", "date": "2026-12-23"}]  # one shop down for a few days keeps its price
        offers = site.latest_offers(prices, {"shop": SHOP})
        self.assertEqual({n: [o["shop"] for o in lst] for n, lst in offers.items()}, {"1": ["Shop"], "2": ["Shop"]})


class ProductNameTest(unittest.TestCase):
    def test_sources(self):
        self.assertEqual(price_parser.product_name(PAGE.decode()), "LEGO Star Wars 75313 AT-AT")
        self.assertEqual(price_parser.product_name("<title>x</title><h1 class='a'> LEGO <b>Hełm &amp; miecz</b></h1>"), "LEGO Hełm & miecz")
        self.assertEqual(price_parser.product_name("<title>LEGO 1</title>"), "LEGO 1")

    def test_named_set(self):
        self.assertIsNone(price_parser.named_set("LEGO 75345 Klony z 501. legionu", "75345"))
        self.assertIsNone(price_parser.named_set("LEGO Zamek Hogwart", "76419"))
        self.assertIsNone(price_parser.named_set("LEGO 10300 i 10302", "10295"))
        self.assertEqual(price_parser.named_set("LEGO 71871 Bitwa", "71872"), "71871")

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
