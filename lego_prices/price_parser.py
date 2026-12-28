"""Extracts price and availability from a product page.

Most shops embed product data as JSON-LD (schema.org Product/Offer),
so one parser works for many shops. As a fallback we read the
product:price:amount / og:price:amount meta tags, then schema.org
microdata (itemprop="price"), which Shoper shops use.
"""
import json
import re
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlencode, urlparse


@dataclass
class Offer:
    price: float
    currency: str
    in_stock: bool | None


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.jsonld: list[str] = []
        self.meta: dict[str, str] = {}
        self._in_jsonld = False
        self._buf: list[str] = []
        self.microdata: dict[str, str] = {}
        self._itemprop_text: str | None = None  # itemprop whose value is the element's text

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._in_jsonld, self._buf = True, []
        elif tag == "meta":
            key = a.get("property") or a.get("name") or a.get("itemprop")
            if key and a.get("content"):
                self.meta.setdefault(key.lower(), a["content"])
        prop = (a.get("itemprop") or "").lower()
        if prop in ("price", "pricecurrency", "availability") and prop not in self.microdata:
            value = a.get("content") or a.get("href")
            if value:
                self.microdata[prop] = value
            else:
                self._itemprop_text = prop

    def handle_data(self, data):
        if self._in_jsonld:
            self._buf.append(data)
        elif self._itemprop_text and data.strip():
            self.microdata.setdefault(self._itemprop_text, data.strip())
            self._itemprop_text = None

    def handle_endtag(self, tag):
        if tag == "script" and self._in_jsonld:
            self.jsonld.append("".join(self._buf))
            self._in_jsonld = False


def _parse_price(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = re.sub(r"[^\d,.]", "", str(value))
    if not s:
        return None
    # "1.299,99" -> 1299.99 ; "1,299.99" -> 1299.99 ; "1299,99" -> 1299.99
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _walk(node):
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)
    elif isinstance(node, dict):
        yield node
        for key in ("@graph", "offers", "mainEntity", "itemOffered", "object"):
            if key in node:
                yield from _walk(node[key])


def _offer_from_jsonld(blocks: list[str]) -> Offer | None:
    for raw in blocks:
        try:
            data = json.loads(raw.strip())
        except json.JSONDecodeError:
            continue
        for node in _walk(data):
            types = node.get("@type", "")
            types = types if isinstance(types, list) else [types]
            if not any(t in ("Offer", "AggregateOffer") for t in types):
                continue
            price = _parse_price(node.get("price", node.get("lowPrice")))
            currency = node.get("priceCurrency")
            if price is None or not currency:
                continue
            availability = str(node.get("availability", ""))
            in_stock = None
            if availability:
                in_stock = "InStock" in availability or "LimitedAvailability" in availability
            return Offer(price, currency.upper(), in_stock)
    return None


_AMAZON_PRICE = re.compile(r'id="(?:corePrice_feature_div|corePriceDisplay_desktop_feature_div|apex_desktop)".*?<span class="a-offscreen">([^<]+)</span>', re.S)
_CURRENCY_SIGNS = {"€": "EUR", "zł": "PLN", "kr": "SEK", "£": "GBP"}


def _amazon_offer(html: str) -> Offer | None:
    m = _AMAZON_PRICE.search(html)
    if not m:
        return None
    text = m.group(1).replace("\xa0", " ")
    currency = next((code for sign, code in _CURRENCY_SIGNS.items() if sign in text), None)
    price = _parse_price(text)
    if price is None or currency is None:
        return None
    in_stock = None
    if 'id="availability"' in html:
        in_stock = 'id="add-to-cart-button"' in html
    return Offer(price, currency, in_stock)


# Magento PWA shops (Świat Książki) render the product page in the browser: the HTML has no price,
# so we ask the shop's GraphQL API for the product behind the page's URL key.
_MAGENTO_QUERY = ('{products(filter:{url_key:{eq:%s}}){items{name stock_status '
                  'price_range{minimum_price{final_price{value currency}}}}}}')


