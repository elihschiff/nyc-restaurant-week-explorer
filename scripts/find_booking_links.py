#!/usr/bin/env python3
"""Find each restaurant's own online booking link.

NYC Tourism only records OpenTable IDs. For every other restaurant this reads the
restaurant's website (home page, then its reservations page) and keeps the first
link to a known booking service. Results go to public/data/booking-links.json.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

USER_AGENT = "Mozilla/5.0 (compatible; restaurant-week-explorer)"
SERVICES = [
    ("Resy", re.compile(r"https?://(?:www\.)?resy\.com/cities/[\w-]+/(?:venues/)?[\w-]+", re.I)),
    ("OpenTable", re.compile(r"https?://(?:www\.)?opentable\.com/(?:r/[\w-]+|restaurant/profile/\d+)", re.I)),
    ("SevenRooms", re.compile(r"https?://(?:www\.)?sevenrooms\.com/(?:explore|reservations)/[\w-]+(?:/reservations/create/search)?", re.I)),
    ("Tock", re.compile(r"https?://(?:www\.)?exploretock\.com/[\w-]+", re.I)),
    ("Yelp", re.compile(r"https?://(?:www\.)?yelp\.com/reservations/[\w-]+", re.I)),
]
OPENTABLE_ID = re.compile(r"opentable\.com/[^\"'\s<>]*?[?&](?:rid|restref)=(\d+)", re.I)
IGNORED = re.compile(r"exploretock\.com/(?:about|join|privacy|terms|static|api|tock)\b", re.I)
BOOKING_PAGE = re.compile(r'href=["\']([^"\'#]*(?:reserv|book)[^"\']*)["\']', re.I)


def clean(page: str) -> str:
    return html.unescape(page).replace("\\/", "/").replace("\\u002F", "/").replace("\\u0026", "&")


def booking_links(page: str) -> list[tuple[str, str]]:
    """Every distinct booking link on a page, in order of service preference."""
    page = clean(page)
    found: list[tuple[str, str]] = []
    for service, pattern in SERVICES:
        for match in pattern.findall(page):
            if not IGNORED.search(match) and (service, match) not in found:
                found.append((service, match))
    for restaurant_id in OPENTABLE_ID.findall(page):
        link = ("OpenTable", f"https://www.opentable.com/restaurant/profile/{restaurant_id}")
        if link not in found:
            found.append(link)
    return found


def fetch(url: str) -> tuple[str, str]:
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    with urlopen(request, timeout=12) as response:
        return response.geturl(), response.read(2_000_000).decode("utf-8", "replace")


def words(value: str) -> set[str]:
    stop = {"the", "nyc", "new", "york", "restaurant", "and", "bar", "at", "by", "ny"}
    return set(re.findall(r"[a-z0-9]+", value.casefold())) - stop


def names_other_place(name: str, url: str) -> bool:
    """True when a readable link leaves out the restaurant's leading name.

    Nougatine's site links to its sister room Jean-Georges, for example.
    """
    path = "".join(re.findall(r"[a-z0-9]+", urlsplit(url).path.casefold()))
    if re.search(r"profile\d+$", path):
        return False
    leading = next((w for w in re.findall(r"[a-z0-9]+", name.casefold()) if len(w) > 2 and w in words(name)), "")
    return leading[:3] not in path


def choose(name: str, links: list[tuple[str, str]]) -> tuple[str, str] | None:
    """One link is unambiguous; with several (group sites), the name must match."""
    links = [link for link in links if not names_other_place(name, link[1])]
    if len(links) <= 1:
        return links[0] if links else None
    wanted = words(name)
    scored = []
    for service, url in links:
        path = words(urlsplit(url).path.replace("-", " "))
        squashed = "".join(re.findall(r"[a-z0-9]+", urlsplit(url).path.casefold()))
        scored.append((sum(word in path or word in squashed for word in wanted), (service, url)))
    best = max(score for score, _ in scored)
    top = [link for score, link in scored if score == best]
    if best < max(1, len(wanted) - 1) or len({service for service, _ in top}) != len(top):
        return None
    return top[0]


def find(restaurant: dict) -> tuple[str, dict | None, str]:
    slug, site = restaurant["slug"], restaurant["website"]
    try:
        final, page = fetch(site)
        links = booking_links(page)
        source = final
        if not links:
            host = urlsplit(final).netloc
            pages = [urljoin(final, html.unescape(link)) for link in BOOKING_PAGE.findall(page)]
            for link in list(dict.fromkeys(pages))[:2]:
                if urlsplit(link).netloc == host:
                    source, page = fetch(link)
                    links = booking_links(page)
                    if links:
                        break
        chosen = choose(restaurant["name"], links)
        if chosen:
            return slug, {"service": chosen[0], "url": chosen[1], "foundOn": source}, "found"
        return slug, None, "ambiguous" if links else "none"
    except Exception as error:  # A dead website must not stop the run.
        return slug, None, f"error: {type(error).__name__}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("public/data/restaurants.json"))
    parser.add_argument("--output", type=Path, default=Path("public/data/booking-links.json"))
    parser.add_argument("--workers", type=int, default=24)
    args = parser.parse_args()
    restaurants = json.loads(args.input.read_text("utf-8"))["restaurants"]
    todo = [r for r in restaurants if r.get("website") and not (r.get("reservation") or {}).get("partner_id")]
    previous = json.loads(args.output.read_text("utf-8"))["restaurants"] if args.output.exists() else {}
    links, outcomes = {}, Counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        for slug, link, outcome in pool.map(find, todo):
            outcomes[outcome] += 1
            # Keep the last good link when a site is only temporarily down.
            link = link or (previous.get(slug) if outcome.startswith("error") else None)
            if link:
                links[slug] = link
    args.output.write_text(
        json.dumps({"checkedAt": date.today().isoformat(), "restaurants": links}, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"{len(todo)} websites checked, {len(links)} booking links; {dict(outcomes)}")
    print(Counter(link["service"] for link in links.values()))


if __name__ == "__main__":
    main()
