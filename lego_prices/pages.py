"""Static, crawlable pages for search engines: one page per set, plus landing
pages per child's age, per theme and per piece count range, and a sitemap.

The interactive search on the home page is rendered in the browser, which search
engines index poorly, so every set and every common search also gets a plain HTML page.
"""
import datetime as dt
import html
import json
import math
import os
import re
import unicodedata
from urllib.parse import urlencode

from . import deals, indexnow
from .affiliates import search_links

DEFAULT_SITE_URL = "https://klockownik.pl"
SITE_NAME = "Klockownik"
RETIRING_PATH = "wycofywane/"
MONTHS = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień", "wrzesień",
          "październik", "listopad", "grudzień"]
LIST_LIMIT = 120  # sets per landing page; the full list is one click away in the search
AGES = range(2, 15)
PIECE_RANGES = [  # (slug, title, min, max)
    ("do-250", "LEGO do 250 klocków", None, 250),
    ("250-500", "LEGO od 250 do 500 klocków", 250, 500),
    ("500-1000", "LEGO od 500 do 1000 klocków", 500, 1000),
    ("ponad-1000", "LEGO powyżej 1000 klocków", 1000, None),
    ("ponad-2000", "LEGO powyżej 2000 klocków", 2000, None),
    ("ponad-3000", "LEGO powyżej 3000 klocków", 3000, None),
]
PIECE_COPY = {  # slug -> (lead, paragraphs under the list) for searches like "lego ponad 1000 klocków"
    "do-250": ("Małe zestawy LEGO do 250 klocków: szybkie budowanie na jedno popołudnie i tani prezent dla młodszych dzieci.",
               ("Zestawy do 250 klocków buduje się zwykle w 15–60 minut, więc to dobry wybór na pierwszy zestaw z małymi "
                "klockami, prezent do paczki na Mikołajki albo drobny upominek. Najczęściej kosztują kilkadziesiąt złotych.",)),
    "250-500": ("Zestawy LEGO od 250 do 500 klocków: popularny rozmiar na prezent dla dzieci w wieku 6–10 lat.",
                ("Zestaw z 250–500 klockami składa się w 1–3 godziny, a po złożeniu daje dużo zabawy: pojazdy, budynki "
                 "z wnętrzem, mechy Ninjago czy statki Star Wars. To najczęściej kupowany przedział na urodziny i święta.",)),
    "500-1000": ("Zestawy LEGO od 500 do 1000 klocków: większe modele na kilka wieczorów budowania, dla dzieci od około 8 lat i dorosłych.",
                 ("W tym przedziale są duże pojazdy Technic, zamki Harry Potter, statki Star Wars i pierwsze zestawy dla dorosłych. "
                  "Budowa zajmuje zwykle od 3 do 6 godzin, a cena za klocek jest często niższa niż w małych zestawach.",)),
    "ponad-1000": ("Duże zestawy LEGO powyżej 1000 klocków: modele kolekcjonerskie, samochody Technic, zamki i statki, "
                   "które buduje się przez kilka dni.",
                   ("Zestawy z ponad 1000 klockami to zwykle modele dla dorosłych i nastolatków (oznaczenia 12+, 16+ i 18+) z serii "
                    "Icons, Technic, Star Wars, Harry Potter i Ideas. Budowa trwa od kilku do kilkunastu godzin, więc to dobry "
                    "prezent na święta dla kogoś, kto lubi długie projekty.",
                    "Duże zestawy LEGO często tanieją o kilkanaście procent w promocjach, dlatego przy każdym pokazujemy cenę za klocek "
                    "i najniższą cenę z ostatnich 30 dni. Dzięki temu od razu widać, czy dzisiejsza cena to okazja.")),
    "ponad-2000": ("Bardzo duże zestawy LEGO powyżej 2000 klocków: flagowe modele kolekcjonerskie Icons, Technic, Star Wars i Harry Potter.",
                   ("Zestawy z ponad 2000 klockami to największe modele LEGO: supersamochody Technic w skali 1:8, statki z serii Ultimate "
                    "Collector Series, zamki i budowle z filmów. Budowa zajmuje zwykle kilkanaście godzin, a gotowy model ma "
                    "często ponad pół metra długości.",
                    "Takie zestawy kosztują zwykle kilkaset do kilku tysięcy złotych, więc różnica cen między sklepami potrafi "
                    "sięgać kilkuset złotych. Ceny porównujemy codziennie i pokazujemy historię najniższej ceny.")),
    "ponad-3000": ("Największe zestawy LEGO powyżej 3000 klocków: rekordowe modele, które buduje się przez kilka dni lub tygodni.",
                   ("Zestawy z ponad 3000 klockami to wyjątkowe modele dla dorosłych (18+): Minas Tirith, Zamek Hogwart, Sokół Millennium, "
                    "Titanic czy Koloseum. Budowa trwa od kilkunastu do kilkudziesięciu godzin, a gotowy model zajmuje dużą półkę.",
                    "Przy tak drogich zestawach warto poczekać na dobrą cenę. Na stronie każdego zestawu znajdziesz wykres najniższej "
                    "ceny i najniższą cenę z 30 dni, a lista poniżej pokazuje cenę za klocek.")),
}
GIFT_PAGE_BUDGETS = [50, 100, 150, 200, 300, 500]  # PLN; /prezent/do-N-zl/ pages
GIFT_COPY = {  # budget -> paragraph under the list
    50: "Za 50 zł kupisz mały zestaw LEGO City, Friends, Ninjago, Minecraft czy Speed Champions. To dobry pomysł na prezent "
        "na Mikołajki, do paczki pod choinkę albo dla kolegi z klasy, gdy budżet jest ustalony z góry.",
    100: "Do 100 zł mieszczą się zestawy po 200–500 klocków: pojazdy City, domki Friends, mechy Ninjago, zestawy Minecraft "
         "i małe kwiaty LEGO dla dorosłych. To najpopularniejszy budżet na prezent dla dziecka w wieku 5–10 lat.",
    150: "Za 150 zł kupisz już średni zestaw LEGO: większy pojazd Technic, statek Star Wars, budynek City albo bukiet kwiatów LEGO. "
         "To dobry wybór na prezent świąteczny dla dziecka w wieku 6–12 lat.",
    200: "Do 200 zł znajdziesz zestawy po 400–1000 klocków: większe modele Technic, Harry Potter, Star Wars, Disney i Icons. "
         "Na prezent dla starszego dziecka albo dorosłego fana LEGO to zwykle najlepszy stosunek ceny do liczby klocków.",
    300: "Za 300 zł kupisz duży zestaw LEGO: samochód Technic, zamek, statek kosmiczny albo model dla dorosłych z serii Icons. "
         "To prezent na święta dla kogoś, kto lubi dłuższe budowanie.",
    500: "Do 500 zł mieszczą się duże zestawy kolekcjonerskie z ponad 1000 klocków: supersamochody Technic, budowle Architecture, "
         "statki Star Wars i duże modele Harry Potter. To prezent dla nastolatka albo dorosłego, który buduje od lat.",
}

e = html.escape


