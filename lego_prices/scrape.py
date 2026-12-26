"""Fetches current prices for the (set, shop) pairs in data/products.csv
and appends them to the history in data/prices.csv."""
import csv
import datetime as dt
import glob
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from .fx import load_rates, to_pln
from .net import fetch
from .price_parser import (extract_offer, magento_name, magento_offer, magento_query_url, named_set, page_title,
                           product_name)

IN_ACTIONS = os.environ.get("GITHUB_ACTIONS") == "true"


def warn(msg: str) -> None:
    # In GitHub Actions, warnings become run annotations, visible without opening the logs.
    print(f"::warning::{msg}" if IN_ACTIONS else f"! {msg}", file=sys.stdout if IN_ACTIONS else sys.stderr)


FIELDS = ["date", "set_num", "shop", "price", "currency", "in_stock",
          "price_pln", "shipping_pln", "total_pln", "url"]


def load_shops(path: str) -> dict[str, dict]:
    with open(path, encoding="utf-8") as f:
        return {s["id"]: s for s in json.load(f)["shops"]}


def shipping_pln(shop: dict, price: float, rates: dict[str, float]) -> float | None:
    if shop["shipping_to_pl"] is None:
        return None
    free_from = shop.get("free_shipping_from")
    cost = 0.0 if free_from is not None and price >= free_from else shop["shipping_to_pl"]
    return to_pln(cost, shop["currency"], rates)


def build_row(date: str, set_num: str, shop: dict, url: str, offer, rates) -> dict:
    price_pln = to_pln(offer.price, offer.currency, rates)
    ship = shipping_pln(shop, offer.price, rates) if shop["ships_to_pl"] else None
    total = round(price_pln + ship, 2) if ship is not None else None
    return {
        "date": date, "set_num": set_num, "shop": shop["id"],
        "price": offer.price, "currency": offer.currency,
        "in_stock": "" if offer.in_stock is None else int(offer.in_stock),
        "price_pln": price_pln,
        "shipping_pln": "" if ship is None else ship,
        "total_pln": "" if total is None else total,
        "url": url,
    }


def save_rows(path: str, rows: list[dict]) -> None:
    """Appends rows; a rerun on the same day replaces that day's entries."""
    existing = []
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            existing = list(csv.DictReader(f))
    new_keys = {(r["date"], r["set_num"], r["shop"]) for r in rows}
    kept = [r for r in existing if (r["date"], r["set_num"], r["shop"]) not in new_keys]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(kept + rows)


NAME_FIELDS = ["set_num", "shop", "name"]


def save_names(path: str, names: dict[tuple[str, str], str]) -> None:
    """Product names as the shops write them (Polish, unlike the catalog), keyed by (set, shop).
    Names from earlier runs stay, so a sold-out set keeps its name."""
    merged = {}
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            merged = {(r["set_num"], r["shop"]): r["name"] for r in csv.DictReader(f)}
    merged.update(names)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(NAME_FIELDS)
        w.writerows((*key, name) for key, name in sorted(merged.items()))


def drop_wrong_history(path: str, moved: set[tuple[str, str]]) -> int:
    """Removes the saved prices of pages that turned out to sell another set; `moved` holds (set number we
    filed the page under, URL). Returns the number of removed rows."""
    if not moved or not os.path.exists(path):
        return 0
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    kept = [r for r in rows if (r["set_num"], r["url"]) not in moved]
    if len(kept) < len(rows):
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(kept)
    return len(rows) - len(kept)


def one_row_per_offer(rows: list[dict], moved: set[tuple[str, str]]) -> list[dict]:
    """A page moved to another set may meet that set's own page in the same shop: the own page wins."""
    moved_urls = {url for _, url in moved}
    best: dict[tuple[str, str], dict] = {}
    for r in sorted(rows, key=lambda r: r["url"] in moved_urls):  # own pages first; the sort keeps the order otherwise
        best.setdefault((r["set_num"], r["shop"]), r)
    return list(best.values())


