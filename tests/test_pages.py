import datetime as dt
import os
import shutil
import tempfile
import unittest

from lego_prices import pages


def make_set(num, pieces, age_min=None, age_max=None, theme="City", year=2026, offers=None):
    return {"num": num, "name": f"Set {num}", "year": year, "pieces": pieces, "theme": theme, "img": "",
            "age_min": age_min, "age_max": age_max, "lego_de_eur": None, "offers": offers or [], "history": []}


OFFER = {"shop": "MediaMarkt.pl", "country": "PL", "ships_to_pl": True, "price": 165.82, "currency": "PLN",
         "pln": 165.82, "shipping": None, "total": None, "in_stock": True, "url": "https://example.com/p", "date": "2026-10-26"}


class HelpersTest(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(pages.slugify("Harry Potter"), "harry-potter")
        self.assertEqual(pages.slugify("Łódź & Żółć"), "lodz-zolc")

    def test_pln(self):
        self.assertEqual(pages.pln(1234.5), "1 234,50 zł")

    def test_pieces_text(self):
        self.assertEqual([pages.pieces_text(n) for n in (1, 3, 12, 22, 252)],
                         ["1 klocek", "3 klocki", "12 klocków", "22 klocki", "252 klocki"])

    def test_fits_age(self):
        self.assertTrue(pages.fits_age(make_set("a", 10, 5), 6))
        self.assertFalse(pages.fits_age(make_set("a", 10, 7), 6))
        self.assertFalse(pages.fits_age(make_set("a", 10, 2, 5), 6))
        self.assertFalse(pages.fits_age(make_set("a", 10), 6))
        self.assertFalse(pages.fits_age(make_set("duplo", 10, 2), 6))
        self.assertTrue(pages.fits_age(make_set("a", 10, 3), 6))

    def test_ranked_by_age_prefers_closest(self):
        sets = [make_set("duplo", 10, 3, year=2026), make_set("city", 10, 6, year=2024)]
        self.assertEqual([s["num"] for s in pages.ranked(sets, 6)], ["city", "duplo"])

    def test_ranked_puts_priced_first(self):
        sets = [make_set("old", 10, year=2020), make_set("priced", 10, year=2021, offers=[OFFER]), make_set("new", 10, year=2026)]
        self.assertEqual([s["num"] for s in pages.ranked(sets)], ["priced", "new", "old"])


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp()
        with open(os.path.join(self.out, "index.html"), "w") as f:
            f.write('<link rel="canonical" href="{{SITE_URL}}/"><!-- BROWSE -->')
        self.sets = [make_set("60510", 252, 5, offers=[OFFER]), make_set("75313", 6785, 18, theme="Star Wars", year=2021),
                     make_set("77120", 374, 8, theme="Sonic", year=dt.date.today().year), make_set("L0002261", 10, year=dt.date.today().year)]
        self.count = pages.build(self.sets, self.out, "https://example.org/x/")

    def tearDown(self):
        shutil.rmtree(self.out)

    def read(self, rel):
        with open(os.path.join(self.out, rel), encoding="utf-8") as f:
            return f.read()

    def test_set_page(self):
        page = self.read("zestaw/60510/index.html")
        self.assertIn("<title>LEGO 60510 Set 60510 – cena od 165,82 zł, 252 klocki</title>", page)
        self.assertIn('<link rel="canonical" href="https://example.org/x/zestaw/60510/">', page)
        self.assertIn('"@type": "AggregateOffer"', page)
        self.assertNotIn("og:image", page)  # the test set has no picture
        self.assertIn("Cena za klocek</span><strong>0,66 zł", page)
        self.assertNotIn("Najniższa cena z 30 dni", page)  # the test set has no history

    def test_set_page_answers_searches_by_number(self):
        page = self.read("zestaw/60510/index.html")
        self.assertIn('content="LEGO 60510 Set 60510: cena od 165,82 zł, 252 klocki, 5+, City 2026.', page)  # price first in the snippet
        self.assertIn("<h3>Ile kosztuje LEGO 60510?</h3>", page)
        self.assertIn("<h3>Ile klocków ma LEGO 60510?</h3>", page)
        self.assertIn('"@type": "FAQPage"', page)
        self.assertIn('"@type": "Product"', page)
        self.assertIn('href="../../klocki/250-500/"', page)  # links to the landing pages the set is on
        self.assertIn('href="../../wiek/5/"', page)
        self.assertIn('href="../../prezent/do-200-zl/"', page)

    def test_piece_page_has_stats_and_faq(self):
        page = self.read("klocki/250-500/index.html")
        self.assertIn("<title>LEGO od 250 do 500 klocków (elementów) – 1 zestaw od 165,82 zł</title>", page)
        self.assertIn("Najmniej za klocek płacisz dziś w LEGO 60510 Set 60510: 0,66 zł za klocek", page)
        self.assertIn('href="../../klocki/ponad-1000/"', page)
        self.assertIn('"@type": "FAQPage"', page)

    def test_gift_budget_pages(self):
        sets = [make_set("60510", 252, 5, offers=[OFFER])]
        out = pages.seasonal_pages(sets, "https://example.org", 2026, dt.date(2026, 12, 1))
        page = out["prezent/do-200-zl/"]
        self.assertIn("<title>LEGO do 200 zł – prezent na święta 2026, ceny | Klockownik</title>", page)
        self.assertIn("Kiedy kupić LEGO na prezent na święta 2026?", page)
        self.assertIn('href="../../prezent/do-500-zl/"', page)
        self.assertIn("prezent/do-300-zl/", out)
        summer = pages.seasonal_pages(sets, "https://example.org", 2026, dt.date(2026, 7, 1))["prezent/do-200-zl/"]
        self.assertIn("<title>LEGO na prezent do 200 zł – ceny i porównanie | Klockownik</title>", summer)
        self.assertNotIn("na święta 2026", summer)

    def test_set_page_preview_image(self):
        s = make_set("60510", 252)
        s["img"] = "https://cdn.example/60510.jpg"
        self.assertIn('<meta property="og:image" content="https://cdn.example/60510.jpg">', pages.set_page(s, [], "https://example.org"))

    def test_landing_pages(self):
        self.assertIn("Set 60510", self.read("wiek/6/index.html"))
        self.assertNotIn("Set 75313", self.read("wiek/6/index.html"))
        self.assertIn("Set 75313", self.read("wiek/dorosli/index.html"))
        self.assertIn("Set 75313", self.read("klocki/ponad-3000/index.html"))
        self.assertIn("?seria=Star+Wars", self.read("seria/star-wars/index.html"))

    def test_gift_finder_page(self):
        page = self.read("prezent/kreator/index.html")
        self.assertIn('<script src="../../gift.js" defer></script>', page)
        self.assertIn('data-value="minecraft"', page)
        self.assertIn('data-value="200" aria-pressed="true"', page)  # default budget
        self.assertIn("prezent/kreator/</loc>", self.read("sitemap.xml"))
        self.assertIn('href="../../prezent/kreator/"', self.read("zestaw/60510/index.html"))  # quick nav button

    def test_gift_finder_page_has_text_for_search_engines(self):
        page = self.read("prezent/kreator/index.html")
        self.assertIn("<title>Kreator prezentu LEGO – dobierz zestaw do wieku i budżetu | Klockownik</title>", page)
        self.assertIn('<meta name="description" content="Kreator prezentu LEGO:', page)
        self.assertIn('"@type": "FAQPage"', page)
        self.assertIn('href="../../wiek/6/">LEGO dla 6-latka</a>', page)
        self.assertIn('href="../../prezent/do-100-zl/">LEGO na prezent do 100 zł</a>', page)

    def test_black_friday_page(self):
        page = self.read("black-friday/index.html")
        self.assertIn(f"<h1>🖤 Black Friday LEGO {dt.date.today().year}</h1>", page)
        self.assertIn('"@type": "FAQPage"', page)
        self.assertNotIn(pages.NOINDEX_META, page)  # the FAQ is worth indexing even on a day without deals
        self.assertIn("black-friday/</loc>", self.read("sitemap.xml"))

    def test_indexnow_key_file(self):
        from lego_prices import indexnow
        self.assertEqual(self.read(indexnow.KEY_FILE), indexnow.KEY)

    def test_christmas_hub_page(self):
        page = self.read("prezent-na-swieta/index.html")
        self.assertIn(f"<h1>🎄 Prezent LEGO na święta {dt.date.today().year}</h1>", page)
        self.assertIn('"@type": "FAQPage"', page)
        self.assertIn('href="../prezent/kreator/"', page)
        self.assertIn('href="../prezent/do-100-zl/"', page)
        self.assertIn("prezent-na-swieta/</loc>", self.read("sitemap.xml"))
        self.assertIn('href="../../prezent-na-swieta/"', self.read("prezent/kreator/index.html"))

    def test_flowers_page_exists_and_is_in_sitemap(self):
        page = self.read("kwiaty-lego/index.html")
        self.assertIn("<h1>Kwiaty LEGO: bukiety, orchidee i bonsai</h1>", page)
        self.assertIn("Nie mamy jeszcze takich zestawów", page)  # the test sets are no flowers
        self.assertIn(pages.NOINDEX_META, page)  # an empty list is not worth indexing

    def test_index_and_sitemap(self):
        index = self.read("index.html")
        self.assertIn('href="https://example.org/x/"', index)
        self.assertIn('href="seria/star-wars/"', index)
        sitemap = self.read("sitemap.xml")
        self.assertIn("<loc>https://example.org/x/zestaw/60510/</loc>", sitemap)
        self.assertEqual(sitemap.count("<url>"), self.count)
        self.assertIn("Sitemap: https://example.org/x/sitemap.xml", self.read("robots.txt"))

    def test_pages_without_prices_stay_out_of_google(self):
        self.assertIn(pages.NOINDEX_META, self.read("zestaw/75313/index.html"))
        self.assertNotIn(pages.NOINDEX_META, self.read("zestaw/60510/index.html"))
        self.assertIn(pages.NOINDEX_META, self.read("seria/star-wars/index.html"))  # no set of the theme has a price
        self.assertNotIn(pages.NOINDEX_META, self.read("seria/city/index.html"))
        sitemap = self.read("sitemap.xml")
        self.assertNotIn("zestaw/75313/", sitemap)
        self.assertNotIn("seria/star-wars/", sitemap)
        self.assertNotIn("kwiaty-lego/", sitemap)  # empty list
        self.assertIn("seria/city/", sitemap)

    def test_new_sets_are_indexed_without_prices(self):
        self.assertNotIn(pages.NOINDEX_META, self.read("zestaw/77120/index.html"))  # searched by number before shops list it
        self.assertIn(pages.NOINDEX_META, self.read("zestaw/L0002261/index.html"))  # gear and books are not
        sitemap = self.read("sitemap.xml")
        self.assertIn(f"zestaw/77120/</loc><lastmod>{dt.date.today().year}-01-01", sitemap)
        self.assertIn(pages.NOINDEX_META, self.read("seria/sonic/index.html"))  # list pages still need a price

    def test_age_page_text(self):
        page = self.read("wiek/13/index.html")
        self.assertIn("<title>Klocki LEGO dla 13-latka i 13-latki (13 lat)", page)
        self.assertIn("prezentu dla 13-latka albo 13-latki", page)
        self.assertIn("DUPLO", self.read("wiek/2/index.html"))


class SearchPhrasesTest(unittest.TestCase):
    """Texts for searches seen in Search Console, December 2026."""
    def priced(self, num, price, age=7):
        return make_set(num, 100 + price, age, theme="Fortnite", offers=[{**OFFER, "pln": price}])

    def test_series_budgets(self):
        sets = [self.priced("77070", 40), self.priced("77071", 90), self.priced("77072", 95), self.priced("77073", 400)]
        page = pages.series_budgets("../../", "Fortnite", sets)
        self.assertIn("<h2>LEGO Fortnite do 50 zł</h2>", page)
        self.assertLess(page.index("do 100 zł</h2>"), page.index("77072"))
        self.assertEqual(page.count("zestaw/77070/"), 1)  # not repeated under 100 zł
        self.assertNotIn("do 200 zł", page)       # nothing between 100 and 200 zł
        self.assertNotIn("77073", page)
        self.assertEqual(pages.series_budgets("", "Fortnite", [make_set("1", 10)]), "")
        self.assertIn("do 50 zł: 1, do 100 zł: 3, do 200 zł: 3", pages.series_faq("Fortnite", sets)[0][1])

    def test_age_faq(self):
        faq = pages.age_faq(7, [self.priced("77070", 40), self.priced("77071", 90)])
        self.assertIn("7 lat", faq[0][0])
        self.assertIn("Fortnite", faq[0][1])
        self.assertEqual(faq[1], ("Ile kosztuje LEGO dla siedmiolatka?",
                                  "Od 40,00 zł. Do 50 zł mamy dziś 1 zestaw. Do 100 zł mamy dziś 2 zestawy. Do 200 zł mamy dziś 2 zestawy."))
        self.assertEqual(pages.age_faq(7, []), [])


class BlackFridayTextTest(unittest.TestCase):
    def test_status_before_during_after(self):
        self.assertIn("Do Black Friday zostało 15 dni.", pages.black_friday_status(dt.date(2026, 11, 12)))
        self.assertIn("został 1 dzień", pages.black_friday_status(dt.date(2026, 11, 26)))
        self.assertIn("zostały 2 dni", pages.black_friday_status(dt.date(2026, 11, 25)))
        self.assertIn("Trwa Black Friday 2026", pages.black_friday_status(dt.date(2026, 11, 30)))
        self.assertIn("już za nami", pages.black_friday_status(dt.date(2026, 12, 1)))

    def test_season_for_the_button(self):
        self.assertTrue(pages.black_friday_season(dt.date(2026, 11, 1)))
        self.assertTrue(pages.black_friday_season(dt.date(2026, 12, 1)))
        self.assertFalse(pages.black_friday_season(dt.date(2026, 12, 2)))
        self.assertFalse(pages.black_friday_season(dt.date(2026, 10, 31)))

    def test_banner_only_in_season(self):
        banner = pages.black_friday_banner("../", dt.date(2026, 11, 22))
        self.assertIn('href="../black-friday/"', banner)
        self.assertIn("Do Black Friday zostało 5 dni.", banner)
        self.assertEqual(pages.black_friday_banner("../", dt.date(2026, 12, 10)), "")

    def test_christmas_banner_after_black_friday_until_christmas_eve(self):
        self.assertEqual(pages.christmas_banner("../", dt.date(2026, 11, 30)), "")  # Black Friday banner instead
        banner = pages.christmas_banner("../", dt.date(2026, 12, 3))
        self.assertIn('href="../prezent-na-swieta/"', banner)
        self.assertIn("Do Wigilii zostało 21 dni.", banner)
        self.assertIn("do 18 grudnia", banner)
        self.assertIn("został 1 dzień", pages.christmas_banner("", dt.date(2026, 12, 23)))
        self.assertNotIn("do 18 grudnia", pages.christmas_banner("", dt.date(2026, 12, 20)))
        self.assertEqual(pages.christmas_banner("", dt.date(2026, 12, 25)), "")
        self.assertIn("bf-banner", pages.season_banner("", dt.date(2026, 11, 22)))
        self.assertIn("xmas-banner", pages.season_banner("", dt.date(2026, 12, 10)))

    def test_recently_cheaper_label(self):
        s = make_set("1", 100, offers=[dict(OFFER, pln=130.0)])
        s["history"] = [[f"2026-11-0{d}", p] for d, p in zip(range(1, 7), (110, 100, 120, 120, 125, 130))]
        page = pages.black_friday_page([s], "https://example.org", None, dt.date(2026, 11, 12), ["MediaMarkt.pl"])
        self.assertIn("02.11 było 100,00 zł", page)
        self.assertIn("w sklepach: MediaMarkt.pl", page)


class LastmodTest(unittest.TestCase):
    def test_last_price_change(self):
        s = make_set("1", 10)
        self.assertEqual(pages.last_price_change(s, "2026-11-09"), "2026-11-09")
        s["history"] = [["2026-11-01", 100.0], ["2026-11-03", 90.0], ["2026-11-05", 90.0]]
        self.assertEqual(pages.last_price_change(s, "2026-11-09"), "2026-11-03")
        s["history"] = [["2026-11-01", 100.0], ["2026-11-02", 100.0]]
        self.assertEqual(pages.last_price_change(s, "2026-11-09"), "2026-11-01")


if __name__ == "__main__":
    unittest.main()


class FlowerTest(unittest.TestCase):
    def test_is_flower(self):
        def named(name, theme="Icons"):
            return {"name": name, "theme": theme}
        for name in ("Flower Bouquet", "Orchid", "Mini Orchid", "Bonsai Tree", "Bouquet of Roses", "Tulip Bouquet",
                     "Cherry Blossoms", "Wildflower Bouquet", "Pretty Pink Flower Bouquet"):
            self.assertTrue(pages.is_flower(named(name)), name)
        self.assertTrue(pages.is_flower(named("Japanese Red Maple", "Botanicals")))
        for name, theme in (("Piranha Plant", "Super Mario"), ("Lotus Evija", "Speed Champions"),
                            ("Glinda, Elphaba & Nessarose at Shiz University", "Wicked"), ("Millennium Falcon", "Star Wars")):
            self.assertFalse(pages.is_flower(named(name, theme)), name)


class PriceChartTest(unittest.TestCase):
    def test_chart_places_days_by_date(self):
        svg = pages.price_chart([["2026-10-01", 200.0], ["2026-10-02", 100.0], ["2026-10-11", 150.0]])
        self.assertIn("<svg", svg)
        self.assertIn("01.10.2026", svg)
        self.assertIn("11.10.2026", svg)
        self.assertIn("200,00 zł", svg)
        self.assertIn("100,00 zł", svg)
        # step line: 6 + 1 day of 10 * 588 px = 64.8 px
        self.assertIn("64.8,6.0 64.8,134.0", svg)

    def test_no_chart_for_a_single_day(self):
        self.assertEqual(pages.price_chart([["2026-10-01", 200.0]]), "")
        self.assertEqual(pages.price_chart([]), "")


class AffiliateTest(unittest.TestCase):
    programs = {"amazon": {"name": "Amazon.pl", "search_url": "https://www.amazon.pl/s", "query_param": "k",
                           "params": {"tag": "klockownik-21"},
                           "disclosure": "Jako partner Amazon uzyskujemy przychody z kwalifikujących się zakupów."},
                "allegro": {"name": "Allegro", "search_url": "https://allegro.pl/listing", "query_param": "string",
                            "params": {"utm_medium": "afiliacja", "utm_campaign": "abc"}}}

    def test_search_link(self):
        from lego_prices.affiliates import search_links
        self.assertEqual(search_links("60510", self.programs), [
            ("Amazon.pl", "https://www.amazon.pl/s?k=LEGO+60510&tag=klockownik-21"),
            ("Allegro", "https://allegro.pl/listing?string=LEGO+60510&utm_medium=afiliacja&utm_campaign=abc"),
        ])

    def test_set_page_has_button_and_disclosure(self):
        out = tempfile.mkdtemp()
        try:
            with open(os.path.join(out, "index.html"), "w") as f:
                f.write("<!-- BROWSE --><!-- DISCLOSURE -->")
            pages.build([make_set("60510", 252, 5)], out, "https://example.org", self.programs)
            with open(os.path.join(out, "zestaw/60510/index.html"), encoding="utf-8") as f:
                page = f.read()
            self.assertIn('href="https://www.amazon.pl/s?k=LEGO+60510&amp;tag=klockownik-21" rel="sponsored nofollow noopener"', page)
            self.assertIn("Jako partner Amazon", page)
            # no shop price: Amazon.pl is the big primary button, the other partners are secondary
            self.assertIn('<a class="shop-btn primary" href="https://www.amazon.pl/s?k=LEGO+60510&amp;tag=klockownik-21"', page)
            self.assertIn("Sprawdź cenę na Amazon.pl</a>", page)
            self.assertIn('<p class="shop-links secondary"><a class="shop-btn" href="https://allegro.pl/', page)
            self.assertEqual(page.count("Sprawdź na Amazon.pl"), 0)
            with open(os.path.join(out, "wiek/6/index.html"), encoding="utf-8") as f:
                self.assertIn("Sprawdź cenę na Amazon.pl i Allegro →", f.read())
            with open(os.path.join(out, "index.html"), encoding="utf-8") as f:
                self.assertIn("Jako partner Amazon", f.read())
        finally:
            shutil.rmtree(out)

    def test_set_page_with_prices_keeps_plain_buttons(self):
        page = pages.set_page(make_set("60510", 252, 5, offers=[OFFER]), [], "https://example.org", self.programs)
        self.assertNotIn("shop-btn primary", page)
        self.assertNotIn("no-price", page)
        self.assertIn("Sprawdź na Amazon.pl</a>", page)


class ValueRankingTest(unittest.TestCase):
    def priced(self, num, pieces, price):
        return make_set(num, pieces, offers=[{**OFFER, "pln": price}])

    def test_value_ranked(self):
        sets = [self.priced("a", 1000, 500.0), self.priced("b", 2000, 400.0), make_set("c", 3000)]
        self.assertEqual([s["num"] for s in pages.value_ranked(sets)], ["b", "a", "c"])

    def test_pieces_page_starts_with_best_value(self):
        sets = [self.priced("a", 3500, 1400.0), self.priced("b", 4000, 1000.0), self.priced("small", 300, 30.0)]
        page = pages.pieces_page(sets, "ponad-3000", "LEGO powyżej 3000 klocków", 3000, None, "https://example.org")
        self.assertIn("Najtańszy klocek: ranking", page)
        self.assertLess(page.index("Set b</a>"), page.index("Set a</a>"))
        self.assertIn("?od=3000&sort=ppp-asc", page)
        small = pages.pieces_page(sets, "do-250", "LEGO do 250 klocków", None, 250, "https://example.org")
        self.assertNotIn("Najtańszy klocek", small)


class PhoneTest(unittest.TestCase):
    IMG = "https://cdn.rebrickable.com/media/sets/10270-1/18774.jpg"

    def test_thumb(self):
        self.assertEqual(pages.thumb(self.IMG, 250),
                         "https://cdn.rebrickable.com/media/thumbs/sets/10270-1/18774.jpg/250x250p.jpg")
        self.assertEqual(pages.thumb("https://example.com/a.jpg", 250), "https://example.com/a.jpg")

    def test_card_uses_thumbnails(self):
        s = make_set("10270", 2504, offers=[OFFER])
        s["img"] = self.IMG
        html = pages.card_list("", [s])
        self.assertIn("250x250p.jpg 250w", html)
        self.assertNotIn(f'"{self.IMG}"', html)

    def test_delivery_columns_only_with_data(self):
        self.assertFalse(pages.has_delivery([OFFER]))
        self.assertTrue(pages.has_delivery([{**OFFER, "shipping": 9.99, "total": 175.81}]))
        self.assertTrue(pages.has_delivery([{**OFFER, "ships_to_pl": False}]))

    def test_set_page_shows_best_offer_first(self):
        s = make_set("10270", 2504, offers=[OFFER, {**OFFER, "shop": "Morele", "pln": 170.0}])
        html = pages.set_page(s, [], "https://klockownik.pl")
        self.assertLess(html.index('class="best-offer"'), html.index('id="ceny"'))
        self.assertIn("Zobacz w sklepie MediaMarkt.pl", html)
        self.assertNotIn("Dostawa do PL", html)

    def test_affiliate_link_only_in_data_aff(self):
        # crawlers follow href; the click script puts the affiliate link there only for a person's click
        aff = {**OFFER, "url": "https://planetaklockow.pl/lego-10270", "aff": "https://webep1.com/c/1/x?r=abc&s=1",
               "sponsored": True}
        html = pages.set_page(make_set("10270", 2504, offers=[aff]), [], "https://klockownik.pl")
        self.assertIn('href="https://planetaklockow.pl/lego-10270" data-aff="https://webep1.com/c/1/x?r=abc&amp;s=1"', html)
        self.assertNotIn('href="https://webep1.com', html)