def slugify(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text.replace("ł", "l").replace("Ł", "L")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def pln(value: float) -> str:
    whole, frac = f"{value:,.2f}".split(".")
    return f"{whole.replace(',', ' ')},{frac} zł"


def plural(n: int, one: str, few: str, many: str) -> str:
    if n == 1:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def pieces_text(n: int) -> str:
    return f"{n} {plural(n, 'klocek', 'klocki', 'klocków')}"


def age_text(s: dict) -> str:
    if s["age_min"] is None:
        return ""
    return f"{s['age_min']}–{s['age_max']} lat" if s["age_max"] else f"{s['age_min']}+"


def month_text(iso_date: str) -> str:
    """"2026-12-31" -> "grudzień 2026"."""
    d = dt.date.fromisoformat(iso_date)
    return f"{MONTHS[d.month - 1]} {d.year}"


def age_title(age: int) -> str:
    return f"LEGO dla {age}-latka"


def age_about(age: int) -> tuple[str, ...]:
    """Text under the list on an age page, for searches like "lego dla 13 latka" or "klocki dla 2 latki"."""
    if age <= 3:
        tip = ("W tym wieku najlepsze są duże klocki LEGO DUPLO: łatwo je złapać, nie da się ich połknąć, a zestawy "
               "z pojazdami, zwierzętami i domkami uczą prostych zabaw w odgrywanie ról.")
    elif age <= 6:
        tip = ("To czas pierwszych zestawów z małymi klockami: LEGO City, Friends, Disney, Gabby's Dollhouse czy Bluey. "
               "Zestawy oznaczone 4+ mają większe elementy startowe i proste instrukcje, więc dziecko zbuduje je samo.")
    elif age <= 9:
        tip = ("Dzieci w tym wieku budują już samodzielnie zestawy po kilkaset klocków. Najczęściej wybierane serie to "
               "Ninjago, Star Wars, Minecraft, Harry Potter, City, Friends i Technic dla miłośników aut.")
    elif age <= 12:
        tip = ("Starsze dzieci chętnie składają większe modele: Technic z mechanizmami, statki Star Wars, zamki Harry Potter, "
               "Speed Champions czy Icons. Zestawy po 500–1000 klocków starczają na kilka wieczorów budowania.")
    else:
        tip = ("Nastolatki często sięgają już po zestawy dla dorosłych (18+): samochody Technic, budowle Architecture, "
               "kwiaty LEGO i duże modele z filmów. To dobry prezent dla chłopaka i dla dziewczyny, bo liczy się temat, nie płeć.")
    return (tip,
            f"Szukasz prezentu dla {age}-latka albo {age}-latki? Lista zawiera zestawy, które LEGO poleca dla dziecka w wieku "
            f"{age} {plural(age, 'roku', 'lat', 'lat')}, od tych z najlepszą ceną. Ceny w polskich sklepach sprawdzamy codziennie, "
            "a przy każdym zestawie widać najniższą cenę z 30 dni, więc łatwo trafisz na promocję.")


def best_cost(s: dict) -> float | None:
    if not s["offers"]:
        return None
    o = s["offers"][0]
    return o["total"] if o["total"] is not None else o["pln"]


AGE_SPAN = 3  # a "2+" Duplo set is technically fine for a 6-year-old, but not what a parent is looking for


def fits_age(s: dict, age: int) -> bool:
    return (s["age_min"] is not None and age - AGE_SPAN <= s["age_min"] <= age
            and (s["age_max"] is None or s["age_max"] >= age))


def in_range(s: dict, lo: int | None, hi: int | None) -> bool:
    return (lo is None or s["pieces"] >= lo) and (hi is None or s["pieces"] <= hi)


def ranked(sets: list[dict], age: int | None = None) -> list[dict]:
    """Sets with prices first, then (on age pages) those aimed closest to the age, then newest."""
    return sorted(sets, key=lambda s: (best_cost(s) is None, age - s["age_min"] if age is not None else 0, -s["year"], s["num"]))


def display_name(s: dict) -> str:
    """The Polish name when shops gave us one, else the catalog's English name."""
    return s.get("name_pl") or s["name"]


REBRICKABLE_SETS = "https://cdn.rebrickable.com/media/sets/"


def thumb(img: str, size: int) -> str:
    """Rebrickable's resized copy of a set photo, at most size x size pixels. The originals are up to 2400 px and
    about 2 MB, far too heavy for a phone; keep in sync with thumb in app.js and gift.js."""
    if not img.startswith(REBRICKABLE_SETS):
        return img
    return f"{img.replace(REBRICKABLE_SETS, 'https://cdn.rebrickable.com/media/thumbs/sets/', 1)}/{size}x{size}p.jpg"


def img_tag(img: str, alt: str, sizes: str, small: int = 250, large: int = 500, lazy: bool = True) -> str:
    """<img> that lets the browser pick the smaller or the larger thumbnail for the screen."""
    loading = ' loading="lazy"' if lazy else ""
    return (f'<img src="{e(thumb(img, large))}" srcset="{e(thumb(img, small))} {small}w, {e(thumb(img, large))} {large}w" '
            f'sizes="{sizes}" alt="{e(alt)}"{loading}>')


CARD_SIZES = "(max-width: 760px) 50vw, 240px"  # two cards a row on a phone, see .grid in style.css


def has_price(s: dict) -> bool:
    """A list page is worth indexing once one of its sets has a price (now or in the history)."""
    return bool(s["offers"] or s["history"])


NEW_SET_SINCE = 2025  # sets from this year on are searched by number even before we have a price. A fixed year on
# purpose: counted from today's date, thousands of pages would leave Google every 1 January
REGULAR_SET_NUM = re.compile(r"\d{4,5}")  # skips gear, books, keychains and promo codes in the catalog


def is_new_set(s: dict) -> bool:
    return bool(REGULAR_SET_NUM.fullmatch(s["num"])) and s["year"] >= NEW_SET_SINCE


def set_worth_indexing(s: dict) -> bool:
    """A set page goes to Google when it has a price, or when the set is new: people search new sets by number,
    and the page then points to the shop searches."""
    return has_price(s) or is_new_set(s)


def last_price_change(s: dict, default: str) -> str:
    """Day the lowest price last changed, so the sitemap lastmod moves only when the page content does."""
    history = s["history"]
    for i in range(len(history) - 1, 0, -1):
        if history[i][1] != history[i - 1][1]:
            return history[i][0]
    return history[0][0] if history else default


def set_path(s: dict) -> str:
    return f"zestaw/{s['num']}/"


def join_names(names: list[str]) -> str:
    """"A", "A i B", "A, B i C"."""
    return " i ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else "".join(names)


ADVENT_FIRST_YEAR = 2026  # the first year with an advent calendar page; its address stays valid in later years
ADVENT_FROM_MONTH = 9     # LEGO releases the year's advent calendars in September


def advent_year(today: dt.date) -> int:
    """Year of the newest LEGO advent calendars: until September those of the previous December."""
    return today.year if today.month >= ADVENT_FROM_MONTH else today.year - 1


def advent_season(today: dt.date) -> bool:
    return dt.date(today.year, ADVENT_FROM_MONTH, 1) <= today <= dt.date(today.year, 12, 24)


def quick_nav(root: str, today: dt.date | None = None) -> str:
    """Buttons to the seasonal pages right under the header, on every page."""
    today = today or dt.date.today()
    year = today.year
    bf = [(BLACK_FRIDAY_PATH, "🖤", f"Black Friday {year}")] if black_friday_season(today) else []
    xmas = [(CHRISTMAS_PATH, "🎄", "Prezent na święta")] if christmas_banner_season(today) else []
    # outside the advent calendar season the flowers take the place: grandparents' days, Valentine's, Women's and Mother's Day
    season = ((f"kalendarz-adwentowy-{year}/", "🎄", f"Kalendarze adwentowe {year}") if advent_season(today)
              else (FLOWERS_PATH, "💐", "Kwiaty LEGO"))
    links = bf + xmas + [(GIFT_FINDER_PATH, "✨", "Kreator prezentu"), season] + [
        (f"prezent/do-{b}-zl/", "🎁", f"Prezent do {b} zł") for b in deals.GIFT_BUDGETS] + [
        (RETIRING_PATH, "⏳", "Wycofywane wkrótce")]
    items = "".join(f'<a class="quick-btn{" quick-hot" if href in (BLACK_FRIDAY_PATH, CHRISTMAS_PATH) else ""}" href="{root}{href}">'
                    f'<span aria-hidden="true">{icon}</span> {e(label)}</a>' for href, icon, label in links)
    return f'<nav class="quick" aria-label="Na skróty"><div class="wrap">{items}</div></nav>'


def christmas_season(today: dt.date) -> bool:
    """Gift pages talk about Christmas from November until Christmas Eve, when people search "prezent na święta"."""
    return dt.date(today.year, 11, 1) <= today <= dt.date(today.year, 12, 24)


CHRISTMAS_PATH = "prezent-na-swieta/"
ORDER_BY_DAY = 18  # December; a safe last day to order online for delivery before Christmas Eve


def christmas_banner_season(today: dt.date) -> bool:
    """The Christmas banner and button take over from Black Friday and stay until Christmas Eve."""
    return christmas_season(today) and not black_friday_season(today)


def christmas_status(today: dt.date) -> str:
    eve = dt.date(today.year, 12, 24)
    days = (eve - today).days
    order = dt.date(today.year, 12, ORDER_BY_DAY)
    if days < 0:
        return "Święta już za nami. Ceny LEGO nadal sprawdzamy codziennie, więc łatwo znajdziesz zestaw na urodziny lub inną okazję."
    if days == 0:
        return "Dziś Wigilia! Na zamówienie z dostawą jest już za późno, ale ceny przydadzą się na zakupy po świętach."
    if not christmas_season(today):
        return f"Do Wigilii jeszcze dużo czasu ({days} {plural(days, 'dzień', 'dni', 'dni')}). Najniższe ceny LEGO są zwykle w listopadzie."
    left = f"Do Wigilii {plural(days, 'został', 'zostały', 'zostało')} {days} {plural(days, 'dzień', 'dni', 'dni')}."
    if today <= order:
        return f"{left} Zamów prezent najlepiej do {ORDER_BY_DAY} grudnia, żeby kurier zdążył przed świętami."
    return f"{left} Kurierzy mają teraz dużo paczek, więc przed zakupem sprawdź w sklepie termin dostawy."


def christmas_banner(root: str, today: dt.date) -> str:
    """Wide link to the Christmas gift hub for the home and deals pages, after Black Friday until Christmas Eve."""
    if not christmas_banner_season(today):
        return ""
    return (f'<a class="bf-banner xmas-banner" href="{root}{CHRISTMAS_PATH}"><strong>🎄 Prezent LEGO na święta {today.year}</strong> '
            f'<span>{e(christmas_status(today))} Zobacz pomysły na prezent w każdym budżecie →</span></a>')


def season_banner(root: str, today: dt.date) -> str:
    return black_friday_banner(root, today) or christmas_banner(root, today)


def faq_html(faq: list[tuple[str, str]], heading: str = "Najczęstsze pytania") -> str:
    return f"<h2>{e(heading)}</h2>" + "".join(f"<h3>{e(q)}</h3><p>{e(a)}</p>" for q, a in faq) if faq else ""


def faq_jsonld(faq: list[tuple[str, str]]) -> dict:
    return {"@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}


def see_also(root: str, links: list[tuple[str, str]]) -> str:
    """A line of internal links to related landing pages, so visitors and crawlers move between them."""
    items = " · ".join(f'<a href="{root}{href}">{e(label)}</a>' for label, href in links)
    return f'<p class="see-also"><strong>Zobacz też:</strong> {items}</p>' if links else ""


def count_text(n: int) -> str:
    return f"{n} {plural(n, 'zestaw', 'zestawy', 'zestawów')}"


def age_path(s: dict) -> tuple[str, str] | None:
    """(label, path) of the age page a set belongs on."""
    if s["age_min"] is None:
        return None
    if s["age_min"] >= 16:
        return "LEGO dla dorosłych", "wiek/dorosli/"
    if s["age_min"] in AGES:
        return age_title(s["age_min"]), f"wiek/{s['age_min']}/"
    return None


def budget_for(cost: float | None) -> int | None:
    """Smallest gift budget a price fits in."""
    return next((b for b in GIFT_PAGE_BUDGETS if cost is not None and cost <= b), None)


NOINDEX_META = '<meta name="robots" content="noindex, follow">'
DISCLOSURE = ""  # set by build() from data/affiliates.json
NO_PRICE_LABEL = "Brak cen"  # build() points to the affiliate searches instead, when there are any


def layout(root: str, title: str, description: str, canonical: str, body: str, jsonld: dict | None = None,
           image: str = "", noindex: bool = False) -> str:
    # thin pages (no prices yet) stay reachable for visitors but out of Google until they have content
    robots = f"\n  {NOINDEX_META}" if noindex else ""
    ld = f'\n  <script type="application/ld+json">{json.dumps(jsonld, ensure_ascii=False)}</script>' if jsonld else ""
    # the preview picture Facebook and messengers show when the link is shared
    og_image = (f'\n  <meta property="og:image" content="{e(image)}">\n  <meta name="twitter:card" content="summary_large_image">'
                if image else "")
    return f"""<!doctype html>
<html lang="pl">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{e(title)}</title>
  <meta name="description" content="{e(description)}">
  <link rel="canonical" href="{e(canonical)}">{robots}
  <meta property="og:title" content="{e(title)}">
  <meta property="og:description" content="{e(description)}">
  <meta property="og:url" content="{e(canonical)}">
  <meta property="og:type" content="website">{og_image}
  <link rel="icon" href="{root}brick.png">
  <link rel="stylesheet" href="{root}style.css">{ld}
</head>
<body>
  <header class="top sub"><div class="wrap">
    <a class="brand" href="{root}"><img src="{root}brick.png" alt="" width="48" height="43">{SITE_NAME}</a>
    <a class="nav-link" href="{root}promocje/">Promocje dnia</a>
    <p class="tagline"><strong>Najtańsze LEGO w jednym miejscu.</strong> Codziennie porównujemy ceny w sklepach. Szukaj po wieku dziecka, liczbie klocków i serii.</p>
  </div></header>
  {quick_nav(root)}
  <main class="wrap page">
{body}
  </main>
  <footer class="wrap foot">
    Dane o zestawach: <a href="https://rebrickable.com">Rebrickable</a> i <a href="https://brickset.com">Brickset</a>.
    Kursy walut: NBP. LEGO® jest znakiem towarowym Grupy LEGO, która nie sponsoruje tej strony. {e(DISCLOSURE)}
    <a href="{root}o-stronie/">O stronie, kontakt i prywatność</a>
  </footer>
  <script data-goatcounter="https://klockownik.goatcounter.com/count" async src="//gc.zgo.at/count.js"></script>
  <script src="{root}analytics.js"></script>
</body>
</html>
"""


def per_piece(cost: float | None, pieces: int) -> str:
    """Price per piece, e.g. "0,31 zł za klocek"; empty when either is unknown."""
    return f"{pln(cost / pieces)} za klocek" if cost is not None and pieces else ""


def is_30d_low(cost: float, low: float | None) -> bool:
    return low is not None and cost <= low + 0.005


WEEK_DROP_MIN = 0.03  # smaller weekly moves are noise


def week_drop(cost: float, week_ago: float | None) -> float | None:
    """How much cheaper than a week ago, in PLN, when the drop is at least WEEK_DROP_MIN; None otherwise."""
    return week_ago - cost if week_ago is not None and cost <= week_ago * (1 - WEEK_DROP_MIN) else None


def price_notes(s: dict, cost: float | None) -> str:
    """Small lines under a card's price: price per piece, the lowest-ever / 30-day low badge and the weekly drop.
    Keep in sync with priceNotes in app.js."""
    if cost is None:
        return ""
    notes = []
    if per_piece(cost, s["pieces"]):
        notes.append(f'<div class="meta">{per_piece(cost, s["pieces"])}</div>')
    low = s.get("low_30d")
    if is_30d_low(cost, s.get("low_ever")):
        notes.append('<div class="badge ever">Najniższa cena w historii</div>')
    elif is_30d_low(cost, low):
        notes.append('<div class="low30 best">Najtaniej od 30 dni</div>')
    elif low is not None:
        notes.append(f'<div class="low30">Najniżej w 30 dni: {pln(low)}</div>')
    drop = week_drop(cost, s.get("week_ago"))
    if drop is not None:
        notes.append(f'<div class="badge drop">Taniej o {pln(drop)} niż tydzień temu</div>')
    return "".join(notes)


def card_list(root: str, sets: list[dict], notes: dict[str, tuple[float, str]] | None = None) -> str:
    """Set cards; notes maps a set number to (price to show, deal label)."""
    items = []
    for s in sets:
        cost, note = (notes or {}).get(s["num"], (best_cost(s), ""))
        meta = " · ".join(x for x in (s["num"], pieces_text(s["pieces"]), age_text(s)) if x)
        price = f'<div class="price">od {pln(cost)}</div>' if cost is not None else f'<div class="price check">{e(NO_PRICE_LABEL)}</div>'
        if note:
            price = f'<div class="deal">{e(note)}</div>{price}'
        price += price_notes(s, cost)
        img = img_tag(s["img"], "", CARD_SIZES) if s["img"] else ""
        items.append(
            f'<li><a class="card" href="{root}{set_path(s)}"><div class="img">{img}</div>'
            f'<div class="body"><h2>{e(display_name(s))}</h2><div class="meta">{e(meta)}</div>'
            f'<div class="meta">{e(" · ".join(str(x) for x in (s["theme"], s["year"]) if x))}</div>{price}</div></a></li>')
    return f'<ul class="grid">{"".join(items)}</ul>'


def breadcrumbs(root: str, trail: list[tuple[str, str | None]]) -> str:
    parts = [f'<a href="{root}">Start</a>'] + [
        f'<a href="{root}{href}">{e(label)}</a>' if href else f"<span>{e(label)}</span>" for label, href in trail]
    return f'<nav class="crumbs" aria-label="Okruszki">{" › ".join(parts)}</nav>'


def affiliate_buttons(s: dict, affiliates: dict) -> str:
    links = "".join(f'<a class="shop-btn" href="{e(url)}" rel="sponsored nofollow noopener" target="_blank">Sprawdź na {e(name)}</a>'
                    for name, url in search_links(s["num"], affiliates))
    return f'<p class="shop-links">{links}</p>' if links else ""


PRIMARY_AFFILIATE = "amazon"  # the main call to action on pages without prices: Amazon.pl needs sales to keep the account


def no_price_cta(s: dict, affiliates: dict) -> str:
    """Instead of an empty offers table: one big button to the main partner, the others as smaller buttons below.
    Only for sets without any shop price, so the partner never competes with a cheaper offer on the same page."""
    if not affiliates:
        return '<p class="meta">Nie mamy jeszcze ceny z porównywanych sklepów. Dodajemy kolejne sklepy.</p>'
    key = PRIMARY_AFFILIATE if PRIMARY_AFFILIATE in affiliates else next(iter(affiliates))
    (name, url), = search_links(s["num"], {key: affiliates[key]})
    others = affiliate_buttons(s, {k: v for k, v in affiliates.items() if k != key})
    return (f'<div class="no-price">'
            f'<p>Nie mamy jeszcze ceny LEGO {e(s["num"])} z porównywanych sklepów. Sprawdź aktualną cenę u partnera:</p>'
            f'<a class="shop-btn primary" href="{e(url)}" rel="sponsored nofollow noopener" target="_blank">Sprawdź cenę na {e(name)}</a>'
            f'{others.replace("shop-links", "shop-links secondary") if others else ""}</div>')


def price_summary(s: dict, cost: float) -> str:
    """Box above the offers table: cheapest price now, per piece, and the 30-day low."""
    items = [f'<div><span class="meta">Najniższa cena teraz</span><strong>{pln(cost)}</strong></div>']
    if s["pieces"]:
        items.append(f'<div><span class="meta">Cena za klocek</span><strong>{pln(cost / s["pieces"])}</strong></div>')
    low, ever = s.get("low_30d"), s.get("low_ever")
    if low is not None and not is_30d_low(cost, ever):  # "the lowest ever (now)" already says it
        label = " (to teraz)" if is_30d_low(cost, low) else ""
        items.append(f'<div><span class="meta">Najniższa cena z 30 dni{label}</span><strong>{pln(low)}</strong></div>')
    if ever is not None:
        label = " (to teraz)" if is_30d_low(cost, ever) else ""
        items.append(f'<div><span class="meta">Najniższa cena w historii{label}</span><strong>{pln(ever)}</strong></div>')
    drop = week_drop(cost, s.get("week_ago"))
    if drop is not None:
        items.append(f'<div><span class="meta">Tydzień temu</span><strong>{pln(s["week_ago"])}</strong></div>')
    since = (dt.date.today() - dt.timedelta(days=deals.LOOKBACK_DAYS)).isoformat()
    first = s["history"][0][0] if s["history"] else None
    note = (f'<p class="meta">Ceny tego zestawu śledzimy od {date_text(first)}, więc najniższa cena obejmuje krótszy okres.</p>'
            if low is not None and first and first > since else "")
    if ever is not None and first:
        note += f'<p class="meta">Historię cen tego zestawu prowadzimy od {date_text(first)}.</p>'
    return f'<div class="price-summary">{"".join(items)}</div>{note}'


CHART_DAYS = 180  # older prices make the line too dense on a phone


def date_text(iso_date: str) -> str:
    return f"{dt.date.fromisoformat(iso_date):%d.%m.%Y}"


def price_chart(history: list[list]) -> str:
    """Static SVG line of the lowest daily price, so the chart works without JavaScript and is crawlable.
    Days are placed by date, so days without a price leave a straight segment instead of squeezing the line."""
    if not history:
        return ""
    since = (dt.date.fromisoformat(history[-1][0]) - dt.timedelta(days=CHART_DAYS)).isoformat()
    points = [(dt.date.fromisoformat(d), p) for d, p in history if d >= since]
    if len(points) < 2:
        return ""
    w, h, pad = 600, 140, 6
    first, last = points[0][0], points[-1][0]
    days = (last - first).days or 1
    low, high = min(p for _, p in points), max(p for _, p in points)
    span = high - low or 1

    def xy(day, price):
        return pad + (day - first).days * (w - 2 * pad) / days, h - pad - (price - low) * (h - 2 * pad) / span

    # a step line: a price holds until the next scrape changes it
    coords = []
    for i, (day, price) in enumerate(points):
        x, y = xy(day, price)
        if i:
            coords.append((x, coords[-1][1]))
        coords.append((x, y))
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area = f"{coords[0][0]:.1f},{h} {line} {coords[-1][0]:.1f},{h}"
    flat = " (bez zmian)" if high == low else ""
    label = f"Wykres najniższej ceny od {date_text(first.isoformat())} do {date_text(last.isoformat())}: od {pln(low)} do {pln(high)}"
    return f"""<figure class="price-chart">
        <figcaption>Najniższa cena w czasie{flat}</figcaption>
        <div class="plot">
          <div class="y-axis"><span>{pln(high)}</span><span>{pln(low)}</span></div>
          <svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" role="img" aria-label="{e(label)}">
            <polygon points="{area}" class="area"/>
            <polyline points="{line}" class="line" vector-effect="non-scaling-stroke"/>
          </svg>
          <div class="x-axis"><span>{date_text(first.isoformat())}</span><span>{date_text(last.isoformat())}</span></div>
        </div>
      </figure>"""


def age_phrase(s: dict) -> str:
    """"dla dzieci w wieku 6–12 lat", "dla dorosłych (18+)", "od 9 lat"."""
    if s["age_min"] is None:
        return ""
    if s["age_max"]:
        return f"dla dzieci w wieku {age_text(s)}"
    if s["age_min"] >= 16:
        return f"dla dorosłych ({s['age_min']}+)"
    return f"od {s['age_min']} lat"


def set_faq(s: dict, cost: float | None, shop_names: list[str]) -> list[tuple[str, str]]:
    """Questions people type with a set number ("lego 11377 cena", "ile klocków ma lego 11377"), answered from our data."""
    name = f"LEGO {s['num']} {display_name(s)}"
    faq = []
    if cost is not None:
        offers = len(s["offers"])
        answer = (f"Najniższa cena {name} to dziś {pln(cost)} w sklepie {s['offers'][0]['shop']}"
                  + (f" (porównujemy {offers} {plural(offers, 'ofertę', 'oferty', 'ofert')})" if offers > 1 else "") + ".")
        low = s.get("low_30d")
        if is_30d_low(cost, s.get("low_ever")):
            answer += f" To najniższa cena, odkąd śledzimy ten zestaw (od {date_text(s['history'][0][0])})."
        elif is_30d_low(cost, low):
            answer += " To najniższa cena z ostatnich 30 dni."
        elif low is not None:
            answer += f" Najniższa cena z ostatnich 30 dni to {pln(low)}."
        faq.append((f"Ile kosztuje LEGO {s['num']}?", answer + " Ceny sprawdzamy codziennie."))
    else:
        where = f" Sprawdź aktualną cenę na {join_names(shop_names)}." if shop_names else ""
        faq.append((f"Ile kosztuje LEGO {s['num']}?",
                    f"Nie mamy jeszcze ceny {name} z porównywanych sklepów. Ceny sprawdzamy codziennie.{where}"))
    if s["pieces"]:
        answer = f"Zestaw {name} ma {pieces_text(s['pieces'])}."
        if per_piece(cost, s["pieces"]):
            answer += f" Przy dzisiejszej najniższej cenie to {per_piece(cost, s['pieces'])}."
        faq.append((f"Ile klocków ma LEGO {s['num']}?", answer))
    if age_phrase(s):
        faq.append((f"Dla jakiego wieku jest LEGO {s['num']}?",
                    f"LEGO poleca zestaw {s['num']} {display_name(s)} {age_phrase(s)}. Wiek na pudełku oznacza, że dziecko zbuduje model samodzielnie."))
    if s.get("exit_date") and s["exit_date"] >= dt.date.today().isoformat():
        faq.append((f"Kiedy LEGO {s['num']} zostanie wycofany?",
                    f"Według Brickset LEGO planuje zakończyć sprzedaż zestawu {name}: {month_text(s['exit_date'])}. "
                    "Ta data może się zmienić, a po wycofaniu ceny często rosną."))
    return faq


def set_links(s: dict, cost: float | None) -> list[tuple[str, str]]:
    """Landing pages this set appears on."""
    links = [(f"LEGO {s['theme']}", f"seria/{slugify(s['theme'])}/")] if s["theme"] else []
    pieces = [(t, f"klocki/{slug}/") for slug, t, lo, hi in PIECE_RANGES if s["pieces"] and in_range(s, lo, hi)]
    links += pieces[-1:]  # the narrowest range: "powyżej 3000" rather than "powyżej 1000"
    if age_path(s):
        links.append(age_path(s))
    budget = budget_for(cost)
    if budget:
        links.append((f"LEGO na prezent do {budget} zł", f"prezent/do-{budget}-zl/"))
    return links


SET_IMG_SIZES = "(max-width: 760px) 220px, 280px"  # .set-head img in style.css


def has_delivery(offers: list[dict]) -> bool:
    """Whether the delivery and total columns say anything: no shop has a delivery cost yet, so they would only
    show "?" and "–". Keep in sync with hasDelivery in app.js."""
    return any(o["shipping"] is not None or o["total"] is not None or o["ships_to_pl"] is False for o in offers)


def shop_rel(o: dict) -> str:
    return f'{"sponsored " if o.get("sponsored") else ""}nofollow noopener'


def shop_href(o: dict) -> str:
    """href and data-aff of a link to an offer: the plain shop URL, and the affiliate link the click script uses."""
    return f'href="{e(o["url"])}"' + (f' data-aff="{e(o["aff"])}"' if o.get("aff") else "")


def best_offer_box(s: dict, cost: float | None) -> str:
    """The cheapest price and a button to that shop right under the title, so a phone shows them without scrolling."""
    if cost is None:
        return ""
    o = s["offers"][0]
    others = len(s["offers"]) - 1
    compare = (f' <a href="#ceny">Porównaj {others + 1} {plural(others + 1, "ofertę", "oferty", "ofert")} ↓</a>'
               if others else "")
    return (f'<div class="best-offer"><p><span class="meta">Najtaniej dziś</span> <strong>{pln(cost)}</strong> '
            f'w sklepie {e(o["shop"])}.{compare}</p>'
            f'<a class="shop-btn go" {shop_href(o)} rel="{shop_rel(o)}" target="_blank">Zobacz w sklepie {e(o["shop"])}</a></div>')


def set_page(s: dict, related: list[dict], site_url: str, affiliates: dict | None = None) -> str:
    root = "../../"
    url = f"{site_url}/{set_path(s)}"
    facts = [f"Numer {s['num']}", pieces_text(s["pieces"]), age_text(s) and f"wiek {age_text(s)}", s["theme"], str(s["year"])]
    cost = best_cost(s)
    title = f"LEGO {s['num']} {display_name(s)} – {'cena od ' + pln(cost) if cost is not None else 'ceny'}, {pieces_text(s['pieces'])}"
    # the price goes first: it is what a searcher compares between results
    shops = len(s["offers"])
    price_part = (f"cena od {pln(cost)}" + (f" w {shops} sklepach" if shops > 1 else "") + ", " if cost is not None else "")
    description = (f"LEGO {s['num']} {display_name(s)}: {price_part}{pieces_text(s['pieces'])}"
                   + (f", {age_text(s)}" if age_text(s) else "") + f", {s['theme']} {s['year']}. "
                   + ("Wykres i najniższa cena z 30 dni. " if s["history"] else "")
                   + "Porównaj ceny w sklepach, sprawdzane codziennie.")
    faq = set_faq(s, cost, [a["name"] for a in (affiliates or {}).values()])

    if s["offers"]:
        delivery = has_delivery(s["offers"])
        rows = "".join(
            f'<tr{" class=best" if i == 0 else ""}><td><a {shop_href(o)} rel="{shop_rel(o)}" target="_blank">{e(o["shop"])}</a></td>'
            f'<td>{e(o["country"])}</td><td class="num">{pln(o["pln"])}</td>'
            + (f'<td class="num">{pln(o["shipping"]) if o["shipping"] is not None else ("nie wysyła do PL" if o["ships_to_pl"] is False else "?")}</td>'
               f'<td class="num">{pln(o["total"]) if o["total"] is not None else "–"}</td>' if delivery else "")
            + '</tr>'
            for i, o in enumerate(s["offers"]))
        heads = '<th class="num">Dostawa do PL</th><th class="num">Razem</th>' if delivery else ""
        offers = ('<div class="table-scroll"><table><thead><tr><th>Sklep</th><th>Kraj</th><th class="num">Cena</th>'
                  f'{heads}</tr></thead><tbody>{rows}</tbody></table></div>'
                  f'<p class="meta">Ceny z {e(s["offers"][0]["date"])}. Aktualizujemy je codziennie.</p>')
        offers = price_summary(s, cost) + offers
    else:
        offers = no_price_cta(s, affiliates or {})
    ref = f'<p class="meta">Cena katalogowa LEGO w Niemczech: {s["lego_de_eur"]:.2f} EUR</p>'.replace(".", ",") if s["lego_de_eur"] else ""
    if s.get("exit_date") and s["exit_date"] >= dt.date.today().isoformat():
        ref += (f'<p class="meta retiring">⏳ LEGO planuje wycofać ten zestaw: {month_text(s["exit_date"])}. '
                f'<a href="{root}{RETIRING_PATH}">Inne wycofywane zestawy</a></p>')

    trail = [(s["theme"], f"seria/{slugify(s['theme'])}/")] if s["theme"] else []
    hero = (img_tag(s["img"], f"LEGO {s['num']} {display_name(s)}", SET_IMG_SIZES, 500, 800, lazy=False)
            if s["img"] else "")
    body = f"""{breadcrumbs(root, trail + [(display_name(s), None)])}
    <article class="set">
      <div class="set-head">
        {hero}
        <div>
          <h1>LEGO {e(s['num'])} {e(display_name(s))}</h1>
          {best_offer_box(s, cost)}
          {f'<p class="meta">Angielska nazwa: {e(s["name"])}</p>' if s.get("name_pl") else ""}
          <p class="meta">{e(" · ".join(f for f in facts if f))}</p>
          {ref}
        </div>
      </div>
      <h2 id="ceny">Ceny</h2>
      {offers}
      {affiliate_buttons(s, affiliates or {}) if s["offers"] else ""}
      {price_chart(s["history"])}
      <section class="about">
        {faq_html(faq, f"Najczęstsze pytania o LEGO {s['num']}")}
        {see_also(root, set_links(s, cost))}
      </section>
    </article>
    {f'<h2>Podobne zestawy</h2>{card_list(root, related)}' if related else ""}"""

    product = {"@type": "Product", "name": f"LEGO {s['num']} {display_name(s)}",
               "sku": s["num"], "brand": {"@type": "Brand", "name": "LEGO"}, "url": url}
    if s.get("name_pl"):
        product["alternateName"] = s["name"]
    if s["img"]:
        product["image"] = s["img"]
    if s["offers"]:
        prices = [o["pln"] for o in s["offers"]]
        product["offers"] = {"@type": "AggregateOffer", "priceCurrency": "PLN", "lowPrice": min(prices),
                             "highPrice": max(prices), "offerCount": len(prices)}
    jsonld = {"@context": "https://schema.org", "@graph": [product, faq_jsonld(faq)]}
    return layout(root, title, description, url, body, jsonld, s["img"], noindex=not set_worth_indexing(s))


VALUE_TOP = 10  # rows in the "cheapest per piece" ranking on pages for adult fans
VALUE_SORT = "ppp-asc"  # the search's sort by price per piece (app.js SORTS)


def value_ranked(sets: list[dict]) -> list[dict]:
    """Priced sets from the lowest price per piece, then the rest in the usual order. A set whose cheapest offer
    looks like a data error (deals.best_in_stock skips it) is ranked by the next believable price instead."""
    priced = [(s, c) for s in sets if s["pieces"] and (c := deals.best_in_stock(s)) is not None]
    priced.sort(key=lambda t: (t[1] / t[0]["pieces"], t[0]["num"]))
    nums = {s["num"] for s, _ in priced}
    return [s for s, _ in priced] + ranked([s for s in sets if s["num"] not in nums])


def value_table(root: str, sets: list[dict]) -> str:
    """Top sets by price per piece, as a short table people (and search engines) read at a glance."""
    rows = []
    for i, s in enumerate(sets[:VALUE_TOP], 1):
        cost = deals.best_in_stock(s)
        if cost is None or not s["pieces"]:
            break
        rows.append(f'<tr><td>{i}</td><td><a href="{root}{set_path(s)}">LEGO {e(s["num"])} {e(display_name(s))}</a></td>'
                    f'<td class="num">{s["pieces"]}</td><td class="num">{pln(cost)}</td><td class="num"><strong>{pln(cost / s["pieces"])}</strong></td></tr>')
    if not rows:
        return ""
    return ('<section class="value-rank"><h2>Najtańszy klocek: ranking</h2>'
            '<p class="meta">Zestawy z najniższą ceną za klocek przy dzisiejszych najniższych cenach. Lista poniżej ma tę samą kolejność.</p>'
            '<div class="value-scroll"><table><thead><tr><th>#</th><th>Zestaw</th><th class="num">Klocki</th><th class="num">Cena</th><th class="num">Za klocek</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div></section>')


SERIES_BUDGETS = [50, 100, 200]  # PLN; people search "lego fortnite do 100 zł" and land on the series page
SERIES_PICKS = 5  # sets named per budget


def series_budgets(root: str, name: str, sets: list[dict]) -> str:
    """Sections "LEGO Fortnite do 100 zł" with the biggest sets for the money, each set under its lowest budget only."""
    out, below = [], 0
    for budget in SERIES_BUDGETS:
        found = [(s, p) for s, p in deals.gifts(sets, budget) if p > below]
        below = budget
        if not found:
            continue
        rows = "".join(f'<li><a href="{root}{set_path(s)}">LEGO {e(s["num"])} {e(display_name(s))}</a>: {pln(p)}, {pieces_text(s["pieces"])}</li>'
                       for s, p in found[:SERIES_PICKS])
        out.append(f'<h2>LEGO {e(name)} do {budget} zł</h2><ul>{rows}</ul>')
    return f'<section class="about">{"".join(out)}</section>' if out else ""


def series_faq(name: str, sets: list[dict]) -> list[tuple[str, str]]:
    priced = deals.gifts(sets, math.inf)
    if not priced:
        return []
    low, price = min(priced, key=lambda t: t[1])
    counts = [(b, sum(p <= b for _, p in priced)) for b in SERIES_BUDGETS]
    within = ", ".join(f"do {b} zł: {n}" for b, n in counts if n)
    return [(f"Ile kosztują klocki LEGO {name}?",
             f"Najtańszy dostępny dziś zestaw LEGO {name} to {low['num']} {display_name(low)} za {pln(price)}. "
             f"W sprzedaży mamy {count_text(len(priced))}" + (f" ({within})." if within else "."))]


AGE_WORDS = {2: "dwulatka", 3: "trzylatka", 4: "czterolatka", 5: "pięciolatka", 6: "sześciolatka", 7: "siedmiolatka", 8: "ośmiolatka",
             9: "dziewięciolatka", 10: "dziesięciolatka", 11: "jedenastolatka", 12: "dwunastolatka", 13: "trzynastolatka",
             14: "czternastolatka"}


def age_faq(age: int, sets: list[dict]) -> list[tuple[str, str]]:
    """Answers for "klocki lego dla chłopca 10 lat" and "lego dla siedmiolatka", from today's prices."""
    priced = deals.gifts(sets, math.inf)
    if not priced:
        return []
    themes: dict[str, int] = {}
    for s, _ in priced:
        if s["theme"]:
            themes[s["theme"]] = themes.get(s["theme"], 0) + 1
    top = [t for t, _ in sorted(themes.items(), key=lambda t: (-t[1], t[0]))[:4]]
    years = f"{age} {plural(age, 'rok', 'lata', 'lat')}"
    faq = []
    if top:
        faq.append((f"Jakie klocki LEGO dla chłopca lub dziewczynki {years}?",
                    f"Najwięcej dostępnych zestawów dla tego wieku jest dziś w seriach: {join_names(top)}. "
                    "LEGO nie dzieli zestawów na chłopięce i dziewczęce, więc wybierz temat, który dziecko lubi."))
    within = [(b, sum(p <= b for _, p in priced)) for b in (50, 100, 200)]
    faq.append((f"Ile kosztuje LEGO dla {AGE_WORDS[age]}?",
                f"Od {pln(min(p for _, p in priced))}. " + " ".join(f"Do {b} zł mamy dziś {count_text(n)}." for b, n in within if n)))
    return faq


def landing_page(root: str, title: str, intro: str, sets: list[dict], search_query: str, canonical: str, trail_label: str,
                 age: int | None = None, about: tuple[str, ...] = (), page_title: str | None = None,
                 faq: list[tuple[str, str]] = (), links: list[tuple[str, str]] = (), description: str | None = None,
                 by_value: bool = False, extra: str = "") -> str:
    """List page; `about` paragraphs go under the list, so the sets stay at the top and search engines get the text.
    With `by_value` (pages adult fans land on) the list starts with the lowest price per piece, under a top-10 table."""
    ordered = value_ranked(sets) if by_value else ranked(sets, age)
    shown = ordered[:LIST_LIMIT]
    if by_value and search_query:
        search_query = "&".join(q for q in (search_query, urlencode({"sort": VALUE_SORT})) if q)
    more = (f'<p><a class="more-link" href="{root}?{search_query}">Zobacz wszystkie ({len(sets)}) '
            f'w wyszukiwarce z filtrami</a></p>') if search_query else ""
    body = f"""{breadcrumbs(root, [(trail_label, None)])}
    <h1>{e(title)}</h1>
    <p class="lead">{e(intro)}</p>
    {value_table(root, shown) if by_value else ""}
    {more}
    {card_list(root, shown) if shown else '<p class="meta">Nie mamy jeszcze takich zestawów w katalogu.</p>'}
    {more if len(sets) > LIST_LIMIT else ""}
    {extra}
    {"".join(f'<p class="about">{e(p)}</p>' for p in about)}
    {f'<section class="about">{faq_html(list(faq))}</section>' if faq else ""}
    {see_also(root, list(links))}"""
    jsonld = {"@context": "https://schema.org", **faq_jsonld(list(faq))} if faq else None
    return layout(root, page_title or f"{title} – ceny i porównanie | {SITE_NAME}", description or intro, canonical, body,
                  jsonld=jsonld, noindex=not any(has_price(s) for s in shown))


# Pages for popular searches that no single theme or filter covers (e.g. "lego kwiaty").
# Set names come from Rebrickable, so the words are English.
FLOWER_WORDS = re.compile(
    r"\b(flowers?|bouquets?|orchids?|roses?|tulips?|bonsai|succulents?|blossoms?|sunflowers?|wildflowers?|"
    r"poinsettias?|chrysanthemums?|lil(y|ies)|dais(y|ies)|peon(y|ies)|lavender|snake plant|bird of paradise|lotus flowers?)\b", re.I)
NOT_FLOWER_THEMES = {"Super Mario", "Speed Champions"}  # Piranha Plant, Lotus cars


def is_flower(s: dict) -> bool:
    return "botanical" in s["theme"].lower() or (s["theme"] not in NOT_FLOWER_THEMES and bool(FLOWER_WORDS.search(s["name"])))


FLOWERS_PATH = "kwiaty-lego/"
FLOWERS_TITLE = "Kwiaty LEGO: bukiety, orchidee i bonsai"
FLOWERS_INTRO = ("Kwiaty z klocków LEGO: bukiety, orchidee, tulipany, róże i drzewka bonsai z serii LEGO Botanicals i Icons. "
                 "Porównaj ceny w sklepach i kup kwiaty, które nigdy nie zwiędną.")
FLOWERS_ABOUT = (
    "Kwiaty LEGO to jeden z najpopularniejszych prezentów z klocków dla dorosłych: na Dzień Kobiet, Dzień Matki, walentynki "
    "albo zamiast zwykłego bukietu. Po złożeniu stoją w wazonie jak prawdziwe, a składanie zajmuje od jednego wieczoru do kilku dni.",
    "Najmniejsze zestawy, jak pojedyncze kwiatki czy mała orchidea, kosztują kilkadziesiąt złotych. Duże bukiety i bonsai "
    "to zwykle 150–300 zł, ale w promocjach bywają dużo tańsze. Ceny sprawdzamy codziennie, więc łatwo złapiesz najniższą.",
)
ARCHITECTURE_INTRO = ("LEGO Architecture: panoramy miast i słynne budowle z klocków, od Paryża i Nowego Jorku po Tadż Mahal. "
                      "Wszystkie zestawy z cenami z polskich sklepów, aktualizowanymi codziennie.")
ARCHITECTURE_ABOUT = (
    "Seria LEGO Architecture jest dla dorosłych i starszych dzieci, zwykle od 12 lub 18 lat. Zestawy Skyline to panoramy miast "
    "z najbardziej znanymi budynkami, a większe modele odwzorowują pojedyncze zabytki z dużą liczbą detali.",
    "To dobry prezent dla miłośników podróży: model miasta, w którym ktoś był, wygląda świetnie na półce lub biurku. "
    "Na stronie każdego zestawu znajdziesz liczbę klocków, cenę za klocek i historię najniższej ceny.",
)
ADULTS_INTRO = ("LEGO dla dorosłych: zestawy 16+ i 18+, czyli duże modele kolekcjonerskie z serii Icons, Architecture, Technic, "
                "Botanicals i Star Wars. Porównaj ceny i sprawdź, gdzie kupisz najtaniej.")
ADULTS_ABOUT = (
    "Zestawy LEGO dla dorosłych mają zwykle więcej klocków, bardziej złożoną budowę i projekt, który ma dobrze wyglądać "
    "na półce: samochody, budynki, kwiaty, statki kosmiczne i modele z filmów.",
    "To popularny prezent na urodziny i święta dla osób, które wracają do klocków po latach. Duże zestawy często tanieją "
    "w promocjach, dlatego przy każdym pokazujemy najniższą cenę z ostatnich 30 dni.",
)
# Pages adult fans land on: they compare sets by price per piece, so the list starts with the best value.
VALUE_MIN_PIECES = 1000
VALUE_THEMES = {"Architecture", "Art", "Botanicals", "Botanical Collection", "Icons", "Ideas", "Creator Expert"}
THEME_COPY = {"Architecture": (ARCHITECTURE_INTRO, ARCHITECTURE_ABOUT)}  # theme -> (intro, about) for popular searches


def related_sets(s: dict, by_theme: dict[str, list[dict]], limit: int = 8) -> list[dict]:
    pool = [o for o in by_theme.get(s["theme"], []) if o["num"] != s["num"]]
    pool.sort(key=lambda o: (abs(o["pieces"] - s["pieces"]), -o["year"]))
    return pool[:limit]


def browse_nav(themes: list[tuple[str, str]]) -> str:
    """Links from the home page to all landing pages, so crawlers can find them."""
    advent = advent_year(dt.date.today())
    ages = " ".join(f'<a href="wiek/{a}/">{a} {plural(a, "rok", "lata", "lat")}</a>' for a in AGES) + ' <a href="wiek/dorosli/">dorośli</a>'
    pieces = " ".join(f'<a href="klocki/{slug}/">{e(t.replace("LEGO ", ""))}</a>' for slug, t, _, _ in PIECE_RANGES)
    series = " ".join(f'<a href="seria/{slug}/">{e(name)}</a>' for name, slug in themes)
    return (f'<nav class="browse wrap" aria-label="Przeglądaj"><h2>Przeglądaj</h2>'
            f'<p><strong>Okazje:</strong> <a href="promocje/">Promocje dnia</a> <a href="{BLACK_FRIDAY_PATH}">Black Friday LEGO</a> '
            f'<a href="{GIFT_FINDER_PATH}">Kreator prezentu</a> '
            f'<a href="kalendarz-adwentowy-{advent}/">Kalendarze adwentowe {advent}</a> '
            + " ".join(f'<a href="prezent/do-{b}-zl/">Prezent do {b} zł</a>' for b in GIFT_PAGE_BUDGETS)
            + f' <a href="{RETIRING_PATH}">Wycofywane wkrótce</a></p>'
            f'<p><strong>Popularne:</strong> <a href="{FLOWERS_PATH}">Kwiaty LEGO</a> <a href="seria/architecture/">LEGO Architecture</a> '
            f'<a href="wiek/dorosli/">LEGO dla dorosłych</a></p>'
            f'<p><strong>Wiek dziecka:</strong> {ages}</p><p><strong>Liczba klocków:</strong> {pieces}</p>'
            f'<p><strong>Serie:</strong> {series}</p></nav>')


def percent(share: float) -> str:
    return f"{round(share * 100)}%"


def deals_page(sets: list[dict], site_url: str, eur_rate: float | None) -> str:
    root = "../"
    below = deals.below_list_price(sets, eur_rate)
    drops = deals.price_drops(sets)
    sections = []
    if below:
        notes = {s["num"]: (price, f"−{percent(d)} vs cena LEGO") for s, price, d in below}
        sections.append(f"""<h2>Najtaniej względem ceny katalogowej</h2>
    <p class="meta">Porównujemy najniższą cenę w dostępnych sklepach z ceną katalogową LEGO w Niemczech, przeliczoną po kursie NBP.</p>
    {card_list(root, [s for s, _, _ in below], notes)}""")
    if drops:
        notes = {s["num"]: (price, f"−{percent(d)} w {deals.LOOKBACK_DAYS} dni") for s, price, d in drops}
        sections.append(f"""<h2>Największe spadki cen</h2>
    <p class="meta">Najniższa dzisiejsza cena w porównaniu z najwyższą ceną z ostatnich {deals.LOOKBACK_DAYS} dni.</p>
    {card_list(root, [s for s, _, _ in drops], notes)}""")
    if not sections:
        sections.append('<p class="meta">Dziś nie znaleźliśmy wyraźnych promocji. Sprawdź jutro, ceny aktualizujemy codziennie.</p>')
    dates = [o["date"] for s in sets for o in s["offers"]]
    updated = f" Ceny z {max(dates)}." if dates else ""
    intro = (f"Zestawy LEGO, które dziś kosztują wyraźnie mniej niż zwykle: co najmniej {percent(deals.MIN_DISCOUNT)} "
             f"poniżej ceny katalogowej albo poniżej ceny z ostatnich tygodni.{updated}")
    body = f"""{breadcrumbs(root, [("Promocje dnia", None)])}
    {season_banner(root, dt.date.today())}
    <h1>Promocje LEGO dnia</h1>
    <p class="lead">{e(intro)}</p>
    {"".join(sections)}"""
    image = next((s["img"] for s, _, _ in below + drops if s["img"]), "")
    return layout(root, f"Promocje LEGO – dzisiejsze okazje cenowe | {SITE_NAME}", intro, f"{site_url}/promocje/", body, image=image)


BLACK_FRIDAY_PATH = "black-friday/"


def black_friday_season(today: dt.date) -> bool:
    """The Black Friday button shows from November 1 until the day after Cyber Monday."""
    return dt.date(today.year, 11, 1) <= today <= deals.black_friday_date(today.year) + dt.timedelta(days=4)


def black_friday_status(today: dt.date) -> str:
    bf = deals.black_friday_date(today.year)
    cyber = bf + dt.timedelta(days=3)
    days = (bf - today).days
    if days > 0:
        return (f"Black Friday {today.year} wypada w piątek {bf.day} listopada, a Cyber Monday w poniedziałek {cyber.day} listopada. "
                f"Do Black Friday {plural(days, 'został', 'zostały', 'zostało')} {days} {plural(days, 'dzień', 'dni', 'dni')}.")
    if today <= cyber:
        return f"Trwa Black Friday {today.year}: promocje potrwają do Cyber Monday, {cyber.day} listopada."
    return (f"Black Friday {today.year} już za nami ({bf.day} listopada). Ceny nadal sprawdzamy codziennie, "
            "więc lista poniżej pokazuje dzisiejsze okazje.")


def black_friday_banner(root: str, today: dt.date) -> str:
    """Wide link to the Black Friday page for the home and deals pages, only in the Black Friday season."""
    if not black_friday_season(today):
        return ""
    return (f'<a class="bf-banner" href="{root}{BLACK_FRIDAY_PATH}"><strong>🖤 Black Friday LEGO {today.year}</strong> '
            f'<span>{e(black_friday_status(today))} Zobacz, które promocje są prawdziwe →</span></a>')


def black_friday_faq(year: int, shops: list[str]) -> list[tuple[str, str]]:
    bf = deals.black_friday_date(year)
    cyber = bf + dt.timedelta(days=3)
    where = f" w sklepach: {join_names(shops)}" if shops else " w sklepach"
    return [
        (f"Kiedy jest Black Friday {year}?",
         f"Black Friday {year} wypada w piątek {bf.day} listopada. Wiele sklepów zaczyna promocje wcześniej, w ramach Black Week, "
         f"a kończy je w Cyber Monday, {cyber.day} listopada."),
        ("Jak sprawdzić, czy promocja na LEGO jest prawdziwa?",
         "Porównaj cenę z najniższą ceną z 30 dni przed obniżką. Sklep musi ją podać przy każdej promocji (dyrektywa Omnibus). "
         "Na Klockowniku przy każdym zestawie widać najniższą cenę z 30 dni i wykres ceny, więc od razu zobaczysz, czy obniżka jest realna."),
        ("Czy LEGO jest najtańsze na Black Friday?",
         "Nie zawsze. Ceny LEGO zmieniają się przez cały rok, a część zestawów była tańsza kilka tygodni temu niż w dniu promocji. "
         "Dlatego pokazujemy osobno zestawy, które są dziś najtańsze od 30 dni, i te, które niedawno kosztowały wyraźnie mniej."),
        ("Gdzie kupić LEGO najtaniej na Black Friday?",
         f"Ceny porównujemy codziennie{where}. Od 24 listopada do 1 grudnia sprawdzamy je dwa razy dziennie, rano i po południu. "
         "Przed zakupem sprawdź cenę na stronie sklepu, bo w czasie promocji potrafi zmienić się w ciągu kilku godzin."),
    ]


def black_friday_page(sets: list[dict], site_url: str, eur_rate: float | None, today: dt.date, shops: list[str]) -> str:
    """Black Friday deals judged against the price history: real 30-day lows, and sets that were recently cheaper."""
    root = "../"
    year = today.year
    real, higher = deals.black_friday(sets, eur_rate)
    sections = []
    if real:
        notes = {s["num"]: (price, label) for s, price, label in real}
        sections.append(f"""<h2>Prawdziwe promocje: najtaniej od {deals.LOOKBACK_DAYS} dni</h2>
    <p class="meta">Dzisiejsza najniższa cena jest najniższa od {deals.LOOKBACK_DAYS} dni i co najmniej {percent(deals.BF_REAL_MIN)}
    poniżej najwyższej ceny z tego okresu albo ceny katalogowej LEGO w Niemczech (po kursie NBP).</p>
    {card_list(root, [s for s, _, _ in real], notes)}""")
    if higher:
        notes = {s["num"]: (price, f"{date_text(day)[:5]} było {pln(low)}") for s, price, low, day in higher}
        sections.append(f"""<h2>Uwaga: niedawno było taniej</h2>
    <p class="meta">Te zestawy kosztują dziś co najmniej {percent(deals.BF_HIGHER)} więcej niż w ostatnich {deals.LOOKBACK_DAYS} dniach.
    Nawet jeśli sklep pokazuje „promocję”, warto poczekać albo poszukać w innym sklepie.</p>
    {card_list(root, [s for s, _, _, _ in higher], notes)}""")
    if not sections:
        sections.append('<p class="meta">Dziś nie znaleźliśmy wyraźnych okazji. Sprawdź jutro, ceny aktualizujemy codziennie.</p>')
    dates = [o["date"] for s in sets for o in s["offers"]]
    updated = f" Ceny z {date_text(max(dates))}." if dates else ""
    intro = (f"Black Friday LEGO {year}: sprawdzamy, które promocje są prawdziwe. Porównujemy dzisiejsze ceny w sklepach "
             f"z cenami z ostatnich {deals.LOOKBACK_DAYS} dni.{updated}")
    faq = black_friday_faq(year, shops)
    faq_html = "".join(f"<h3>{e(q)}</h3><p>{e(a)}</p>" for q, a in faq)
    body = f"""{breadcrumbs(root, [(f"Black Friday {year}", None)])}
    <h1>🖤 Black Friday LEGO {year}</h1>
    <p class="lead">{e(intro)}</p>
    <p><strong>{e(black_friday_status(today))}</strong></p>
    {"".join(sections)}
    <section class="about">
      <h2>Więcej okazji</h2>
      <p><a href="{root}promocje/">Promocje dnia</a> · <a href="{root}{GIFT_FINDER_PATH}">Kreator prezentu</a> ·
        {" · ".join(f'<a href="{root}prezent/do-{b}-zl/">Prezent do {b} zł</a>' for b in deals.GIFT_BUDGETS)} ·
        <a href="{root}{RETIRING_PATH}">Wycofywane wkrótce</a></p>
      <h2>Najczęstsze pytania</h2>
      {faq_html}
    </section>"""
    jsonld = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}
    image = next((s["img"] for s, *_ in real + higher if s["img"]), "")
    description = (f"Black Friday LEGO {year}: prawdziwe promocje na zestawy LEGO, najniższe ceny od 30 dni "
                   "i lista zestawów, które niedawno były tańsze. Ceny sprawdzane codziennie.")
    return layout(root, f"Black Friday LEGO {year} – prawdziwe promocje i ceny | {SITE_NAME}", description,
                  f"{site_url}/{BLACK_FRIDAY_PATH}", body, jsonld=jsonld, image=image)


GIFT_FINDER_PATH = "prezent/kreator/"
GIFT_AGES = [(str(a), f"{a} {plural(a, 'rok', 'lata', 'lat')}") for a in range(2, 15)] + [("18", "Nastolatek lub dorosły")]
GIFT_FINDER_BUDGETS = [50, 100, 150, 200, 300, 500]
GIFT_INTERESTS = [  # (value used by gift.js, label)
    ("auta", "🚗 Auta"), ("zwierzeta", "🐶 Zwierzęta"), ("minecraft", "⛏️ Minecraft"), ("kosmos", "🚀 Kosmos i Star Wars"),
    ("superbohaterowie", "🦸 Superbohaterowie"), ("disney", "👑 Disney i księżniczki"), ("dinozaury", "🦖 Dinozaury"),
    ("miasto", "🏙️ Miasto i budowle"), ("harrypotter", "🪄 Harry Potter"), ("ninjago", "🥷 Ninjago"),
    ("gry", "🎮 Mario i gry"), ("technika", "⚙️ Technika i roboty"), ("kwiaty", "🌷 Kwiaty"),
]


GIFT_FAQ = [  # (question, answer); shown on the page and as FAQPage structured data for search engines
    ("Jak działa kreator prezentu LEGO?",
     "Wybierasz wiek dziecka, budżet i zainteresowania, a kreator od razu pokazuje 5 pasujących zestawów LEGO. "
     "Najpierw te z największą liczbą klocków w Twoim budżecie, każdy z najtańszym sklepem, w którym jest dostępny."),
    ("Skąd są ceny?",
     "Ceny zestawów sprawdzamy codziennie w sklepach w Polsce i w innych krajach UE i przeliczamy na złote. "
     "Pokazujemy tylko oferty dostępne w sprzedaży."),
    ("Jaki zestaw LEGO wybrać na prezent dla dziecka?",
     "Zacznij od wieku podanego na pudełku: dla 2–5 lat najlepsze są duże klocki DUPLO, od 4–5 lat proste zestawy "
     "LEGO City, Friends i Disney, a od 7–9 lat Technic, Star Wars, Ninjago czy Minecraft. Potem wybierz to, co dziecko lubi."),
    ("Jaki prezent LEGO dla dorosłego?",
     "Dorośli najczęściej wybierają zestawy 18+: kwiaty LEGO, budowle z serii Architecture, samochody Technic i Icons. "
     "W kreatorze wybierz wiek „Nastolatek lub dorosły”."),
]


def gift_finder_page(site_url: str) -> str:
    """Form for the gift finder; gift.js picks the sets in the browser from data/sets.json.

    The picks need JavaScript, so the page also carries plain text, links and an FAQ that search engines can read.
    """
    root = "../../"
    title = "Kreator prezentu LEGO"
    intro = ("Wybierz wiek dziecka, budżet i to, co lubi. Pokażemy 5 zestawów LEGO z największą liczbą klocków "
             "w tej cenie, z najtańszym sklepem i ceną sprawdzaną codziennie.")
    description = ("Kreator prezentu LEGO: podaj wiek, budżet i zainteresowania, a dobierzemy 5 zestawów z najlepszą ceną. "
                   "Pomysł na prezent na urodziny, Mikołajki i święta.")
    ages = "".join(f'<option value="{v}">{e(label)}</option>' for v, label in GIFT_AGES)
    budgets = "".join(f'<button type="button" data-value="{b}" aria-pressed="{str(b == 200).lower()}">do {b} zł</button>'
                      for b in GIFT_FINDER_BUDGETS) + '<button type="button" data-value="" aria-pressed="false">bez limitu</button>'
    interests = "".join(f'<button type="button" data-value="{v}" aria-pressed="false">{e(label)}</button>' for v, label in GIFT_INTERESTS)
    age_links = " · ".join(f'<a href="{root}wiek/{a}/">{e(age_title(a))}</a>' for a in AGES)
    budget_links = " · ".join(f'<a href="{root}prezent/do-{b}-zl/">LEGO na prezent do {b} zł</a>' for b in GIFT_PAGE_BUDGETS)
    faq = "".join(f"<h3>{e(q)}</h3><p>{e(a)}</p>" for q, a in GIFT_FAQ)
    body = f"""{breadcrumbs(root, [(title, None)])}
    <h1>🎁 {e(title)}</h1>
    <p class="lead">{e(intro)}</p>
    <form class="gift-form" onsubmit="return false">
      <label class="field"><strong>Wiek</strong>
        <select id="g-age"><option value="">Dowolny</option>{ages}</select></label>
      <div class="field"><strong>Budżet</strong><div class="chips" id="g-budget">{budgets}</div></div>
      <div class="field"><strong>Co lubi?</strong> <span class="meta">Możesz zaznaczyć kilka albo nic.</span>
        <div class="chips" id="g-interests">{interests}</div></div>
    </form>
    <p class="meta" id="g-count" aria-live="polite">Wczytuję zestawy…</p>
    <ol class="gift-list" id="g-list"></ol>
    <button type="button" class="more" id="g-more" hidden>Pokaż kolejne 5</button>
    <noscript><p>Kreator działa z włączonym JavaScriptem. Bez niego zobacz <a href="{root}prezent/do-100-zl/">LEGO do 100 zł</a>.</p></noscript>
    <section class="about">
      <h2>Pomysł na prezent z LEGO w minutę</h2>
      <p>Nie wiesz, jaki zestaw LEGO kupić na urodziny, Mikołajki albo pod choinkę? Kreator prezentu LEGO dobiera zestawy
        do wieku dziecka, budżetu i tego, co lubi: aut, dinozaurów, Minecrafta, Star Wars, księżniczek Disneya czy Harry'ego Pottera.
        Wszystkie ceny porównujemy codziennie w sklepach, więc od razu widzisz, gdzie kupisz najtaniej.</p>
      <p><strong>Prezent według wieku:</strong> {age_links} · <a href="{root}wiek/dorosli/">LEGO dla dorosłych</a></p>
      <p><strong>Prezent według budżetu:</strong> {budget_links}</p>
      <p><strong>Na święta:</strong> <a href="{root}{CHRISTMAS_PATH}">Prezent LEGO na święta</a> ·
        <a href="{root}kalendarz-adwentowy-{advent_year(dt.date.today())}/">Kalendarze adwentowe LEGO</a> ·
        <a href="{root}kwiaty-lego/">Kwiaty LEGO</a> · <a href="{root}promocje/">Promocje dnia</a></p>
      <h2>Najczęstsze pytania</h2>
      {faq}
    </section>
    <script src="{root}gift.js" defer></script>"""
    jsonld = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in GIFT_FAQ]}
    return layout(root, f"{title} – dobierz zestaw do wieku i budżetu | {SITE_NAME}", description,
                  f"{site_url}/{GIFT_FINDER_PATH}", body, jsonld=jsonld)