def _key(p: dict) -> dict:
    return {"set_num": p["set_num"], "shop": p["shop"]}


def save_report(path: str, report: list[dict]) -> None:
    """Status of the last run for each set-shop pair, for quick diagnosis."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["set_num", "shop", "status", "detail"], extrasaction="ignore")
        w.writeheader()
        w.writerows(report)


def load_products(data_dir: str) -> list[dict]:
    """Hand-picked products.csv plus the per-shop lists found by `discover`; the first URL per (set, shop) wins."""
    paths = [os.path.join(data_dir, "products.csv")] + sorted(glob.glob(os.path.join(data_dir, "discovered", "*.csv")))
    products, seen = [], set()
    for path in paths:
        with open(path, newline="", encoding="utf-8") as f:
            for p in csv.DictReader(f):
                if (p["set_num"], p["shop"]) not in seen:
                    seen.add((p["set_num"], p["shop"]))
                    products.append(p)
    return products


def scrape_product(p: dict, shop: dict, today: str, rates: dict) -> tuple[dict | None, dict]:
    """Returns (price row or None, report row) for one product page. The report also carries the product
    name and, when the page sells another set than its address says, that set's number as "moved_to"."""
    graphql = shop.get("magento_graphql")  # shops whose pages hold no price: ask their API instead
    try:
        html = fetch(magento_query_url(graphql, p["url"]) if graphql else p["url"]).decode("utf-8", errors="replace")
        offer = magento_offer(html) if graphql else extract_offer(html)
    except Exception as e:  # network error, block, 404
        return None, {**_key(p), "status": "error", "detail": str(e)}
    debug_dir = os.environ.get("DEBUG_HTML_DIR")
    if debug_dir:
        os.makedirs(debug_dir, exist_ok=True)
        with open(os.path.join(debug_dir, f"{p['set_num']}_{p['shop']}.html"), "w", encoding="utf-8") as f:
            f.write(html)
    if offer is None:
        detail = "product not listed in the shop's API" if graphql else f"page: {page_title(html)!r}, {len(html)} chars"
        return None, {**_key(p), "status": "no_price", "detail": f"price not found ({detail})"}
    name = magento_name(html) if graphql else product_name(html)
    moved_to = named_set(name, p["set_num"])
    set_num = moved_to or p["set_num"]
    try:
        row = build_row(today, set_num, shop, p["url"], offer, rates)
    except KeyError as e:  # currency missing from the exchange rates (e.g. NBP was down)
        return None, {**_key(p), "status": "error", "detail": f"no exchange rate for {e}"}
    detail = f"{offer.price} {offer.currency}" + (f", page sells {moved_to}" if moved_to else "")
    return row, {**_key(p), "status": "ok", "detail": detail, "name": name, "moved_to": moved_to, "url": p["url"]}


RETRY_PAUSE = 60.0   # seconds before the second pass over failed pages, so a shop that hiccupped can recover
RETRY_GIVE_UP = 10   # stop the second pass when this many retries in a row fail: the shop is down or blocking us


def is_transient(detail: str) -> bool:
    """Errors worth a second try: timeouts, dropped connections, rate limits and server errors.
    A 403 or 404 usually stays the same on a retry, so those pages are not fetched again."""
    if detail.startswith("HTTP Error "):
        code = detail[len("HTTP Error "):].split(":")[0]
        return code == "429" or code.startswith("5")
    return not detail.startswith("no exchange rate")


MOVED_MAX_SHARE = 0.10  # more pages "selling another set" than this means the shop's names mislead us, not the addresses


def undo_moves(rows: list[dict], report: list[dict], shop_id: str) -> None:
    """Files every price under the set from the address again when too many of the shop's names disagree with it."""
    moved = {r["url"]: r for r in report if r.get("moved_to")}
    if len(moved) <= max(5, MOVED_MAX_SHARE * len(report)):
        return
    warn(f"{shop_id}: {len(moved)}/{len(report)} names give another set number, trusting the addresses")
    for row in rows:
        if row["url"] in moved:
            row["set_num"] = moved[row["url"]]["set_num"]
    for r in moved.values():
        r["moved_to"], r["name"] = None, ""


