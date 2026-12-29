#!/usr/bin/env python3
"""Check stored booking links, and find the missing ones.

Each link carries `confirmed`, the last day the restaurant's own website still
pointed to it. A link the site has dropped gets `missingSince`, and is replaced
or removed by the rules in `settle`. Resy and OpenTable do not tell scripts
whether a page is live, so the restaurant's site is the test for those. A dead
SevenRooms page answers "not found", so that is checked directly as well.

How a link is found:

NYC Tourism lists an OpenTable number for many restaurants, but some have since
moved to another service. So the restaurant's own website decides: this reads its
home page and reservation pages, and keeps the link found there. The OpenTable
number is used as well only when the website shows no booking link at all, and is
then marked unconfirmed. Results go to public/data/booking-links.json.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

USER_AGENT = "Mozilla/5.0 (compatible; restaurant-week-explorer)"
SERVICES = [
    ("Resy", re.compile(r"https?://(?:www\.)?resy\.com/cities/[\w-]+/(?:venues/)?[\w-]+", re.I)),
    ("OpenTable", re.compile(r"https?://(?:www\.)?opentable\.com/(?:r/[\w-]+|restaurant/profile/\d+)", re.I)),
    ("SevenRooms", re.compile(r"https?://(?:www\.)?sevenrooms\.com/(?:explore|reservations)/[\w-]+(?:/reservations/create/search)?(?!/subscription)(?![\w-])", re.I)),
    ("Tock", re.compile(r"https?://(?:www\.)?exploretock\.com/[\w-]+", re.I)),
    ("Yelp", re.compile(r"https?://(?:www\.)?yelp\.com/reservations/[\w-]+", re.I)),
]
OPENTABLE_ID = re.compile(r"opentable\.com/[^\"'\s<>]*?[?&](?:rid|restref)=(\d+)", re.I)
IGNORED = re.compile(r"exploretock\.com/(?:about|join|privacy|terms|static|api|tock)\b|sevenrooms\.com/reservations/embed\b", re.I)
# Group sites also link their branches in other cities.
RESY_CITY = re.compile(r"resy\.com/cities/([\w-]+)", re.I)
NEW_YORK = {"ny", "new-york-ny", "li"}
ELSEWHERE = re.compile(r"boston|miami|chicago|washington|-dc\b|vegas|london|beach|beverly|hicksville|rutherford|philadelphia|atlantic-city", re.I)
OPENTABLE_PAGE = re.compile(r"opentable\.(?:com|ca)/(?:r/)?([a-z0-9]+(?:-[a-z0-9]+)+)", re.I)
BOOKING_PAGE = re.compile(r'href=["\']([^"\'#]*(?:reserv|book)[^"\']*)["\']', re.I)


def clean(page: str) -> str:
    return html.unescape(page).replace("\\/", "/").replace("\\u002F", "/").replace("\\u0026", "&")


def booking_links(page: str) -> list[tuple[str, str]]:
    """Every distinct booking link on a page, in order of service preference."""
    page = clean(page)
    found: list[tuple[str, str]] = []
    for service, pattern in SERVICES:
        for match in pattern.findall(page):
            city = RESY_CITY.search(match)
            if IGNORED.search(match) or ELSEWHERE.search(match) or (city and city[1].casefold() not in NEW_YORK):
                continue
            if (service, match) not in found:
                found.append((service, match))
    for restaurant_id in OPENTABLE_ID.findall(page):
        link = ("OpenTable", f"https://www.opentable.com/restaurant/profile/{restaurant_id}")
        if link not in found:
            found.append(link)
    return found


class Redirects(HTTPRedirectHandler):
    """Python 3.9 does not follow the 308 redirect."""

    http_error_308 = HTTPRedirectHandler.http_error_302

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, 301 if code == 308 else code, msg, headers, newurl)


urlopen = build_opener(Redirects).open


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
    # The same venue often appears under two addresses; keep the fuller one.
    venues: dict[tuple[str, str], tuple[str, str]] = {}
    for service, url in links:
        parts = [part for part in urlsplit(url).path.split("/") if part not in {"reservations", "create", "search", "venues"}]
        key = (service, parts[-1].casefold())
        if len(url) > len(venues.get(key, ("", ""))[1]):
            venues[key] = (service, url)
    links = list(venues.values())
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


def read_site(site: str) -> list[tuple[str, str]]:
    """The home page and up to three of its reservation pages."""
    try:
        final, page = fetch(site)
    except HTTPError as error:
        root = "{0.scheme}://{0.netloc}/".format(urlsplit(site))
        if error.code != 404 or site.rstrip("/") == root.rstrip("/"):
            raise
        final, page = fetch(root)  # The listed page is gone; the site may not be.
    pages = [(final, page)]
    host = urlsplit(final).netloc
    found = (urljoin(final, html.unescape(link)) for link in BOOKING_PAGE.findall(page))
    for link in [link for link in dict.fromkeys(found) if urlsplit(link).netloc == host and link != final][:3]:
        try:
            pages.append(fetch(link))
        except Exception:  # One broken page must not hide the others.
            continue
    return pages


def decide(name: str, open_table_id: str | None, pages: list[tuple[str, str]]) -> tuple[dict | None, str]:
    """The booking link the restaurant's own pages support."""
    if open_table_id:
        listed = f"https://www.opentable.com/restaurant/profile/{open_table_id}"
        for source, page in pages:
            same = re.search(rf"(?<!\d){open_table_id}(?!\d)", page) and "opentable" in page.casefold()
            named = any(
                not names_other_place(name, f"https://opentable.com/{path}")
                for path in OPENTABLE_PAGE.findall(clean(page))
                if not path.startswith(("opentable", "restaurant-")) and not ELSEWHERE.search(path)
            )
            if same or (named and not booking_links(page)):
                return {"service": "OpenTable", "url": listed, "foundOn": source}, "listing confirmed"
    links: list[tuple[str, str]] = []
    sources = {}
    for source, page in pages:
        for link in booking_links(page):
            if link not in links:
                links.append(link)
                sources[link] = source
    chosen = choose(name, links)
    if chosen:
        return {"service": chosen[0], "url": chosen[1], "foundOn": sources[chosen]}, "found on site"
    return None, "ambiguous" if links else "none"