def priced_list_page(title: str, intro: str, items: list[tuple[dict, float | None]], canonical: str, empty: str,
                     about: tuple[str, ...] = (), page_title: str | None = None, faq: list[tuple[str, str]] = (),
                     links: list[tuple[str, str]] = (), description: str | None = None) -> str:
    """A landing page whose cards show the given prices (the cheapest offer in stock) instead of the best cost."""
    root = "../../"
    notes = {s["num"]: (price, "") for s, price in items}
    cards = card_list(root, [s for s, _ in items[:LIST_LIMIT]], notes) if items else f'<p class="meta">{e(empty)}</p>'
    body = f"""{breadcrumbs(root, [(title, None)])}
    <h1>{e(title)}</h1>
    <p class="lead">{e(intro)}</p>
    {cards}
    {"".join(f'<p class="about">{e(p)}</p>' for p in about)}
    {f'<section class="about">{faq_html(list(faq))}</section>' if faq else ""}
    {see_also(root, list(links))}"""
    image = next((s["img"] for s, _ in items if s["img"]), "")
    jsonld = {"@context": "https://schema.org", **faq_jsonld(list(faq))} if faq else None
    return layout(root, page_title or f"{title} – ceny i porównanie | {SITE_NAME}", description or intro, canonical, body,
                  jsonld=jsonld, image=image)


