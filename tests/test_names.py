import os
import tempfile
import unittest

from lego_prices import names, pages, scrape
from test_pages import make_set


class CleanTest(unittest.TestCase):
    def test_shop_wordings(self):
        for num, raw, want in [
            ("75343", "Lego Star Wars Hełm mrocznego szturmowca (75343)", "Hełm mrocznego szturmowca"),
            ("76349", "LEGO® SUPER HEROES 76349 Pościg Spider-Mana za więźniarką", "Pościg Spider-Mana za więźniarką"),
            ("72167", "LEGO 72167 Pokémon SMART Play: Charizard kontra Jolteon", "Charizard kontra Jolteon"),
            ("43284", "LEGO(R) Disney Animation Mała Anna i Elza 43284", "Mała Anna i Elza"),
            ("42206", "Lego, Technic - Bolid F1 Oracle Red Bull Racing RB20, 1639 el. (42206)", "Bolid F1 Oracle Red Bull Racing RB20"),
            ("77001", "LEGO 77001 Sonic i biwakowa bitwa", "Sonic i biwakowa bitwa"),
            ("76917", "LEGO Speed Champions Nissan Skyline GT-R (R34) z filmu 76917", "Nissan Skyline GT-R (R34) z filmu"),
            ("75379", "LEGO 75379 Star Wars R2-D2", "R2-D2"),
            ("11717", "Lego Classic Klocki, klocki, płytki (11717)", "Klocki, klocki, płytki"),
        ]:
            self.assertEqual(names.clean(raw, num), want)

    def test_nothing_useful(self):
        for num, raw in [("72152", "LEGO(R) Pokemon 72152"), ("40376", "LEGO Polybag dodatkowe rośliny 40376"),
                         ("71368", "Lego Super Mario Toad is searching for treasure (71368)"), ("60001", "LEGO City WÓZ STRAŻACKI 60001")]:
            self.assertEqual(names.clean(raw, num), "", raw)


class PickTest(unittest.TestCase):
    def test_most_shops_win_over_a_typo(self):
        shops = {"neonet-pl": "LEGO NINJAGO 71871 Bitwa o Omocze ostrze", "taniaksiazka-pl": "LEGO Ninjago Bitwa o smocze ostrze 71871",
                 "swiatksiazki-pl": "LEGO Ninjago Bitwa o Smocze Ostrze 71871", "mediamarkt-pl": "Klocki LEGO 71871 Wielobarwny"}
        self.assertEqual(names.pick(shops, "71871", "Dragon Blade Battle"), "Bitwa o Smocze Ostrze")

    def test_english_name_is_not_repeated(self):
        self.assertIsNone(names.pick({"morele-pl": "Lego Technic McLaren P1 (42172)"}, "42172", "McLaren P1"))

    def test_load(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "shop_names.csv")
            self.assertEqual(names.load(path, {}), {})
            scrape.save_names(path, {("76419", "morele-pl"): "Lego Harry Potter Zamek Hogwart i błonia (76419)", ("1", "morele-pl"): "Lego X (1)"})
            self.assertEqual(names.load(path, {"76419": "Hogwarts Castle and Grounds"}), {"76419": "Zamek Hogwart i błonia"})


class PageTest(unittest.TestCase):
    def test_set_page_shows_both_names(self):
        s = {**make_set("76419", 2660), "name": "Hogwarts Castle and Grounds", "name_pl": "Zamek Hogwart i błonia"}
        page = pages.set_page(s, [], "https://example.org")
        self.assertIn("<title>LEGO 76419 Zamek Hogwart i błonia", page)
        self.assertIn("Angielska nazwa: Hogwarts Castle and Grounds", page)
        self.assertIn('"alternateName": "Hogwarts Castle and Grounds"', page)
        self.assertNotIn("Angielska nazwa", pages.set_page(make_set("1", 5), [], "https://example.org"))


if __name__ == "__main__":
    unittest.main()
