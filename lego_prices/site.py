"""Builds the static site: copies the template and writes site/data/sets.json
from the catalog, Brickset ages and the price history."""
import csv
import datetime as dt
import json
import os
import shutil
from collections import defaultdict
import base64
import re
from urllib.parse import quote

from . import affiliates, brickset, catalog, deals, fx, names, pages
from .scrape import load_shops

TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "site_template")


def _num(value: str) -> float | None:
    return float(value) if value not in ("", None) else None


def load_prices(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def shop_link(url: str, shop: dict) -> str:
    """Product URL wrapped in the shop's affiliate deeplink, when the shop has one.
    In affiliate_link, {url} is the URL-encoded product URL, {url_b64} the Base64 one and {url_b64url} the
    URL-safe Base64 one without padding (both webePartners). affiliate_url_params is added to the product URL
    before it is encoded. {pid} is the shop's product id, the first group of the affiliate_pid regex on the URL;
    a URL without one stays plain, since the network sends such links to the shop's home page."""
    template = shop.get("affiliate_link")
    if not template:
        return url
    pid = ""
    if "{pid}" in template:
        found = re.search(shop.get("affiliate_pid", r"$^"), url)
        if not found:
            return url
        pid = found.group(1)
    target = url
    if shop.get("affiliate_url_params"):
        target += ("&" if "?" in url else "?") + shop["affiliate_url_params"]
    b64 = base64.b64encode(target.encode()).decode()
    b64url = base64.urlsafe_b64encode(target.encode()).decode().rstrip("=")
    return (template.replace("{url}", quote(target, safe="")).replace("{url_b64url}", b64url)
            .replace("{url_b64}", quote(b64, safe="")).replace("{pid}", pid))


def is_sponsored(url: str, shop: dict) -> bool:
    return shop_link(url, shop) != url


def affiliate_fields(url: str, shop: dict) -> dict:
    """Offer link fields. url is always the plain product URL; a shop with an affiliate deeplink adds it as aff.
    Pages put url in href and aff in data-aff, and a script swaps them only when a person clicks (see
    analytics.js), so crawlers that open every link on a page land on the shop without counting as affiliate
    clicks: a pile of clicks with no sales looks like fraud to the network."""
    aff = shop_link(url, shop)
    return {"url": url, "aff": aff, "sponsored": True} if aff != url else {"url": url, "sponsored": False}


MAX_OFFER_AGE_DAYS = 3  # a page that failed for longer (removed product, blocked shop) no longer proves the price


def latest_offers(prices: list[dict], shops: dict[str, dict]) -> dict[str, list[dict]]:
    """Newest price per (set, shop), cheapest first by total cost (or price when shipping is unknown).
    Shops whose newest offer is sold out, or older than MAX_OFFER_AGE_DAYS before the last scrape, are left out."""
    last = max((r["date"] for r in prices), default=None)
    oldest = (dt.date.fromisoformat(last) - dt.timedelta(days=MAX_OFFER_AGE_DAYS)).isoformat() if last else ""
    newest: dict[tuple[str, str], dict] = {}
    for row in prices:
        key = (row["set_num"], row["shop"])
        if key not in newest or row["date"] > newest[key]["date"]:
            newest[key] = row
    offers = defaultdict(list)
    for (set_num, shop_id), row in newest.items():
        if row["in_stock"] == "0":  # a sold-out offer is no real price, so it never shows or counts as cheapest
            continue
        if row["date"] < oldest:
            continue
        shop = shops.get(shop_id, {})
        offers[set_num].append({
            "shop": shop.get("name", shop_id),
            "country": shop.get("country", ""),
            "ships_to_pl": shop.get("ships_to_pl"),
            "price": float(row["price"]),
            "currency": row["currency"],
            "pln": float(row["price_pln"]),
            "shipping": _num(row["shipping_pln"]),
            "total": _num(row["total_pln"]),
            "in_stock": None if row["in_stock"] == "" else row["in_stock"] == "1",
            **affiliate_fields(row["url"], shop),
            "date": row["date"],
        })
    for lst in offers.values():
        lst.sort(key=lambda o: o["total"] if o["total"] is not None else o["pln"])
    return offers


def price_history(prices: list[dict]) -> dict[str, list[list]]:
    """Lowest PLN price per set and day, across shops, counting only offers not marked as sold out."""
    best: dict[str, dict[str, float]] = defaultdict(dict)
    for row in prices:
        if row["in_stock"] == "0":
            continue
        pln = float(row["price_pln"])
        day = best[row["set_num"]]
        day[row["date"]] = min(pln, day.get(row["date"], pln))
    return {s: sorted([d, p] for d, p in days.items()) for s, days in best.items()}


def build_sets(sets: list[dict], ages: dict[str, dict], offers, history, polish: dict[str, str] | None = None) -> list[dict]:
    latest = max((h[-1][0] for h in history.values() if h), default=None)
    out = []
    for s in sets:
        age = ages.get(s["set_num"], {})
        out.append({
            "num": s["set_num"],
            "name": s["name"],
            "name_pl": (polish or {}).get(s["set_num"]),  # what people see; filters keep matching the English name
            "year": s["year"],
            "pieces": s["num_parts"],
            "theme": s["theme"],
            "img": s["img_url"],
            "age_min": int(age["age_min"]) if age.get("age_min") else None,
            "age_max": int(age["age_max"]) if age.get("age_max") else None,
            "lego_de_eur": _num(age.get("lego_de_eur", "")),
            "exit_date": age.get("exit_date") or None,
            "offers": offers.get(s["set_num"], []),
            "history": history.get(s["set_num"], []),
            "low_30d": deals.lowest_recent(history.get(s["set_num"], []), latest),
            "low_ever": deals.lowest_ever(history.get(s["set_num"], []), latest),
            "week_ago": deals.price_week_ago(history.get(s["set_num"], []), latest),
        })
    return out


def browser_set(s: dict) -> dict:
    """A set as the browser search gets it: without the price history (only the detail view draws it, from its
    own file) and without empty fields, which the scripts read as missing anyway. The full list was 4.9 MB."""
    out = {k: v for k, v in s.items() if k not in ("history", "offers") and v is not None and v != ""}
    if s["offers"]:
        out["offers"] = [{k: v for k, v in o.items() if k != "date" and v is not None} for o in s["offers"]]
    return out


def write_browser_data(payload: list[dict], data_dir: str) -> None:
    """sets.json holds the priced sets, which the home page shows first and the gift finder uses; sets-more.json
    the rest, which the search loads afterwards; history/<num>.json one set's lowest price per day."""
    os.makedirs(os.path.join(data_dir, "history"), exist_ok=True)

    def dump(data, *path):
        with open(os.path.join(data_dir, *path), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

    dump([browser_set(s) for s in payload if s["offers"]], "sets.json")
    dump([browser_set(s) for s in payload if not s["offers"]], "sets-more.json")
    for s in payload:
        if s["offers"] and len(s["history"]) >= 2:  # the detail view draws it for priced sets; a chart needs two days
            dump(s["history"], "history", f"{s['num']}.json")


def stats(payload: list[dict], page_count: int) -> str:
    with_age = sum(s["age_min"] is not None for s in payload)
    with_offers = sum(bool(s["offers"]) for s in payload)
    with_polish = sum(bool(s.get("name_pl")) for s in payload)
    return f"{len(payload)} sets, {with_age} with age, {with_polish} with a Polish name, {with_offers} with prices, {page_count} pages in sitemap"


def build(data_dir: str = "data", out_dir: str = "site") -> str:
    sets = catalog.load_catalog(os.path.join(data_dir, "sets.csv"))
    ages = brickset.load(os.path.join(data_dir, "brickset.csv"))
    prices = load_prices(os.path.join(data_dir, "prices.csv"))
    shops = load_shops(os.path.join(data_dir, "shops.json"))
    payload = build_sets(sets, ages, latest_offers(prices, shops), price_history(prices),
                         names.load(os.path.join(data_dir, "shop_names.csv"), {s["set_num"]: s["name"] for s in sets}))

    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    shutil.copytree(TEMPLATE_DIR, out_dir)
    write_browser_data(payload, os.path.join(out_dir, "data"))
    programs = affiliates.load(os.path.join(data_dir, "affiliates.json"))
    with open(os.path.join(out_dir, "config.js"), "w", encoding="utf-8") as f:
        # the browser search builds the same affiliate links as the static pages
        config = [{"key": key, **{k: a[k] for k in ("name", "search_url", "query_param", "params")}} for key, a in programs.items()]
        f.write(f"window.AFFILIATES = {json.dumps(config, ensure_ascii=False)};\n")
    try:
        eur_rate = fx.load_rates(os.path.join(data_dir, "fx_rates.json"), attempts=2)["EUR"]
    except Exception as exc:  # the deals page then skips the list price comparison
        print(f"No EUR rate from NBP: {exc}")
        eur_rate = None
    # shops that had a price in the history, named on the about page
    priced_shops = sorted({shops[r["shop"]]["name"] for r in prices if r["shop"] in shops})
    page_count = pages.build(payload, out_dir, os.environ.get("SITE_URL", pages.DEFAULT_SITE_URL), programs, eur_rate,
                             priced_shops)
    found = f"deals: {len(deals.below_list_price(payload, eur_rate))} below list price, {len(deals.price_drops(payload))} price drops, {len(deals.retiring(payload, dt.date.today()))} retiring"
    return f"{stats(payload, page_count)}; {found}"