def seasonal_pages(sets: list[dict], site_url: str, year: int, today: dt.date | None = None) -> dict[str, str]:
    """Pages for the gift season: advent calendars and gifts within a budget. Maps path to HTML."""
    today = today or dt.date.today()
    out = {}
    rel = f"kalendarz-adwentowy-{year}/"
    calendars = deals.advent_calendars(sets, year)
    themes = sorted({s["theme"] for s, _ in calendars})
    about = (f"Kalendarz adwentowy LEGO (po angielsku LEGO Advent Calendar {year}) ma 24 okienka: w każdym jest mała "
             "figurka albo model do zbudowania, od 1 do 24 grudnia. To popularny prezent na Mikołajki i odliczanie do świąt.",
             (f"W {year} roku LEGO wydało kalendarze z serii: {join_names(themes)}. " if themes else "")
             + "Kalendarze najczęściej tanieją w listopadzie, w czasie Black Friday, a po 1 grudnia szybko znikają ze sklepów.")
    out[rel] = priced_list_page(
        f"Kalendarze adwentowe LEGO {year}",
        f"Wszystkie kalendarze adwentowe LEGO na {year} rok (LEGO Advent Calendar {year}), od najtańszego. "
        "Ceny z polskich sklepów aktualizujemy codziennie, więc łatwo złapiesz promocję przed grudniem.",
        calendars, f"{site_url}/{rel}", "Nie mamy jeszcze kalendarzy na ten rok.", about,
        f"Kalendarz adwentowy LEGO {year} (Advent Calendar) – ceny | {SITE_NAME}")
    for budget in GIFT_PAGE_BUDGETS:
        rel = f"prezent/do-{budget}-zl/"
        out[rel] = gift_budget_page(sets, budget, f"{site_url}/{rel}", today)
    return out