def magento_query_url(endpoint: str, product_url: str) -> str:
    """GET URL of the GraphQL query for one product page, e.g. /lego-city-60491-7626003-zabawki.html."""
    url_key = urlparse(product_url).path.strip("/").removesuffix(".html")
    return f"{endpoint}?{urlencode({'query': _MAGENTO_QUERY % json.dumps(url_key)})}"


def magento_offer(body: str) -> Offer | None:
    """Offer from the GraphQL answer; None when the shop no longer lists the product (it then stays in
    the sitemap, but the API returns no item) or the answer has no price."""
    try:
        items = json.loads(body)["data"]["products"]["items"]
        price = items[0]["price_range"]["minimum_price"]["final_price"]
    except (ValueError, KeyError, IndexError, TypeError):
        return None
    value = _parse_price(price.get("value"))
    if value is None:
        return None
    status = items[0].get("stock_status")
    return Offer(value, (price.get("currency") or "PLN").upper(), None if status is None else status == "IN_STOCK")


def magento_name(body: str) -> str:
    """Product name from the GraphQL answer, or ""."""
    try:
        return re.sub(r"\s+", " ", json.loads(body)["data"]["products"]["items"][0]["name"]).strip()
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return ""


def page_title(html: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    return re.sub(r"\s+", " ", m.group(1)).strip()[:80] if m else ""


_H1 = re.compile(r"<h1[^>]*>(.*?)</h1>", re.S | re.I)


def product_name(html: str) -> str:
    """Name of the product the page sells: JSON-LD Product, then the first <h1>, then <title>."""
    c = _Collector()
    c.feed(html)
    for raw in c.jsonld:
        try:
            data = json.loads(raw.strip())
        except json.JSONDecodeError:
            continue
        for node in _walk(data):
            types = node.get("@type", "")
            if "Product" in (types if isinstance(types, list) else [types]) and isinstance(node.get("name"), str):
                return re.sub(r"\s+", " ", unescape(node["name"])).strip()
    m = _H1.search(html)
    text = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip() if m else ""
    return text or unescape(page_title(html))


_SET_NUMBER = re.compile(r"(?<!\d)\d{5}(?!\d)")


def named_set(name: str, set_num: str) -> str | None:
    """Number of the set the product name is about, when it is clearly not `set_num`; None otherwise.
    Shops reuse old addresses: the page behind ".../lego-71872-..." may sell set 71871. Only five-digit
    numbers are compared, since four digits in a name are often a year or a piece count."""
    found = set(_SET_NUMBER.findall(name))
    if not _SET_NUMBER.fullmatch(set_num) or set_num in found or len(found) != 1:
        return None
    return found.pop()


# Neonet leaves "availability" out of its JSON-LD offer when a product is discontinued ("Produkt wycofany"),
# but its page state still says so: the main product is the only one listed with its producerCode.
_NEONET_STATUS = re.compile(r'"availabilityStatus":"(\w+)","producerCode"')


def extract_offer(html: str) -> Offer | None:
    c = _Collector()
    c.feed(html)
    offer = _offer_from_jsonld(c.jsonld) or _amazon_offer(html)
    if offer:
        if offer.in_stock is None and (m := _NEONET_STATUS.search(html)):
            offer.in_stock = m.group(1) == "Available"
        return offer
    for prefix in ("product:price", "og:price"):
        price = _parse_price(c.meta.get(f"{prefix}:amount"))
        currency = c.meta.get(f"{prefix}:currency")
        if price is not None and currency:
            return Offer(price, currency.upper(), None)
    md = c.microdata
    price = _parse_price(md.get("price"))
    if price is not None and md.get("pricecurrency"):
        availability = md.get("availability", "").lower()
        in_stock = None if not availability else "instock" in availability or "limitedavailability" in availability
        return Offer(price, md["pricecurrency"].upper(), in_stock)
    return None
