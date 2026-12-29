#!/usr/bin/env python3
"""Keep a local record of Michelin restaurants in and around New York City.

    python3 scripts/build_michelin.py

Michelin's own site forbids automated reading, so this uses Wikipedia's
year-by-year tables (CC BY-SA 4.0) for stars and Bib Gourmands. Restaurants that
Michelin lists without an award are not on Wikipedia; the ones known so far are in
data/michelin-listed.json, which is incomplete. Restaurants outside Restaurant Week
are kept too. Run it after each year's guide comes out.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

OUTPUT = Path("data/michelin.json")
LISTED = Path("data/michelin-listed.json")
STARS = "List_of_Michelin-starred_restaurants_in_New_York_City"
BIBS = "List_of_Michelin_Bib_Gourmand_restaurants_in_the_United_States"


def wikitext(title: str) -> str:
    url = "https://en.wikipedia.org/w/index.php?" + urlencode({"title": title, "action": "raw"})
    request = Request(url, headers={"User-Agent": "RestaurantListBuilder/1.0 (personal project)"})
    with urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def plain(cell: str) -> str:
    cell = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", cell)
    cell = re.sub(r"\{\{[^{}]*\}\}|<[^>]+>|'{2,}", "", cell)
    return re.sub(r"\s+", " ", cell.replace("&amp;", "&").replace("&nbsp;", " ")).strip(" |")


def award(cell: str) -> str | None:
    stars = re.search(r"stars\s*=\s*(\w+)", cell)
    if stars:
        return stars[1] if stars[1] in {"1", "2", "3", "closed"} else None
    return "bib" if "✅" in cell else None


def cells_of(row: str) -> list[str]:
    row = re.sub(r"<ref[^>]*/>|<ref.*?</ref>", "", row, flags=re.S)
    row = row.replace('|! scope="row"', '| scope="row"')
    cells: list[str] = []
    for line in row.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        if line[0] in "|!":
            cells.extend(line[1:].split("||"))
        elif cells:
            cells[-1] += " " + line
    spread: list[str] = []
    for cell in cells:
        span = re.search(r'colspan="?(\d+)', cell)
        # The attributes before a single pipe are styling, not text.
        text = re.sub(r'^\s*(?:(?:scope|style|colspan|rowspan|class|align)\s*=\s*"?[^"|]*"?;?\s*)+\|?', "", cell)
        spread.extend([text] * (int(span[1]) if span else 1))
    return spread


def tables(text: str):
    """Yield (years, name, cuisine, location, awards by year) for each table row."""
    for table in re.findall(r"^\{\|.*?^\|\}", text, re.S | re.M):
        rows = re.split(r"^\|-.*$", table, flags=re.M)
        header = next((row for row in rows if re.search(r"Name", row) and re.search(r"20\d\d", row)), None)
        if header is None:
            continue
        years = [int(year) for year in re.findall(r"(?:!|\|)\s*(?:scope=\"col\"[^|]*\|)?\s*(20\d\d)\b", header)]
        for row in rows[rows.index(header) + 1 :]:
            cells = cells_of(row)
            if len(cells) < 4 or "Reference" in cells[0]:
                continue
            given = {
                str(year): value
                for year, cell in zip(years, cells[3:])
                if (value := award(cell)) is not None
            }
            yield years, plain(cells[0]), plain(cells[1]), plain(cells[2]), given


def section(text: str, start: str) -> str:
    found = re.search(rf"^=={re.escape(start)}==\s*$(.*?)(?=^==[^=])", text, re.S | re.M)
    if not found:
        raise SystemExit(f"The {start} section is missing; the Wikipedia page changed")
    return found[1]


def main() -> None:
    places: dict[tuple[str, str], dict] = {}
    latest = 0
    for source in (wikitext(STARS), section(wikitext(BIBS), "New York")):
        for years, name, cuisine, location, given in tables(source):
            latest = max(latest, *years)
            key = (name.casefold(), location.split("–")[0].strip().casefold())
            place = places.setdefault(
                key, {"name": name, "cuisine": cuisine, "location": location, "awards": {}}
            )
            if "closed" in given.values():
                place["closed"] = True
            for year, value in given.items():
                if value != "closed":
                    place["awards"][year] = value
    kept = sorted((p for p in places.values() if p["awards"]), key=lambda p: p["name"].casefold())
    for place in kept:
        place["awards"] = dict(sorted(place["awards"].items(), reverse=True))
    listed = json.loads(LISTED.read_text("utf-8"))
    if listed["guideYear"] == latest:
        known = {p["name"].casefold() for p in kept if str(latest) in p["awards"]}
        by_name = {p["name"].casefold(): p for p in kept}
        for entry in listed["restaurants"]:
            key = entry["name"].casefold()
            if key in known:
                continue
            if key not in by_name:
                kept.append({**entry, "awards": {}})
                by_name[key] = kept[-1]
            by_name[key]["awards"] = {str(latest): "listed", **by_name[key]["awards"]}
        kept.sort(key=lambda p: p["name"].casefold())
    now = [p["awards"].get(str(latest)) for p in kept]
    counts = {value: now.count(value) for value in ("3", "2", "1", "bib", "listed")}
    if sum(counts.values()) - counts["listed"] < 100:
        raise SystemExit(f"Only {counts} found for {latest}; not saving")
    OUTPUT.write_text(
        json.dumps(
            {
                "guideYear": latest,
                "checkedAt": date.today().isoformat(),
                "sources": [f"https://en.wikipedia.org/wiki/{STARS}", f"https://en.wikipedia.org/wiki/{BIBS}#New_York"],
                "license": "CC BY-SA 4.0",
                "restaurants": kept,
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        "utf-8",
    )
    print(f"{len(kept)} restaurants since 2006; {latest} guide: {counts}")


if __name__ == "__main__":
    main()