def gift_budget_faq(items: list[tuple[dict, float]], budget: int, xmas: bool, year: int) -> list[tuple[str, str]]:
    faq = []
    if items:
        top = ", ".join(f"LEGO {s['num']} {display_name(s)} ({pln(p)}, {pieces_text(s['pieces'])})" for s, p in items[:3])
        faq.append((f"Jaki zestaw LEGO do {budget} zł wybrać?",
                    f"Dziś najwięcej klocków za {budget} zł dają: {top}. Wybierając prezent, sprawdź też wiek podany na pudełku "
                    "i serię, którą dziecko lubi."))
        by_age: dict[str, int] = {}
        for s, _ in items:
            if s["age_min"] is not None:
                group = "dorosłych" if s["age_min"] >= 16 else "dzieci do 6 lat" if s["age_min"] <= 5 else "dzieci od 6 lat"
                by_age[group] = by_age.get(group, 0) + 1
        if by_age:
            faq.append((f"Czy za {budget} zł kupię LEGO dla dorosłego?",
                        f"Tak, dziś w tej cenie mamy {count_text(by_age.get('dorosłych', 0))} dla dorosłych (16+ i 18+), "
                        f"{by_age.get('dzieci od 6 lat', 0)} dla dzieci od 6 lat i {by_age.get('dzieci do 6 lat', 0)} dla młodszych dzieci."
                        if by_age.get("dorosłych") else
                        f"Dziś w tej cenie nie mamy zestawów 16+ i 18+. Zestawy dla dorosłych znajdziesz w wyższych budżetach."))
    if xmas:
        faq.append((f"Kiedy kupić LEGO na prezent na święta {year}?",
                    "Najlepiej na początku grudnia: ceny są jeszcze po promocjach z Black Friday, a popularne zestawy nie są wyprzedane. "
                    "Przed zamówieniem sprawdź w sklepie termin dostawy, bo tuż przed Wigilią kurierzy mają opóźnienia."))
    faq.append(("Skąd są ceny?",
                "Ceny sprawdzamy codziennie w sklepach internetowych i pokazujemy tylko zestawy dostępne w sprzedaży. "
                "Cena może zmienić się w ciągu dnia, więc przed zakupem sprawdź ją w sklepie."))
    return faq


