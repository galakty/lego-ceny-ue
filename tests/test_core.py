import csv
import gzip
import json
import os
import tempfile
import unittest

from lego_prices import brickset, site
from lego_prices.catalog import parse_sets, parse_themes
from lego_prices.fx import parse_nbp, to_pln
from lego_prices.price_parser import Offer, _parse_price, extract_offer, page_title
from lego_prices.scrape import build_row, save_rows

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def read(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


class PriceParserTest(unittest.TestCase):
    def test_jsonld_graph(self):
        self.assertEqual(extract_offer(read("jsonld_product.html")), Offer(749.99, "EUR", True))

    def test_jsonld_nested_in_buyaction(self):
        self.assertEqual(extract_offer(read("buyaction.html")), Offer(164.86, "PLN", True))

    def test_meta_fallback(self):
        self.assertEqual(extract_offer(read("meta_only.html")), Offer(3199.99, "PLN", None))

    def test_amazon_html(self):
        self.assertEqual(extract_offer(read("amazon.html")), Offer(29.99, "EUR", True))

    def test_page_title(self):
        self.assertEqual(page_title(read("amazon.html")), "LEGO City 60510 : Amazon.de: Spielzeug")

    def test_no_price(self):
        self.assertIsNone(extract_offer("<html><body>nothing</body></html>"))

    def test_number_formats(self):
        self.assertEqual(_parse_price("1.299,99 €"), 1299.99)
        self.assertEqual(_parse_price("1,299.99"), 1299.99)
        self.assertEqual(_parse_price("1299,99"), 1299.99)
        self.assertEqual(_parse_price(42), 42.0)


class FxTest(unittest.TestCase):
    def test_parse_nbp(self):
        payload = json.dumps([{"rates": [{"code": "EUR", "mid": 4.25}]}]).encode()
        rates = parse_nbp(payload)
        self.assertEqual(to_pln(100, "eur", rates), 425.0)
        self.assertEqual(rates["PLN"], 1.0)


class CatalogTest(unittest.TestCase):
    def test_filters_old_and_empty(self):
        text = ("set_num,name,year,theme_id,num_parts,img_url\n"
                "75313-1,AT-AT,2021,158,6785,https://img/75313.jpg\n"
                "6000-1,Old,1990,1,100,\n"
                "123-1,Gear,2022,1,0,\n")
        sets = parse_sets(gzip.compress(text.encode()), min_year=2020)
        self.assertEqual([s["set_num"] for s in sets], ["75313"])


class ThemesTest(unittest.TestCase):
    def test_subtheme_maps_to_root_and_variants_dedupe(self):
        themes_csv = "id,name,parent_id\n158,Star Wars,\n171,Ultimate Collector Series,158\n"
        themes = parse_themes(gzip.compress(themes_csv.encode()))
        self.assertEqual(themes["171"], "Star Wars")
        sets_csv = ("set_num,name,year,theme_id,num_parts,img_url\n"
                    "75313-1,AT-AT,2021,171,6785,i\n75313-2,AT-AT,2021,171,6785,i\n")
        sets = parse_sets(gzip.compress(sets_csv.encode()), themes)
        self.assertEqual([(s["set_num"], s["theme"]) for s in sets], [("75313", "Star Wars")])


class BricksetTest(unittest.TestCase):
    def test_parse(self):
        payload = json.dumps({"status": "success", "matches": 2, "sets": [
            {"number": "60510", "numberVariant": 1, "ageRange": {"min": 5}, "LEGOCom": {"DE": {"retailPrice": 34.99}},
             "exitDate": "2026-12-31T00:00:00Z"},
            {"number": "60510", "numberVariant": 2, "ageRange": {"min": 9}},
        ]}).encode()
        rows, matches = brickset.parse_sets(payload)
        self.assertEqual(matches, 2)
        self.assertEqual(rows, [{"set_num": "60510", "age_min": 5, "age_max": "", "lego_de_eur": 34.99,
                                 "exit_date": "2026-12-31"}])

    def test_error_raises(self):
        with self.assertRaises(RuntimeError):
            brickset.parse_sets(json.dumps({"status": "error", "message": "API limit exceeded"}).encode())


class SiteTest(unittest.TestCase):
    shops = {"a": {"name": "Shop A", "country": "PL", "ships_to_pl": True},
             "b": {"name": "Shop B", "country": "DE", "ships_to_pl": True}}

    def price(self, date, shop, pln, total=""):
        return {"date": date, "set_num": "60510", "shop": shop, "price": str(pln), "currency": "PLN",
                "in_stock": "1", "price_pln": str(pln), "shipping_pln": "", "total_pln": str(total), "url": "u"}

    def test_latest_offer_per_shop_sorted(self):
        prices = [self.price("2026-10-24", "a", 170), self.price("2026-10-25", "a", 165),
                  self.price("2026-10-25", "b", 150, 160)]
        offers = site.latest_offers(prices, self.shops)["60510"]
        self.assertEqual([(o["shop"], o["pln"]) for o in offers], [("Shop B", 150.0), ("Shop A", 165.0)])

    def test_sold_out_offers_are_hidden(self):
        sold_out = self.price("2026-10-25", "b", 99)
        sold_out["in_stock"] = "0"
        prices = [self.price("2026-10-24", "b", 140), self.price("2026-10-25", "a", 165), sold_out]
        offers = site.latest_offers(prices, self.shops)["60510"]
        self.assertEqual([(o["shop"], o["pln"]) for o in offers], [("Shop A", 165.0)])  # not B's older in-stock price either
        self.assertEqual(site.price_history(prices)["60510"], [["2026-10-24", 140.0], ["2026-10-25", 165.0]])

    def test_history_is_daily_minimum(self):
        prices = [self.price("2026-10-25", "a", 165), self.price("2026-10-25", "b", 150),
                  self.price("2026-10-24", "a", 170)]
        self.assertEqual(site.price_history(prices)["60510"], [["2026-10-24", 170.0], ["2026-10-25", 150.0]])

    def test_build_sets_merges_ages(self):
        sets = [{"set_num": "60510", "name": "Advent", "year": 2026, "num_parts": 252, "theme": "City", "img_url": ""}]
        ages = {"60510": {"set_num": "60510", "age_min": "5", "age_max": "", "lego_de_eur": "34.99"}}
        out = site.build_sets(sets, ages, {}, {})[0]
        self.assertEqual((out["age_min"], out["age_max"], out["lego_de_eur"], out["offers"]), (5, None, 34.99, []))

    def test_build_sets_adds_30_day_low(self):
        sets = [{"set_num": "60510", "name": "Advent", "year": 2026, "num_parts": 252, "theme": "City", "img_url": ""}]
        history = {"60510": [["2026-09-01", 100.0], ["2026-10-24", 150.0], ["2026-10-25", 160.0]]}
        self.assertEqual(site.build_sets(sets, {}, {}, history)[0]["low_30d"], 150.0)


class ScrapeTest(unittest.TestCase):
    rates = {"EUR": 4.0, "PLN": 1.0}
    shop = {"id": "amazon-de", "currency": "EUR", "ships_to_pl": True,
            "shipping_to_pl": 5.0, "free_shipping_from": 50.0}

    def test_total_includes_shipping(self):
        row = build_row("2026-10-23", "40000", self.shop, "u", Offer(10.0, "EUR", True), self.rates)
        self.assertEqual((row["price_pln"], row["shipping_pln"], row["total_pln"]), (40.0, 20.0, 60.0))

    def test_free_shipping_threshold(self):
        row = build_row("2026-10-23", "75313", self.shop, "u", Offer(700.0, "EUR", True), self.rates)
        self.assertEqual(row["total_pln"], 2800.0)

    def test_unknown_shipping_leaves_total_empty(self):
        shop = dict(self.shop, shipping_to_pl=None)
        row = build_row("2026-10-23", "75313", shop, "u", Offer(700.0, "EUR", True), self.rates)
        self.assertEqual(row["total_pln"], "")

    def test_same_day_rerun_replaces(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "prices.csv")
            r1 = build_row("2026-10-23", "75313", self.shop, "u", Offer(700.0, "EUR", True), self.rates)
            r2 = build_row("2026-10-23", "75313", self.shop, "u", Offer(650.0, "EUR", True), self.rates)
            save_rows(path, [r1])
            save_rows(path, [r2])
            with open(path, newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([r["price"] for r in rows], ["650.0"])


class MicrodataTest(unittest.TestCase):
    def test_shoper_style_microdata(self):
        html = """<div itemprop="offers" itemscope itemtype="http://schema.org/Offer">
          <em class="main-price">118,99 zł</em><span itemprop="price" content="118.99"></span>
          <meta itemprop="priceCurrency" content="PLN"><link itemprop="availability" href="http://schema.org/InStock"></div>"""
        self.assertEqual(extract_offer(html), Offer(118.99, "PLN", True))

    def test_price_as_text(self):
        html = '<span itemprop="price">1 299,00</span><span itemprop="priceCurrency">pln</span>'
        self.assertEqual(extract_offer(html), Offer(1299.0, "PLN", None))


class NeonetAvailabilityTest(unittest.TestCase):
    OFFER = '<script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer","priceCurrency":"PLN","price":172.9}}</script>'

    def test_discontinued_is_out_of_stock(self):
        html = self.OFFER + '<script>{"availabilityStatus":"Unavailable","producerCode":"42173"}</script>'
        self.assertEqual(extract_offer(html), Offer(172.9, "PLN", False))

    def test_available_is_in_stock(self):
        html = self.OFFER + '<script>{"availabilityStatus":"Available","producerCode":"42173"}</script>'
        self.assertEqual(extract_offer(html), Offer(172.9, "PLN", True))


class ShopLinkTest(unittest.TestCase):
    def test_plain_and_affiliate_links(self):
        url = "https://www.neonet.pl/zabawki/lego-60510.html?x=1"
        self.assertEqual(site.shop_link(url, {}), url)
        shop = {"affiliate_link": "https://net.example/click?id=7&url={url}"}
        self.assertEqual(site.shop_link(url, shop),
                         "https://net.example/click?id=7&url=https%3A%2F%2Fwww.neonet.pl%2Fzabawki%2Flego-60510.html%3Fx%3D1")
        self.assertEqual(site.shop_link("https://planetaklockow.pl/lego-10458-duplo", {"affiliate_link": "https://webep1.com/1/x?r={url_b64}"}),
                         "https://webep1.com/1/x?r=aHR0cHM6Ly9wbGFuZXRha2xvY2tvdy5wbC9sZWdvLTEwNDU4LWR1cGxv")

    def test_affiliate_link_with_product_id(self):
        # the link Pawel opened on 2026-12-20: it lands on the product page
        shop = {"affiliate_link": "https://webep1.com/c/400/h?fid=f&pid={pid}&r={url_b64url}",
                "affiliate_pid": r"-p-(\d+)\.html", "affiliate_url_params": "utm_source=pp&utm_medium=cps&utm_campaign=webepartners"}
        url = "https://www.taniaksiazka.pl/lego-architecture-tower-bridge-21067-klocki-p-2566056.html"
        self.assertEqual(site.shop_link(url, shop),
                         "https://webep1.com/c/400/h?fid=f&pid=2566056&r=aHR0cHM6Ly93d3cudGFuaWFrc2lhemthLnBsL2xlZ28tYXJjaGl0ZWN0dXJlLXRvd2VyLWJyaWRnZS0yMTA2Ny1rbG9ja2ktcC0yNTY2MDU2Lmh0bWw_dXRtX3NvdXJjZT1wcCZ1dG1fbWVkaXVtPWNwcyZ1dG1fY2FtcGFpZ249d2ViZXBhcnRuZXJz")
        self.assertTrue(site.is_sponsored(url, shop))
        # no product id: the network would open the home page, so the link stays plain and not sponsored
        self.assertEqual(site.shop_link("https://www.taniaksiazka.pl/lego.html", shop), "https://www.taniaksiazka.pl/lego.html")
        self.assertFalse(site.is_sponsored("https://www.taniaksiazka.pl/lego.html", shop))

    def test_affiliate_fields_keep_plain_url(self):
        shop = {"affiliate_link": "https://webep1.com/1/x?r={url_b64}"}
        url = "https://planetaklockow.pl/lego-10458-duplo"
        self.assertEqual(site.affiliate_fields(url, shop),
                         {"url": url, "aff": "https://webep1.com/1/x?r=aHR0cHM6Ly9wbGFuZXRha2xvY2tvdy5wbC9sZWdvLTEwNDU4LWR1cGxv",
                          "sponsored": True})
        self.assertEqual(site.affiliate_fields(url, {}), {"url": url, "sponsored": False})


if __name__ == "__main__":
    unittest.main()


class DecodeBodyTest(unittest.TestCase):
    def test_gzip_deflate_and_plain(self):
        import gzip, zlib
        from lego_prices.net import decode_body
        body = "<html>cena 99,99 zł</html>".encode()
        self.assertEqual(decode_body(gzip.compress(body), "gzip"), body)
        self.assertEqual(decode_body(zlib.compress(body), "deflate"), body)
        raw = zlib.compressobj(wbits=-zlib.MAX_WBITS)
        self.assertEqual(decode_body(raw.compress(body) + raw.flush(), "deflate"), body)
        self.assertEqual(decode_body(body, None), body)


class BrowserDataTest(unittest.TestCase):
    def test_split_and_slim(self):
        from lego_prices import site
        offer = {"shop": "A", "pln": 10.0, "shipping": None, "total": None, "date": "2026-12-26", "url": "u"}
        priced = {"num": "1", "name": "A", "name_pl": None, "offers": [offer], "history": [["2026-12-25", 11.0], ["2026-12-26", 10.0]]}
        bare = {"num": "2", "name": "B", "name_pl": None, "offers": [], "history": []}
        with tempfile.TemporaryDirectory() as d:
            site.write_browser_data([priced, bare], d)
            with open(os.path.join(d, "sets.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f), [{"num": "1", "name": "A", "offers": [{"shop": "A", "pln": 10.0, "url": "u"}]}])
            with open(os.path.join(d, "sets-more.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f), [{"num": "2", "name": "B"}])
            with open(os.path.join(d, "history", "1.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f), priced["history"])
            self.assertFalse(os.path.exists(os.path.join(d, "history", "2.json")))
