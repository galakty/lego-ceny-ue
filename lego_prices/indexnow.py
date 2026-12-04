"""Tells Bing, Yandex, Seznam and other IndexNow search engines which pages changed today, right after
a deploy, so they recrawl them sooner. Google does not use IndexNow; it reads the sitemap.
The key is public by design: search engines check it against the key file the site serves."""
import json
import re
import urllib.request
from urllib.parse import urlparse

from .net import fetch

KEY = "ade4be6867f03d27c2342e6ef547fc8e"
KEY_FILE = f"{KEY}.txt"
ENDPOINT = "https://api.indexnow.org/indexnow"
MAX_URLS = 10_000  # IndexNow limit per request

_URL = re.compile(r"<url><loc>([^<]+)</loc><lastmod>([^<]+)</lastmod></url>")


def changed_urls(sitemap: str) -> list[str]:
    """URLs whose lastmod is the newest date in the sitemap, i.e. the pages the last build changed."""
    entries = [(loc.replace("&amp;", "&"), mod) for loc, mod in _URL.findall(sitemap)]
    if not entries:
        return []
    newest = max(mod for _, mod in entries)
    return [loc for loc, mod in entries if mod == newest][:MAX_URLS]


def payload(urls: list[str]) -> dict:
    host = urlparse(urls[0]).netloc
    return {"host": host, "key": KEY, "keyLocation": f"https://{host}/{KEY_FILE}", "urlList": urls}


def submit(site_url: str) -> str:
    sitemap = fetch(f"{site_url.rstrip('/')}/sitemap.xml").decode("utf-8")
    urls = changed_urls(sitemap)
    if not urls:
        return "IndexNow: no URLs in the sitemap"
    req = urllib.request.Request(ENDPOINT, data=json.dumps(payload(urls)).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=60) as resp:  # 200/202 = accepted; errors raise HTTPError
        return f"IndexNow: submitted {len(urls)} URLs, HTTP {resp.status}"