def gift_budget_page(sets: list[dict], budget: int, canonical: str, today: dt.date) -> str:
    items = deals.gifts(sets, budget)
    xmas = christmas_season(today)
    year = today.year
    occasion = f"na święta {year}" if xmas else "na urodziny i święta"
    intro = (f"{count_text(len(items))} LEGO dostępnych dziś za {budget} zł lub mniej, od tych z największą liczbą klocków. "
             f"Pomysły na prezent {occasion}, z cenami z polskich sklepów aktualizowanymi codziennie.")
    title = f"LEGO na prezent do {budget} zł"
    page_title = (f"LEGO do {budget} zł – prezent na święta {year}, ceny | {SITE_NAME}" if xmas
                  else f"LEGO na prezent do {budget} zł – ceny i porównanie | {SITE_NAME}")
    description = (f"{count_text(len(items))} LEGO do {budget} zł na prezent {occasion}: najwięcej klocków za Twój budżet, "
                   "ceny z polskich sklepów sprawdzane codziennie" + (f", od {pln(min(p for _, p in items))}." if items else "."))
    others = [(f"Prezent do {b} zł", f"prezent/do-{b}-zl/") for b in GIFT_PAGE_BUDGETS if b != budget]
    links = ([("Kreator prezentu", GIFT_FINDER_PATH), ("Prezent na święta", CHRISTMAS_PATH)] + others
             + [(f"Kalendarze adwentowe {advent_year(today)}", f"kalendarz-adwentowy-{advent_year(today)}/"), ("LEGO dla dorosłych", "wiek/dorosli/")])
    about = (GIFT_COPY.get(budget, ""),
             "Wiek dziecka i liczbę klocków widać na każdej karcie. Jeśli szukasz zestawu dla konkretnego wieku albo "
             "zainteresowań, użyj kreatora prezentu: dobierze 5 zestawów w Twoim budżecie.")
    return priced_list_page(title, intro, items, canonical, "Dziś nie mamy zestawów w tej cenie.", tuple(p for p in about if p),
                            page_title, gift_budget_faq(items, budget, xmas, year), links, description)