GRACE = timedelta(days=14)


def venue(url: str) -> str:
    """The part of a booking link that names the restaurant."""
    skip = {"reservations", "create", "search", "venues", "explore", "cities", "r", "restaurant", "profile"}
    parts = [part for part in urlsplit(url).path.split("/") if part and part not in skip]
    return parts[-1].casefold() if parts else ""


def still_linked(link: dict, pages: list[tuple[str, str]]) -> str | None:
    """The page on the restaurant's site that still points to this booking link."""
    host = urlsplit(link["url"]).netloc.replace("www.", "", 1)
    name = venue(link["url"])
    for source, page in pages:
        page = clean(page).casefold()
        if name and host.split(".")[0] in page and re.search(rf"(?<![a-z0-9-]){re.escape(name)}(?![a-z0-9-])", page):
            return source
    return None


def dead(link: dict) -> bool:
    if link["service"] != "SevenRooms":
        return False
    try:
        with urlopen(Request(link["url"], headers={"User-Agent": USER_AGENT}), timeout=12):
            return False
    except HTTPError as error:
        return error.code in (404, 410)
    except Exception:  # A network problem says nothing about the link.
        return False


def settle(stored: dict | None, linked: str | None, is_dead: bool, found: dict | None, outcome: str, today: date) -> tuple[dict | None, str]:
    """Decide what to keep from last time's link and today's evidence."""
    day = today.isoformat()
    if stored and is_dead:
        return ({**found, "confirmed": day, "was": stored["url"]}, "replaced") if found and found["url"] != stored["url"] else (None, "dead")
    if stored and linked:
        kept = {key: value for key, value in stored.items() if key not in ("missingSince", "was")}
        return {**kept, "foundOn": linked, "confirmed": day}, "confirmed"
    if stored and outcome.startswith("error"):
        return stored, "site unreadable"
    if found:
        extra = {"was": stored["url"]} if stored and stored["url"] != found["url"] else {}
        return {**found, "confirmed": day, **extra}, "replaced" if extra else "confirmed" if stored else "new"
    if stored:
        since = stored.get("missingSince", day)
        if today - date.fromisoformat(since) > GRACE:
            return None, "removed"
        return {**stored, "missingSince": since}, "missing"
    return None, outcome


def check(restaurant: dict, stored: dict | None, today: date) -> tuple[str, dict | None, str]:
    reservation = restaurant.get("reservation") or {}
    open_table_id = reservation.get("partner_id") if reservation.get("partner") == "OpenTable" else None
    linked = found = None
    try:
        pages = read_site(restaurant["website"])
        linked = still_linked(stored, pages) if stored else None
        found, outcome = decide(restaurant["name"], open_table_id, pages) if not linked else (None, "")
    except Exception as error:  # A dead website must not stop the run.
        outcome = f"error: {type(error).__name__}"
    link, status = settle(stored, linked, bool(stored) and dead(stored), found, outcome, today)
    return restaurant["slug"], link, status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("public/data/restaurants.json"))
    parser.add_argument("--output", type=Path, default=Path("public/data/booking-links.json"))
    parser.add_argument("--overrides", type=Path, default=Path("overrides.json"))
    parser.add_argument("--workers", type=int, default=24)
    args = parser.parse_args()
    restaurants = json.loads(args.input.read_text("utf-8"))["restaurants"]
    todo = [r for r in restaurants if r.get("website")]
    before = json.loads(args.output.read_text("utf-8")) if args.output.exists() else {}
    previous = before.get("restaurants", {})
    fixed = json.loads(args.overrides.read_text("utf-8"))["booking"] if args.overrides.exists() else {}
    today = date.today()

    def job(restaurant: dict) -> tuple[str, dict | None, str]:
        slug = restaurant["slug"]
        # A hand-made link is tested the same way, but never replaced.
        stored = {key: fixed[slug][key] for key in ("service", "url")} if slug in fixed else previous.get(slug) or before.get("notListed", {}).get(slug)
        return check(restaurant, stored, today)

    links, status, hand = {}, {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        for slug, link, outcome in pool.map(job, todo):
            status[slug] = outcome
            if slug in fixed:
                earlier = before.get("handMade", {}).get(slug, {}).get("confirmed")
                hand[slug] = {"status": outcome, "confirmed": today.isoformat() if outcome == "confirmed" else earlier}
            elif link:
                links[slug] = link
    # Keep answers for restaurants that sat this season out; they often come back.
    listed = {restaurant["slug"] for restaurant in restaurants}
    resting = {slug: link for slug, link in {**before.get("notListed", {}), **previous}.items() if slug not in listed}
    args.output.write_text(
        json.dumps({"checkedAt": today.isoformat(), "restaurants": links, "handMade": hand, "status": status, "notListed": resting}, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"{len(todo)} websites checked, {len(links)} booking links; {dict(Counter(status.values()))}")
    print(Counter(link["service"] for link in links.values()))


if __name__ == "__main__":
    main()
