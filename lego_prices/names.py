"""Polish set names, picked from the product names the shops use.

The catalog has English names only, while people search in Polish ("lego zamek hogwart"). Every scrape
saves the shops' product names to data/shop_names.csv; here they are stripped of everything that is not
the set's own name, and the wording most shops agree on wins.
"""
import csv
import os
import re
import unicodedata
from collections import defaultdict

# On a tie the shop listed first wins. MediaMarkt is left out: it often gives only the color, or capitals.
SHOPS = ["morele-pl", "planetaklockow-pl", "swiatksiazki-pl", "taniaksiazka-pl", "neonet-pl"]

# Series and sub-series names shops put before the set name; the longest match goes first.
SERIES = sorted("""
3 w 1|3w1|Animal Crossing|Animation|Architecture|Art|Avatar|Batman|Bluey|Botanicals|Botanical Collection|BrickHeadz|City|Classic
Creator|Creator 3 w 1|Creator 3w1|Creator Expert|DC|DC Batman|DC Super Heroes|Despicable Me 4|Disney|Disney Animation|Disney Classic
Disney Junior|Exclusive|Exclusive But|Lord of the Rings|Disney Junior Marvel|Disney Princess|Disney Pixar|Disney Specials|Disney Wish|DOTS|DREAMZzz|DUPLO|DUPLO Bluey|DUPLO Disney
DUPLO Marvel|DUPLO Town|Editions|Editions Formula 1|Editions Sports|Education|Fortnite|Friends|Gabby's Dollhouse|Harry Potter|Horizon Adventures
Hidden Side|Iconic|Icons|Icons Botanicals|Ideas|Indiana Jones|Jurassic Park|Jurassic World|Koci Domek Gabi|Koci Domek Gabby
KPop Demon Hunters|Mandalorian|Marvel|Marvel Super Heroes|Marvel Spider-Man|Minecraft|Minifigures|Minions|Minionki|Monkie Kid|Nike
Ninjago|One Piece|Pokemon|Pokemon Smart Play|Pixar|Princess|Seasonal|Sezonowe|Shrek|Smart Play|Sonic|Sonic the Hedgehog|Speed Champions
Spidey|Star Wars|Star Wars Smart Play|Super Heroes|Super Heroes DC|Super Heroes Marvel|Super Mario|Technic|The Legend of Zelda|Toy Story|Town
Trolls|VIDIYO|Wednesday|Wicked|Xtra
""".replace("\n", "|").strip("|").split("|"), key=len, reverse=True)

OTHER_NUMBER = re.compile(r"\b\d{6,}\b")  # a shop's own product code
SEPARATORS = " \t-–—:;,.|/"
JUNK = re.compile(r"\(\s*\)|\b\d+\s*(?:el|elem|elementów|szt|klocków)\b\.?|\bklocki\b\s*$|^\s*klocki\b|\bzestaw klocków\b|"
                  r"\bod \d+ lat\b|\b\d+\+", re.I)
MIN_CHARS = 3
# Words of a listing that describes the offer, or that is not in Polish, rather than naming the set
REJECT = re.compile(r"^(?:lego\w*|expert|seria)\b|\b(?:the|is|for|and|with|of|polybag|worek foliowy|zapieczętowany)\b"
                    r"|\(\s*\)| - - |\bLEGO\b.*\bzestaw", re.I)


CONTINUES = re.compile(r"(?:i|kontra|vs\.?|z|ze|w|we|na)\s", re.I)


def fold(text: str) -> str:
    """Lower case without Polish marks, for comparing: "Żółw" -> "zolw"."""
    text = unicodedata.normalize("NFD", text.lower().replace("ł", "l"))
    return "".join(c for c in text if not unicodedata.combining(c))


def key(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", fold(text)))


_SERIES_START = re.compile("^(?:" + "|".join(re.escape(fold(s)) for s in SERIES) + r")(?![\w'’-])")


def clean(raw: str, set_num: str) -> str:
    """"Lego Star Wars Hełm mrocznego szturmowca (75343)" -> "Hełm mrocznego szturmowca"; "" when nothing is left."""
    text = re.sub(r"\(R\)|[®™©]|<[^>]+>", "", raw, flags=re.I)
    text = re.sub(rf"\(?\b{re.escape(set_num)}\b\)?", " ", text)
    text = re.sub(r"\(\s*(?:lego|klocki)?\s*\)", " ", text, flags=re.I)
    text = JUNK.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(SEPARATORS)
    text = re.sub(r"^(?:klocki\s+)?(?:lego\b\W*)+(?:klocki\b)?", "", text, flags=re.I).strip(SEPARATORS)
    text = unicodedata.normalize("NFC", text)  # one character per letter, so fold() keeps the length
    while m := _SERIES_START.match(fold(text)):
        rest = text[m.end():].strip(SEPARATORS)
        if CONTINUES.match(rest):  # "Sonic i biwakowa bitwa": the series is a character here
            break
        text = rest
    text = re.sub(r"\s+([,.:;])", r"\1", text)
    if len(re.findall(r"[^\W_]", text)) < MIN_CHARS or OTHER_NUMBER.search(text):
        return ""
    if REJECT.search(text):
        return ""
    if text.isupper() and " " in text:  # shouting; capitals inside cannot be restored
        return ""
    if text.count("(") != text.count(")"):
        text = text.replace("(", "").replace(")", "")
    return text[0].upper() + text[1:]


def pick(names: dict[str, str], set_num: str, english: str) -> str | None:
    """The Polish name for one set from {shop: product name}, or None when the shops only repeat the English one."""
    votes: dict[str, list[str]] = defaultdict(list)
    for shop in SHOPS:  # in order of trust, so ties and spellings go to the first shop
        if shop in names and (name := clean(names[shop], set_num)):
            votes[key(name)].append(name)
    known = set(key(english).split())
    votes = {k: v for k, v in votes.items() if not set(k.split()) <= known}
    if not votes:
        return None
    return max(votes.values(), key=len)[0]


def load(path: str, english: dict[str, str]) -> dict[str, str]:
    """Set number -> Polish name, for the sets in `english` (set number -> catalog name)."""
    if not os.path.exists(path):
        return {}
    by_set: dict[str, dict[str, str]] = defaultdict(dict)
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            by_set[row["set_num"]][row["shop"]] = row["name"]
    found = {n: pick(names, n, english[n]) for n, names in by_set.items() if n in english}
    return {n: name for n, name in found.items() if name}