CHRISTMAS_BUDGETS = [100, 200, 300, 500]  # sections of the Christmas hub
CHRISTMAS_PICKS = 4  # sets shown per budget


def christmas_faq(year: int) -> list[tuple[str, str]]:
    return [
        (f"Do kiedy zamówić LEGO, żeby zdążyło przed świętami {year}?",
         f"Bezpiecznie jest zamówić do {ORDER_BY_DAY} grudnia. Później też się da, ale kurierzy mają przed Wigilią najwięcej "
         "paczek, więc sprawdź w sklepie termin dostawy albo wybierz odbiór w sklepie stacjonarnym."),
        ("Jaki zestaw LEGO kupić dziecku na święta?",
         "Zacznij od wieku na pudełku: dla 2–5 lat duże klocki DUPLO, od 4–6 lat City, Friends i Disney, od 7–9 lat "
         "Technic, Star Wars, Ninjago i Minecraft. Jeśli nie wiesz, co wybrać, kreator prezentu dobierze 5 zestawów "
         "do wieku, budżetu i zainteresowań."),
        ("Jaki prezent LEGO dla dorosłego pod choinkę?",
         "Dorośli najczęściej dostają zestawy 18+: kwiaty LEGO, samochody Technic, Icons i budowle z serii Architecture."),
        ("Czy ceny LEGO spadną przed świętami?",
         "Zwykle nie. Najniższe ceny są w listopadzie, w czasie Black Friday, a w grudniu wiele zestawów drożeje "
         "albo znika ze sklepów. Dlatego warto porównać ceny w kilku sklepach przed zakupem."),
        ("Skąd są ceny?",
         "Ceny sprawdzamy codziennie w sklepach internetowych i pokazujemy tylko zestawy dostępne w sprzedaży. "
         "Cena może zmienić się w ciągu dnia, więc przed zakupem sprawdź ją w sklepie."),
    ]


def christmas_page(sets: list[dict], site_url: str, today: dt.date) -> str:
    """Hub for Christmas gift searches: the best sets per budget, plus links to every gift page."""
    root = "../"
    year = today.year
    sections = []
    shown: set[str] = set()
    for budget in CHRISTMAS_BUDGETS:
        # each budget shows sets above the previous one, so the sections do not repeat each other
        picks = [(s, p) for s, p in deals.gifts(sets, budget) if s["num"] not in shown][:CHRISTMAS_PICKS]
        if not picks:
            continue
        shown.update(s["num"] for s, _ in picks)
        notes = {s["num"]: (p, "") for s, p in picks}
        sections.append(f'<h2>Prezent LEGO do {budget} zł</h2>{card_list(root, [s for s, _ in picks], notes)}'
                        f'<p><a class="more-link" href="{root}prezent/do-{budget}-zl/">Wszystkie zestawy do {budget} zł →</a></p>')
    if not sections:
        sections.append('<p class="meta">Dziś nie mamy cen. Sprawdź jutro, ceny aktualizujemy codziennie.</p>')
    age_links = " · ".join(f'<a href="{root}wiek/{a}/">{e(age_title(a))}</a>' for a in AGES)
    budget_links = " · ".join(f'<a href="{root}prezent/do-{b}-zl/">do {b} zł</a>' for b in GIFT_PAGE_BUDGETS)
    faq = christmas_faq(year)
    intro = (f"Pomysły na prezent LEGO na święta {year} w każdym budżecie: zestawy z największą liczbą klocków za Twoje pieniądze, "
             "z cenami z polskich sklepów sprawdzanymi codziennie.")
    body = f"""{breadcrumbs(root, [("Prezent na święta", None)])}
    <h1>🎄 Prezent LEGO na święta {year}</h1>
    <p class="lead">{e(intro)}</p>
    <p class="xmas-status"><strong>{e(christmas_status(today))}</strong></p>
    <p><a class="cta" href="{root}{GIFT_FINDER_PATH}">✨ Dobierz prezent w kreatorze: wiek, budżet, zainteresowania</a></p>
    {"".join(sections)}
    <section class="about">
      <h2>Więcej pomysłów na prezent</h2>
      <p><strong>Według wieku:</strong> {age_links} · <a href="{root}wiek/dorosli/">LEGO dla dorosłych</a></p>
      <p><strong>Według budżetu:</strong> {budget_links}</p>
      <p><strong>Na święta:</strong> <a href="{root}kalendarz-adwentowy-{advent_year(today)}/">Kalendarze adwentowe LEGO {advent_year(today)}</a> ·
        <a href="{root}{FLOWERS_PATH}">Kwiaty LEGO</a> · <a href="{root}promocje/">Promocje dnia</a> ·
        <a href="{root}{RETIRING_PATH}">Wycofywane wkrótce</a></p>
      {faq_html(faq)}
    </section>"""
    first = next((s for s, _ in deals.gifts(sets, CHRISTMAS_BUDGETS[0]) if s["img"]), None)
    description = (f"Prezent LEGO na święta {year}: najlepsze zestawy do 100, 200, 300 i 500 zł, kreator prezentu "
                   "i ceny z polskich sklepów sprawdzane codziennie. Zobacz, do kiedy zamówić przed Wigilią.")
    return layout(root, f"Prezent LEGO na święta {year} – pomysły do 100, 200, 300 zł | {SITE_NAME}", description,
                  f"{site_url}/{CHRISTMAS_PATH}", body, jsonld={"@context": "https://schema.org", **faq_jsonld(faq)},
                  image=first["img"] if first else "")


def retiring_page(sets: list[dict], site_url: str, eur_rate: float | None, today: dt.date) -> str:
    """Sets LEGO retires soon, grouped by the month they go, with the discount from the list price."""
    root = "../"
    found = deals.retiring(sets, today)[:LIST_LIMIT]
    by_month: dict[str, list[tuple[dict, float | None]]] = {}
    for s, price in found:
        by_month.setdefault(month_text(s["exit_date"]), []).append((s, price))
    sections = []
    for month, items in by_month.items():
        notes = {}
        for s, price in items:
            discount = deals.list_price_discount(s, price, eur_rate)
            notes[s["num"]] = (price, f"−{percent(discount)} vs cena LEGO" if discount and discount >= deals.MIN_DISCOUNT else "")
        sections.append(f'<h2>Wycofanie: {e(month)}</h2>{card_list(root, [s for s, _ in items], notes)}')
    if not sections:
        sections.append('<p class="meta">Nie znamy jeszcze zestawów wycofywanych w najbliższych miesiącach.</p>')
    intro = ("Zestawy LEGO, które producent wkrótce przestanie sprzedawać, od najszybciej wycofywanych. "
             "Po wycofaniu ceny popularnych zestawów często rosną, więc to ostatnia okazja, by kupić je w zwykłej cenie.")
    body = f"""{breadcrumbs(root, [("Wycofywane wkrótce", None)])}
    <h1>LEGO wycofywane wkrótce</h1>
    <p class="lead">{e(intro)}</p>
    <p class="meta">Planowane daty wycofania pochodzą z <a href="https://brickset.com">Brickset</a> i mogą się zmienić.
    Ceny z polskich sklepów aktualizujemy codziennie. To nie jest porada inwestycyjna: nie gwarantujemy, że zestaw zyska na wartości.</p>
    {"".join(sections)}"""
    image = next((s["img"] for s, _ in found if s["img"]), "")
    return layout(root, f"LEGO wycofywane w {today.year} i {today.year + 1} – ostatnia szansa | {SITE_NAME}", intro,
                  f"{site_url}/{RETIRING_PATH}", body, image=image)


CONTACT_EMAIL = "kontakt.klockownik@gmail.com"


