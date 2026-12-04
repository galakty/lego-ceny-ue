import unittest

from lego_prices import indexnow

SITEMAP = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           "<url><loc>https://klockownik.pl/</loc><lastmod>2026-12-04</lastmod></url>"
           "<url><loc>https://klockownik.pl/zestaw/60510/</loc><lastmod>2026-11-20</lastmod></url>"
           "<url><loc>https://klockownik.pl/zestaw/75313/</loc><lastmod>2026-12-04</lastmod></url></urlset>\n")


class IndexNowTest(unittest.TestCase):
    def test_only_pages_changed_in_the_last_build(self):
        self.assertEqual(indexnow.changed_urls(SITEMAP), ["https://klockownik.pl/", "https://klockownik.pl/zestaw/75313/"])
        self.assertEqual(indexnow.changed_urls("<urlset></urlset>"), [])

    def test_payload_points_to_the_key_file(self):
        body = indexnow.payload(["https://klockownik.pl/"])
        self.assertEqual(body["host"], "klockownik.pl")
        self.assertEqual(body["keyLocation"], f"https://klockownik.pl/{indexnow.KEY}.txt")
        self.assertEqual(body["key"], indexnow.KEY)


if __name__ == "__main__":
    unittest.main()
