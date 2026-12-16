"""Recommended ages, LEGO.com reference prices and planned retirement dates
from the Brickset API v3.

Needs a free API key (https://brickset.com/tools/webservices/requestkey)
in the BRICKSET_API_KEY environment variable. Only getSets calls count
towards the daily limit; one call returns up to 500 sets, so a full
refresh for 2020+ takes a few dozen calls.
"""
import csv
import datetime as dt
import json
import os
import time
import urllib.parse

from .net import fetch

API_URL = "https://brickset.com/api/v3.asmx/getSets"
PAGE_SIZE = 500
FIELDS = ["set_num", "age_min", "age_max", "lego_de_eur", "exit_date"]


def parse_sets(payload: bytes) -> tuple[list[dict], int]:
    data = json.loads(payload)
    if data.get("status") != "success":
        raise RuntimeError(f"Brickset error: {data.get('message', data)}")
    rows = []
    for s in data.get("sets", []):
        if s.get("numberVariant", 1) != 1:
            continue
        age = s.get("ageRange") or {}
        lego_de = (s.get("LEGOCom") or {}).get("DE") or {}
        rows.append({
            "set_num": s["number"],
            "age_min": age.get("min") or "",
            "age_max": age.get("max") or "",
            "lego_de_eur": lego_de.get("retailPrice") or "",
            "exit_date": (s.get("exitDate") or "")[:10],  # when LEGO retires the set, as known or expected
        })
    return rows, int(data.get("matches", 0))


def fetch_year(api_key: str, year: int) -> list[dict]:
    rows, page = [], 1
    while True:
        params = json.dumps({"year": str(year), "pageSize": PAGE_SIZE, "pageNumber": page})
        query = urllib.parse.urlencode({"apiKey": api_key, "userHash": "", "params": params})
        batch, matches = parse_sets(fetch(f"{API_URL}?{query}"))
        rows += batch
        if page * PAGE_SIZE >= matches or not batch:
            return rows
        page += 1


# The site is rebuilt several times a day, but Brickset allows only about 100 getSets
# calls a day and a full refresh takes a couple of dozen, so a cached copy younger
# than this is reused instead of downloading again.
MAX_AGE_HOURS = 20


def count_rows(path: str) -> int:
    with open(path, newline="", encoding="utf-8") as f:
        return sum(1 for _ in csv.DictReader(f))


def download(path: str, min_year: int = 2020, max_age_hours: float = MAX_AGE_HOURS) -> tuple[int, str] | None:
    """Returns (number of sets, how they were obtained), or None when no API key is configured.

    A fresh cached file is reused; when the API fails (e.g. the daily limit is
    exceeded) an older cached file is kept so the site still builds.
    """
    api_key = os.environ.get("BRICKSET_API_KEY")
    if not api_key:
        return None
    cached = os.path.exists(path)
    if cached and time.time() - os.path.getmtime(path) < max_age_hours * 3600:
        return count_rows(path), "cached"
    try:
        rows = []
        for year in range(min_year, dt.date.today().year + 2):  # next year's sets are announced early
            rows += fetch_year(api_key, year)
    except Exception as e:  # noqa: BLE001 - any API or network failure
        if not cached:
            raise
        return count_rows(path), f"stale cache kept ({e})"
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows), "downloaded"


def load(path: str) -> dict[str, dict]:
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {r["set_num"]: r for r in csv.DictReader(f)}