def about_page(site_url: str, shops: list[str], affiliates: dict) -> str:
    root = "../"
    programs = [a["name"] for a in affiliates.values()]
    body = f"""{breadcrumbs(root, [("O stronie", None)])}
    <article class="about">
    <h1>O stronie Klockownik</h1>
    <p class="lead">Klockownik to darmowa porównywarka cen zestawów LEGO. Codziennie sprawdzamy ceny w sklepach i pokazujemy,
    gdzie dany zestaw jest najtańszy, razem z historią ceny.</p>
    <h2>Skąd bierzemy ceny</h2>
    <p>Ceny pobieramy automatycznie raz dziennie ze stron sklepów{": " + e(join_names(shops)) if shops else ""}.
    Oferty niedostępne w sklepie nie są pokazywane. Ceny w sklepie mogą zmienić się w ciągu dnia, więc przed zakupem
    zawsze sprawdź cenę na stronie sklepu. Dane o zestawach (liczba klocków, wiek, seria) pochodzą z
    <a href="https://rebrickable.com">Rebrickable</a> i <a href="https://brickset.com">Brickset</a>.</p>
    <h2>Jak zarabiamy</h2>
    <p>Część linków do sklepów to linki partnerskie{" (" + e(join_names(programs + ["webePartners"])) + ")" if programs else ""}.
    Jeśli po kliknięciu coś kupisz, sklep może zapłacić nam niewielką prowizję. Ty nie płacisz więcej, a kolejność ofert
    zależy wyłącznie od ceny. {e(DISCLOSURE)}</p>
    <h2>Prywatność i cookies</h2>
    <p>Klockownik nie zbiera danych osobowych i nie używa własnych plików cookies. Odwiedziny liczymy anonimowo narzędziem
    <a href="https://www.goatcounter.com">GoatCounter</a>, które nie używa cookies i nie śledzi użytkowników.
    Po kliknięciu w link do sklepu lub partnera (np. Amazon, Allegro) obowiązuje polityka prywatności tego serwisu,
    który może zapisać własne pliki cookies, aby przypisać zakup do naszego polecenia.</p>
    <h2>Kontakt</h2>
    <p>Pytania, błędy w cenach, propozycje współpracy: <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a></p>
    <p class="meta">LEGO® jest znakiem towarowym Grupy LEGO, która nie sponsoruje, nie autoryzuje ani nie popiera tej strony.</p>
    </article>"""
    intro = "Czym jest Klockownik, skąd bierzemy ceny LEGO, jak zarabiamy, prywatność i kontakt."
    return layout(root, f"O stronie, kontakt i prywatność | {SITE_NAME}", intro, f"{site_url}/o-stronie/", body)


def pieces_faq(title: str, sets: list[dict]) -> list[tuple[str, str]]:
    """Questions for a piece count page, answered from today's prices: cheapest, best value per piece, biggest."""
    priced = [(s, c) for s in sets if (c := best_cost(s)) is not None]
    if not priced:
        return []
    name = title.replace("LEGO ", "zestaw LEGO ", 1).replace("klocków", "elementów")
    cheapest = min(priced, key=lambda t: t[1])
    value = min((t for t in priced if t[0]["pieces"]), key=lambda t: t[1] / t[0]["pieces"])
    biggest = max(priced, key=lambda t: t[0]["pieces"])
    faq = [(f"Ile kosztuje {name}?",
            f"Dziś najtańszy jest LEGO {cheapest[0]['num']} {display_name(cheapest[0])} za {pln(cheapest[1])}. "
            f"W sprzedaży mamy {count_text(len(priced))} z tego przedziału."),
           ("Który zestaw ma najtańszy klocek?",
            f"Najmniej za klocek płacisz dziś w LEGO {value[0]['num']} {display_name(value[0])}: {per_piece(value[1], value[0]['pieces'])} "
            f"({pln(value[1])} za {pieces_text(value[0]['pieces'])}).")]
    if biggest is not value:
        faq.append(("Jaki jest największy zestaw z tej listy?",
                    f"Najwięcej klocków ma LEGO {biggest[0]['num']} {display_name(biggest[0])}: {pieces_text(biggest[0]['pieces'])}, "
                    f"dziś od {pln(biggest[1])}."))
    return faq


def pieces_page(sets: list[dict], slug: str, title: str, lo: int | None, hi: int | None, site_url: str) -> str:
    rel = f"klocki/{slug}/"
    matching = [s for s in sets if in_range(s, lo, hi)]
    priced = [c for s in matching if (c := best_cost(s)) is not None]
    lead, about = PIECE_COPY.get(slug, (f"{title}: zestawy z cenami z polskich sklepów.", ()))
    query = urlencode({k: v for k, v in (("od", lo), ("do", hi)) if v is not None})
    price_from = f" od {pln(min(priced))}" if priced else ""
    # both words are searched: "lego ponad 1000 elementów" and "lego 1000 klocków"
    elements = title.replace("LEGO ", "").replace("klocków", "elementów")
    page_title = f"{title} (elementów) – {count_text(len(priced))}{price_from}" if priced else None
    description = (f"LEGO {elements}: {count_text(len(priced))} w sprzedaży{price_from}, z ceną za klocek i najniższą ceną z 30 dni. "
                   "Ceny z polskich sklepów sprawdzane codziennie." if priced else lead)
    links = [(t, f"klocki/{s2}/") for s2, t, _, _ in PIECE_RANGES if s2 != slug]
    if lo and lo >= 1000:
        links += [("LEGO dla dorosłych", "wiek/dorosli/"), ("Prezent do 500 zł", "prezent/do-500-zl/")]
    return landing_page("../../", title, lead, matching, query, f"{site_url}/{rel}", title, about=about,
                        page_title=page_title, faq=pieces_faq(title, matching), links=links, description=description,
                        by_value=bool(lo and lo >= VALUE_MIN_PIECES))


def write(out_dir: str, rel: str, content: str) -> None:
    path = os.path.join(out_dir, rel, "index.html") if rel.endswith("/") or rel == "" else os.path.join(out_dir, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def build(sets: list[dict], out_dir: str, site_url: str = DEFAULT_SITE_URL, affiliates: dict | None = None,
          eur_rate: float | None = None, shops: list[str] | None = None) -> int:
    global DISCLOSURE, NO_PRICE_LABEL
    affiliates = affiliates or {}
    DISCLOSURE = " ".join(a.get("disclosure", "") for a in affiliates.values()).strip()
    names = [a["name"] for a in affiliates.values()]
    NO_PRICE_LABEL = f"Sprawdź cenę na {join_names(names)} →" if names else "Brak cen"
    site_url = site_url.rstrip("/")
    today = dt.date.today().isoformat()
    urls: list[tuple[str, str]] = [("", today)]  # (path, lastmod) of the pages we want in Google, hubs first
    set_urls: list[tuple[str, str]] = []

    def publish(rel: str, content: str, lastmod: str = today, into: list | None = None) -> None:
        """Writes the page; it goes into the sitemap unless it is marked noindex."""
        write(out_dir, rel, content)
        if NOINDEX_META not in content:
            (urls if into is None else into).append((rel, lastmod))

    by_theme: dict[str, list[dict]] = {}
    for s in sets:
        by_theme.setdefault(s["theme"], []).append(s)

    for s in sets:
        lastmod = last_price_change(s, today) if has_price(s) else min(f"{s['year']}-01-01", today)  # a fixed day, so the sitemap does not claim daily changes
        publish(set_path(s), set_page(s, related_sets(s, by_theme), site_url, affiliates), lastmod, set_urls)

    xmas = christmas_season(dt.date.today())
    for age in AGES:
        rel = f"wiek/{age}/"
        matching = [s for s in sets if fits_age(s, age)]
        occasion = "prezent na święta" if xmas else "prezent"
        intro = (f"Zestawy LEGO odpowiednie dla dziecka w wieku {age} {plural(age, 'roku', 'lat', 'lat')} według zaleceń producenta. "
                 f"Porównaj ceny i wybierz {occasion} dla {age}-latka lub {age}-latki.")
        links = ([("Kreator prezentu", GIFT_FINDER_PATH)] + [(age_title(a), f"wiek/{a}/") for a in (age - 1, age + 1) if a in AGES]
                 + [(f"Prezent do {b} zł", f"prezent/do-{b}-zl/") for b in GIFT_PAGE_BUDGETS[:4]])
        publish(rel, landing_page("../../", age_title(age), intro, matching, urlencode({"wiek": age}), f"{site_url}/{rel}",
                                  f"Wiek {age} {plural(age, 'rok', 'lata', 'lat')}", age, about=age_about(age),
                                  page_title=f"Klocki LEGO dla {age}-latka i {age}-latki ({age} {plural(age, 'rok', 'lata', 'lat')}) – {occasion}, ceny",
                                  links=links, faq=age_faq(age, matching)))
    adults = [s for s in sets if s["age_min"] is not None and s["age_min"] >= 16]
    publish("wiek/dorosli/", landing_page(
        "../../", "LEGO dla dorosłych", ADULTS_INTRO, adults, urlencode({"wiek": 18}), f"{site_url}/wiek/dorosli/", "Dla dorosłych",
        about=ADULTS_ABOUT, by_value=True))
    publish(FLOWERS_PATH, landing_page("../", FLOWERS_TITLE, FLOWERS_INTRO, [s for s in sets if is_flower(s)], "",
                                       f"{site_url}/{FLOWERS_PATH}", "Kwiaty LEGO", about=FLOWERS_ABOUT, by_value=True))

    for slug, title, lo, hi in PIECE_RANGES:
        publish(f"klocki/{slug}/", pieces_page(sets, slug, title, lo, hi, site_url))

    publish("promocje/", deals_page(sets, site_url, eur_rate))
    publish(BLACK_FRIDAY_PATH, black_friday_page(sets, site_url, eur_rate, dt.date.today(), shops or []))
    publish(RETIRING_PATH, retiring_page(sets, site_url, eur_rate, dt.date.today()))
    publish("o-stronie/", about_page(site_url, shops or [], affiliates))
    publish(GIFT_FINDER_PATH, gift_finder_page(site_url))
    publish(CHRISTMAS_PATH, christmas_page(sets, site_url, dt.date.today()))
    seasonal: dict[str, str] = {}
    for year in range(ADVENT_FIRST_YEAR, advent_year(dt.date.today()) + 1):  # older calendars keep their page
        seasonal |= seasonal_pages(sets, site_url, year)  # the gift pages do not depend on the year
    for rel, content in seasonal.items():
        publish(rel, content)

    themes = sorted(((name, slugify(name)) for name in by_theme if name), key=lambda t: t[0].lower())
    for name, slug in themes:
        rel = f"seria/{slug}/"
        intro, about = THEME_COPY.get(name, (f"Wszystkie zestawy LEGO {name} od 2020 roku z cenami, liczbą klocków i wiekiem.", ()))
        members = by_theme[name]
        prices = [p for _, p in deals.gifts(members, math.inf)]
        budgets = [b for b in SERIES_BUDGETS if any(p <= b for p in prices)]
        title = None
        if budgets:
            title = f"Klocki LEGO {name} – ceny od {pln(min(prices))}, zestawy do {join_names([str(b) for b in budgets])} zł"
        publish(rel, landing_page("../../", f"LEGO {name}", intro, members, urlencode({"seria": name}),
                                  f"{site_url}/{rel}", name, about=about, by_value=name in VALUE_THEMES,
                                  page_title=title, faq=series_faq(name, members), extra=series_budgets("../../", name, members),
                                  links=[(f"Prezent do {b} zł", f"prezent/do-{b}-zl/") for b in budgets]))

    index_path = os.path.join(out_dir, "index.html")
    with open(index_path, encoding="utf-8") as f:
        index = f.read()
    index = (index.replace("<!-- BROWSE -->", browse_nav(themes)).replace("<!-- QUICKNAV -->", quick_nav(""))
             .replace("<!-- BFBANNER -->", season_banner("", dt.date.today())).replace("{{SITE_URL}}", site_url)
             .replace("<!-- DISCLOSURE -->", e(DISCLOSURE)))
    with open(index_path, "w", encoding="utf-8") as f:
        f.write(index)

    urls += set_urls
    sitemap = "".join(f"<url><loc>{e(site_url)}/{u}</loc><lastmod>{m}</lastmod></url>" for u, m in urls)
    write(out_dir, indexnow.KEY_FILE, indexnow.KEY)
    write(out_dir, "robots.txt", f"User-agent: *\nAllow: /\nDisallow: /rolki/\n\nSitemap: {site_url}/sitemap.xml\n")
    write(out_dir, "sitemap.xml",
          f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sitemap}</urlset>\n')
    return len(urls)