def scrape_shop(products: list[dict], shop: dict, today: str, rates: dict, delay: float,
                retry_pause: float = RETRY_PAUSE) -> tuple[list, list]:
    rows, report = [], []

    failed = []  # (report index, product) of pages that failed in a way a retry may fix
    for p in products:
        started = time.monotonic()
        row, rep = scrape_product(p, shop, today, rates)
        report.append(rep)
        if row:
            rows.append(row)
        elif rep["status"] == "error" and is_transient(rep["detail"]):
            failed.append((len(report) - 1, p))
        print(f"{p['set_num']} @ {p['shop']}: {rep['status']} {rep['detail']}")
        # `delay` is the gap between the starts of two requests to the shop, so slow pages do not add to it
        time.sleep(max(0.0, delay - (time.monotonic() - started)))

    # second pass: single timeouts are common (Planeta Klocków lost 150-200 pages a day to them in Nov 2026)
    retried = recovered = 0
    if failed:
        time.sleep(retry_pause)
        streak = 0
        for i, p in failed:
            if streak >= RETRY_GIVE_UP:
                break
            row, rep = scrape_product(p, shop, today, rates)
            retried += 1
            if row:
                rows.append(row)
                report[i] = rep
                recovered += 1
                streak = 0
            else:
                streak += 1
            print(f"retry {p['set_num']} @ {p['shop']}: {rep['status']} {rep['detail']}")
            time.sleep(delay)
    undo_moves(rows, report, shop["id"])
    ok = len(rows)
    errors = [r["detail"] for r in report if r["status"] != "ok"]
    retry_note = f", recovered {recovered}/{retried} on retry" if retried else ""
    msg = f"{shop['id']}: {ok}/{len(products)} prices{retry_note}" + (f", e.g. {errors[0][:120]}" if errors else "")
    (notice if ok else warn)(msg)
    return rows, report


def notice(msg: str) -> None:
    print(f"::notice::{msg}" if IN_ACTIONS else msg)


def main(data_dir: str = "data", delay: float = 2.0) -> int:
    shops = load_shops(os.path.join(data_dir, "shops.json"))
    rates = load_rates(os.path.join(data_dir, "fx_rates.json"))
    today = dt.date.today().isoformat()
    by_shop: dict[str, list[dict]] = {}
    report = []
    for p in load_products(data_dir):
        if p["shop"] in shops:
            by_shop.setdefault(p["shop"], []).append(p)
        else:
            warn(f"unknown shop {p['shop']}")
            report.append({**_key(p), "status": "error", "detail": "unknown shop"})

    # one thread per shop: each shop still gets one request every `delay` seconds
    rows = []
    with ThreadPoolExecutor(max_workers=max(1, len(by_shop))) as pool:
        futures = [pool.submit(scrape_shop, products, shops[shop_id], today, rates, delay)
                   for shop_id, products in by_shop.items()]
        for future in futures:
            shop_rows, shop_report = future.result()
            rows += shop_rows
            report += shop_report

    moved = {(r["set_num"], r["url"]) for r in report if r.get("moved_to")}
    history = os.path.join(data_dir, "prices.csv")
    removed = drop_wrong_history(history, moved)
    if moved:
        notice(f"{len(moved)} pages sell another set than their address says, {removed} old prices removed, "
               f"e.g. {', '.join(sorted(n for n, _ in moved)[:5])}")
    rows = one_row_per_offer(rows, moved)
    save_rows(history, rows)
    save_names(os.path.join(data_dir, "shop_names.csv"),
               {(r["moved_to"] or r["set_num"], r["shop"]): r["name"] for r in report if r.get("name")})
    save_report(os.path.join(data_dir, "last_run.csv"), report)
    notice(f"Saved {len(rows)} prices, failures: {sum(r['status'] != 'ok' for r in report)}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
