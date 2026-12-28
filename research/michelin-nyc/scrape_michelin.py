#!/usr/bin/env python3
"""Collect MICHELIN Guide NYC restaurant data from licensed/authorized HTML."""

import argparse
import csv
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

HOST = "https://guide.michelin.com"
START_URL = HOST + "/us/en/new-york-state/new-york/restaurants?view=list"
BOROUGHS = ("Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
AWARD_FILTERS = {
    "3-stars-michelin": "3 Stars",
    "2-stars-michelin": "2 Stars",
    "1-star-michelin": "1 Star",
    "bib-gourmand": "Bib Gourmand",
    "the-plate-michelin": "Selected Restaurants",
}
FIELDS = (
    "michelin_id", "name", "guide_url", "city", "borough", "in_nyc", "region",
    "country", "full_address", "street_address", "postal_code", "latitude",
    "longitude", "map_url", "distinction", "stars", "bib_gourmand",
    "michelin_selected", "green_star", "guide_year", "award_label",
    "award_code", "listing_award_code", "cuisines", "price", "price_level",
    "price_description", "currency", "good_for", "dietary_options",
    "dietary_options_complete", "facilities_services", "payment_methods",
    "opening_hours", "phone", "website", "bookable_on_guide", "booking_provider",
    "booking_url", "chef_name", "featured_in", "associated_hotel", "image_urls",
    "review_published_at", "review_text", "listing_page", "detail_status", "detail_error",
)


class FetchError(Exception):
    """A missing or unavailable source page."""


class BlockedError(FetchError):
    """Stop live requests after access is denied or rate-limited."""


def clean(value):
    return " ".join(str(value).split()) if value is not None else None


def node_text(node):
    return clean(node.get_text(" ", strip=True)) if node else None


def split_values(value):
    if isinstance(value, list):
        return [clean(item) for item in value if clean(item)]
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def unique(values):
    return list(dict.fromkeys(value for value in values if value))


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def boolean(value):
    if value is None:
        return None
    normalized = str(value).strip().lower()
    if normalized in ("true", "yes", "1"):
        return True
    if normalized in ("false", "no", "0", ""):
        return False
    return None


def absolute(href):
    return urljoin(HOST, href) if href else None


def public_guide_url(url):
    parsed = urlsplit(url)
    return parsed.scheme == "https" and parsed.netloc == "guide.michelin.com"


def price_fields(value):
    value = clean(value)
    match = re.fullmatch(r"\${1,4}", value or "")
    return {"price": value, "price_level": len(value) if match else None}


def distinction_fields(code, fallback=None, selected_if_blank=False):
    """Translate explicit Michelin codes; unknown values remain unknown."""
    original = clean(code)
    for value in (original, fallback):
        normalized = re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()
        for count, word in ((3, "three"), (2, "two"), (1, "one")):
            if re.match(rf"^(?:{count}|{word}) star(?:s)?(?: |$)", normalized):
                return {"distinction": f"{count} Star{'s' if count != 1 else ''}", "stars": count,
                        "bib_gourmand": False, "michelin_selected": False, "award_code": original}
        if normalized in ("bib", "bib gourmand") or normalized.startswith("bib gourmand "):
            return {"distinction": "Bib Gourmand", "stars": 0, "bib_gourmand": True,
                    "michelin_selected": False, "award_code": original}
        if normalized in ("michelin plate", "the plate michelin", "plate", "selected restaurants", "michelin selected", "selected"):
            return {"distinction": "Selected Restaurants", "stars": 0, "bib_gourmand": False,
                    "michelin_selected": True, "award_code": original}
    if selected_if_blank and not original and not fallback:
        return {"distinction": "Selected Restaurants", "stars": 0, "bib_gourmand": False,
                "michelin_selected": True, "award_code": original}
    return {"distinction": None, "stars": None, "bib_gourmand": None,
            "michelin_selected": None, "award_code": original}


def green_star(marker, badge):
    if badge:
        for img in badge.select("img"):
            label = " ".join(str(img.get(key, "")) for key in ("src", "alt", "title"))
            if re.search(r"green[-_ ]?star|etoile[-_ ]?verte", label, re.I):
                return True
    if marker and marker.has_attr("data-green-star"):
        value = str(marker["data-green-star"]).strip()
        return boolean(value) if boolean(value) is not None else True
    return None


def location_fields(city, district):
    city = clean(city)
    district = clean(district)
    for borough in BOROUGHS:
        if (district or "").lower() == borough.lower() or (city or "").lower() == borough.lower():
            return {"city": city, "borough": borough, "in_nyc": True}
    if city and city.lower() in ("new york", "new york city", "nyc"):
        return {"city": city, "borough": None, "in_nyc": True}
    return {"city": city, "borough": None, "in_nyc": False if city else None}


def new_record():
    return dict.fromkeys(FIELDS)


def parse_card(card, page_url):
    title = card.select_one("h3.card__menu-content--title")
    # The title and overlay currently link to a map/list URL. The photo link
    # contains the canonical restaurant detail path, including Brooklyn slugs.
    link = card.select_one('a[href*="/restaurant/"]')
    if not title or not link or not re.fullmatch(r"\d+", card.get("data-id", "")):
        raise ValueError("Restaurant result is missing its name, ID or detail URL")
    url = absolute(link.get("href"))
    if not public_guide_url(url):
        raise ValueError(f"Unexpected restaurant URL {url}")
    marker = card.select_one(".js-bookmark-restaurant")
    attrs = marker.attrs if marker else {}
    scores = card.select(".card__menu-footer--score")
    place = node_text(scores[0]) if scores else None
    city = attrs.get("data-dtm-city") or (place.split(",")[0] if place else None)
    cost_cuisine = node_text(scores[1]) if len(scores) > 1 else ""
    parts = re.split(r"\s*·\s*", cost_cuisine, maxsplit=1)
    price = parts[0] if len(parts) == 2 and parts[0].startswith("$") else None
    cuisines = split_values(parts[-1]) if parts[-1] and not parts[-1].startswith("$") else []
    badge = card.select_one(".card__menu-content--distinction")
    code = attrs.get("data-distinction") or card.get("data-map-pin-name")
    # A blank distinction in a genuine result is the guide's Selected category.
    known_blank = (marker is not None and marker.has_attr("data-distinction")) or card.has_attr("data-map-pin-name")
    award = distinction_fields(code, attrs.get("data-dtm-distinction"), known_blank)
    gallery = card.select_one("[data-gallery-image]")
    photos = gallery.get("data-gallery-image", "").split(",") if gallery else []
    hotel = card.select_one('a.card__menu-footer--restaurant[href*="/hotels-stays/"]')
    result = new_record()
    result.update({
        "michelin_id": str(card["data-id"]), "name": node_text(title), "guide_url": url,
        "region": attrs.get("data-dtm-region") or None, "country": place.split(",")[-1].strip() if place else None,
        "latitude": number(card.get("data-lat")), "longitude": number(card.get("data-lng")),
        "listing_award_code": code or "", "green_star": green_star(marker, badge),
        "cuisines": cuisines, "bookable_on_guide": boolean(attrs.get("data-dtm-online-booking")),
        "chef_name": attrs.get("data-dtm-chef") or None,
        "associated_hotel": {"name": node_text(hotel), "url": absolute(hotel.get("href"))} if hotel else None,
        "image_urls": unique([link.get("ci-bg-url"), *photos]),
        "listing_page": page_url, "detail_status": "not_requested",
    })
    result.update(location_fields(city, attrs.get("data-dtm-district")))
    result.update(award)
    result.update(price_fields(price))
    return result


def parse_list(html, page_url):
    soup = BeautifulSoup(html, "html.parser")
    stats = node_text(soup.select_one("h1")) or ""
    match = re.search(r"([\d,]+)\s*[-–]\s*([\d,]+)\s+of\s+([\d,]+)\s+restaurants?", stats, re.I)
    if not match:
        raise ValueError(f"Could not read result range from listing title {stats!r}")
    first, last, total = (int(value.replace(",", "")) for value in match.groups())
    # The page also contains hidden recommendations for unrelated cities.
    containers = soup.select(".js-restaurant__list_items")
    if not containers:
        raise ValueError("Main restaurant list container is missing")
    cards = soup.select(".js-restaurant__list_items .js-restaurant__list_item")
    rows = [parse_card(card, page_url) for card in cards]
    if len(rows) != last - first + 1:
        raise ValueError(f"Listing claims {last - first + 1} results, parsed {len(rows)}")
    filters = []
    for item in soup.select('input[name="awards"][data-url], input[name="diet"][data-url]'):
        label = item.parent.select_one(".name, .filter--title")
        count = node_text(item.parent.select_one(".counter"))
        filters.append({"group": item.get("name"), "code": item.get("value"), "label": node_text(label),
                        "url": absolute(item.get("data-url")), "count": int(count.replace(",", "")) if count and count.replace(",", "").isdigit() else None})
    return rows, (first, last, total), filters


def find_restaurant_schema(soup):
    def objects(value):
        if isinstance(value, list):
            for entry in value:
                yield from objects(entry)
        elif isinstance(value, dict):
            yield value
            if "@graph" in value:
                yield from objects(value["@graph"])

    for script in soup.select('script[type="application/ld+json"]'):
        try:
            for obj in objects(json.loads(script.get_text())):
                kind = obj.get("@type", [])
                if kind == "Restaurant" or (isinstance(kind, list) and "Restaurant" in kind):
                    return obj
        except (ValueError, TypeError):
            continue
    return {}


def parse_detail(html, base, include_review=False):
    soup = BeautifulSoup(html, "html.parser")
    sheet = soup.select_one(".data-sheet")
    schema = find_restaurant_schema(soup)
    if not sheet or not schema or not schema.get("name"):
        raise ValueError("Restaurant data sheet or Restaurant JSON-LD is missing")
    marker = sheet.select_one(".js-bookmark-restaurant")
    attrs = marker.attrs if marker else {}
    detail_id = attrs.get("data-pid") or attrs.get("data-restaurant-id")
    if base.get("michelin_id") and detail_id and str(detail_id) != base["michelin_id"]:
        raise ValueError(f"Detail ID {detail_id} differs from listing ID {base['michelin_id']}")
    record = dict(base)
    address = schema.get("address") or {}
    if not isinstance(address, dict):
        address = {"streetAddress": address}
    geo = schema.get("geo") or {}
    review = schema.get("review") or {}
    award = schema.get("award") or {}
    if isinstance(award, list):
        award = next((entry for entry in award if isinstance(entry, dict)), {})
    if not isinstance(award, dict):
        award = {"awardFor": award}
    if not isinstance(review, dict):
        review = {}
    info = {}
    for row in sheet.select(".data-sheet__block--row"):
        label = node_text(row.select_one(".label"))
        if label:
            info[label.rstrip(":").lower()] = node_text(row.select_one(".data-sheet__block--text:not(.label)"))
    normalized_award = distinction_fields(attrs.get("data-distinction"), attrs.get("data-dtm-distinction") or award.get("awardFor") or schema.get("starRating"))
    if normalized_award["distinction"]:
        record.update(normalized_award)
    detail_green = green_star(marker, sheet.select_one(".data-sheet__badge-container"))
    booking = soup.select_one("a.js-restaurant-book-btn[href]")
    website = soup.select_one('a[data-event="CTA_website"][href]')
    phone = soup.select_one('a[data-event="CTA_tel"]')
    facilities = soup.select_one("#modal-restaurant-facilities")
    hours = {}
    for item in soup.select(".card-borderline__content"):
        day = node_text(item.select_one(".card--title"))
        if day in DAYS:
            hours[day] = unique(node_text(slot) for slot in item.select(".card--content"))
    featured = [{"title": node_text(link), "url": absolute(link.get("href"))}
                for link in soup.select(".data-sheet__recommendations--list a[href]")]
    gallery = unique(img.get("data-ci-src") for img in soup.select("#js-gallery-masthead .modal__gallery-image img[data-ci-src]"))
    if not gallery:
        gallery = unique(img.get("ci-src") for img in soup.select(".masthead__gallery-image-item img[ci-src]"))
    canonical = soup.select_one('link[rel="canonical"][href]')
    canonical_url = canonical.get("href") if canonical else schema.get("url")
    record.update({
        "michelin_id": str(detail_id) if detail_id else base.get("michelin_id"),
        "name": schema.get("name") or base.get("name"),
        "guide_url": canonical_url if canonical_url and public_guide_url(canonical_url) else base.get("guide_url"),
        "region": address.get("addressRegion") or base.get("region"),
        "country": address.get("addressCountry") or base.get("country"),
        "full_address": node_text(sheet.select_one(".data-sheet__detail-info > .data-sheet__block .data-sheet__block--text")),
        "street_address": address.get("streetAddress"), "postal_code": address.get("postalCode"),
        "latitude": number(schema.get("latitude", geo.get("latitude", base.get("latitude")))),
        "longitude": number(schema.get("longitude", geo.get("longitude", base.get("longitude")))),
        "map_url": schema.get("hasMap"), "green_star": detail_green if detail_green is not None else base.get("green_star"),
        "guide_year": award.get("dateAwarded"), "award_label": award.get("awardFor") or schema.get("starRating"),
        "cuisines": split_values(info.get("cuisine") or schema.get("servesCuisine")) or base.get("cuisines"),
        "price_description": schema.get("priceRange"), "currency": schema.get("currenciesAccepted"),
        "good_for": split_values(info.get("good for")),
        "facilities_services": unique(node_text(item) for item in facilities.select("ul li")) if facilities else None,
        "payment_methods": split_values(schema.get("paymentAccepted")) if schema.get("paymentAccepted") is not None else None,
        "opening_hours": hours or None, "phone": schema.get("telephone") or node_text(phone),
        "website": website.get("href") if website else None,
        "bookable_on_guide": boolean(attrs.get("data-dtm-online-booking", schema.get("acceptsReservations"))),
        "booking_provider": (booking.get("data-restaurant-booking") or booking.get("data-dtm-partner")) if booking else None,
        "booking_url": booking.get("href") if booking else None,
        "chef_name": attrs.get("data-dtm-chef") or base.get("chef_name"), "featured_in": featured,
        "image_urls": gallery or base.get("image_urls"), "review_published_at": review.get("datePublished"),
        "detail_status": "ok", "detail_error": None,
    })
    record.update(location_fields(address.get("addressLocality") or base.get("city"), attrs.get("data-dtm-district") or base.get("borough")))
    if info.get("price"):
        record.update(price_fields(info["price"]))
    if not record["guide_year"]:
        description = soup.select_one('meta[name="description"]')
        match = re.search(r"\b(20\d{2}) MICHELIN Guide\b", description.get("content", "") if description else "")
        record["guide_year"] = match.group(1) if match else None
    if include_review:
        record["review_text"] = node_text(soup.select_one("#js-restaurant__main-desc")) or review.get("description")
    return record


class PageStore:
    def __init__(self, directory, offline=False, refresh=False, delay=1.5):
        self.directory = directory
        self.offline = offline
        self.refresh = refresh
        self.delay = delay
        self.last_request = 0.0

    def get(self, url, key):
        if not public_guide_url(url):
            raise FetchError(f"Unexpected source URL {url}")
        path = self.directory / (key + ".html")
        if path.is_file() and not self.refresh:
            return path.read_text(encoding="utf-8")
        if self.offline:
            raise FetchError(f"Missing HTML file {path}")
        for attempt in range(3):
            time.sleep(max(0.0, self.delay - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            request = Request(url, headers={"User-Agent": "NYC-Michelin-Research/1.0", "Accept": "text/html", "Accept-Language": "en-US,en;q=0.9"})
            try:
                with urlopen(request, timeout=30) as response:
                    if not public_guide_url(response.geturl()):
                        raise FetchError(f"Unexpected redirect to {response.geturl()}")
                    html = response.read().decode(response.headers.get_content_charset() or "utf-8", errors="replace")
                path.parent.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix(".html.tmp")
                temporary.write_text(html, encoding="utf-8")
                temporary.replace(path)
                return html
            except HTTPError as exc:
                if exc.code in (401, 403, 429):
                    raise BlockedError(f"HTTP {exc.code} for {url}; stopping live requests") from exc
                if exc.code < 500 or attempt == 2:
                    raise FetchError(f"HTTP {exc.code} for {url}") from exc
            except (URLError, TimeoutError) as exc:
                if attempt == 2:
                    raise FetchError(f"Failed to fetch {url}: {exc}") from exc
            time.sleep(2 ** attempt)
        raise FetchError(f"Failed to fetch {url}")


def paginated_url(start_url, page):
    if page == 1:
        return start_url
    parsed = urlsplit(start_url)
    path = parsed.path.rstrip("/") + f"/page/{page}"
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, ""))


def collect_listing(store, start_url, prefix, max_pages=None):
    rows = {}
    filters = []
    errors = []
    expected = None
    previous_end = 0
    page = 1
    pages_read = 0
    blocked = False
    while True:
        url = paginated_url(start_url, page)
        try:
            html = store.get(url, f"{prefix}-{page}")
            current, (first, last, total), page_filters = parse_list(html, url)
            if first != previous_end + 1 or (expected is not None and expected != total):
                raise ValueError(f"Unexpected listing range {first}-{last} of {total}; pagination or selection changed")
        except (FetchError, ValueError) as exc:
            errors.append(str(exc))
            blocked = isinstance(exc, BlockedError)
            break
        if page == 1:
            filters = page_filters
            expected = total
        pages_read += 1
        for record in current:
            identifier = record["michelin_id"]
            if identifier in rows:
                errors.append(f"Duplicate restaurant ID {identifier} on page {page}")
            else:
                rows[identifier] = record
        print(f"{prefix}: page {page}, {len(rows)}/{expected} unique results", file=sys.stderr)
        previous_end = last
        if last >= total or (max_pages and page >= max_pages):
            break
        page += 1
    complete = expected is not None and len(rows) == expected and not errors
    return rows, filters, {"expected_count": expected, "actual_count": len(rows), "pages": pages_read,
                           "complete": complete, "errors": errors, "blocked": blocked}


def enrich_dietary_options(store, rows, filters, report):
    diet_filters = [item for item in filters if item["group"] == "diet"]
    for record in rows.values():
        record["dietary_options"] = []
        record["dietary_options_complete"] = False
    results = {}
    for item in diet_filters:
        code = item["code"]
        matches, _, status = collect_listing(store, item["url"], f"diet-{code}")
        if item["count"] is not None and status["expected_count"] != item["count"]:
            status["errors"].append(f"Filter count changed from {item['count']} to {status['expected_count']}")
            status["complete"] = False
        unknown = set(matches) - set(rows)
        if unknown:
            status["errors"].append(f"Filter contains {len(unknown)} IDs absent from the main listing")
            status["complete"] = False
        results[code] = status
        for identifier in set(matches) & set(rows):
            rows[identifier]["dietary_options"].append(item["label"] or code)
        if status["blocked"]:
            break
    complete = bool(diet_filters) and len(results) == len(diet_filters) and all(status["complete"] for status in results.values())
    for record in rows.values():
        record["dietary_options_complete"] = complete
    report["dietary_filters"] = results
    report["dietary_filters_complete"] = complete
    return any(status["blocked"] for status in results.values())


def write_json(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def write_output(directory, rows, report):
    directory.mkdir(parents=True, exist_ok=True)
    write_json(directory / "restaurants.json", rows)
    temporary = directory / "restaurants.csv.tmp"
    with temporary.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False, separators=(",", ":")) if isinstance(value, (list, dict)) else value
                             for key, value in row.items()})
    temporary.replace(directory / "restaurants.csv")
    write_json(directory / "run_report.json", report)


def positive_int(value):
    result = int(value)
    if result < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("michelin_nyc_output"), help="Output directory for JSON, CSV and report.")
    parser.add_argument("--cache-dir", type=Path, help="HTML file directory (default: OUT/html).")
    parser.add_argument("--offline", action="store_true", help="Use only local HTML files; make no network requests.")
    parser.add_argument("--refresh", action="store_true", help="Fetch fresh HTML instead of reusing cached responses.")
    parser.add_argument("--listing-only", action="store_true", help="Skip individual restaurant pages.")
    parser.add_argument("--nyc-only", action="store_true", help="Export only restaurants within NYC, as identified by the guide's city and district.")
    parser.add_argument("--diet-filters", action="store_true", help="Also collect each of the guide's special-diet filter lists.")
    parser.add_argument("--include-review", action="store_true", help="Include inspector prose for authorized use.")
    parser.add_argument("--max-pages", type=positive_int, help="Limit main listing pages for a partial run.")
    parser.add_argument("--max-details", type=positive_int, help="Limit restaurant detail requests for a partial run.")
    parser.add_argument("--delay", type=float, default=1.5, help="Seconds between uncached HTTP requests (default 1.5).")
    args = parser.parse_args(argv)
    if args.offline and args.refresh:
        parser.error("--offline and --refresh cannot be combined")
    if not (args.delay >= 0.1 and args.delay < float("inf")):
        parser.error("--delay must be a finite number at least 0.1 seconds")
    if args.diet_filters and args.max_pages:
        parser.error("--diet-filters requires the complete listing")
    store = PageStore(args.cache_dir or args.out / "html", args.offline, args.refresh, args.delay)
    rows, filters, listing = collect_listing(store, START_URL, "list", args.max_pages)
    expected_awards = {AWARD_FILTERS[item["code"]]: item["count"] for item in filters
                       if item["group"] == "awards" and item["code"] in AWARD_FILTERS}
    listing_awards = Counter(row["distinction"] or "Unknown" for row in rows.values())
    award_mismatches = {category: {"expected": count, "actual": listing_awards[category]}
                        for category, count in expected_awards.items() if count is not None and count != listing_awards[category]}
    if listing["complete"] and award_mismatches:
        listing["errors"].append("Listing distinction counts disagree with the guide's award filters")
        listing["complete"] = False
    if listing["complete"] and listing_awards["Unknown"]:
        listing["errors"].append("Some restaurant award codes were unrecognized")
        listing["complete"] = False
    report = {"source": START_URL, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
              "scope": "Five boroughs only" if args.nyc_only else "NYC and surroundings (as listed by MICHELIN)",
              "listing": listing, "guide_award_counts": expected_awards, "parsed_listing_award_counts": dict(listing_awards),
              "award_count_mismatches": award_mismatches, "dietary_filters_complete": None, "detail_errors": []}
    blocked = listing["blocked"]
    if args.diet_filters and not blocked and listing["complete"]:
        blocked = enrich_dietary_options(store, rows, filters, report)
    selected = [row for row in rows.values() if not args.nyc_only or row["in_nyc"] is True]
    if not args.listing_only:
        for index, row in enumerate(selected):
            if blocked or (args.max_details and index >= args.max_details):
                break
            print(f"Detail {index + 1}/{len(selected)}: {row['name']}", file=sys.stderr)
            try:
                html = store.get(row["guide_url"], f"details/{row['michelin_id']}")
                detail = parse_detail(html, row, args.include_review)
                if detail["distinction"] != row["distinction"]:
                    report.setdefault("detail_award_changes", []).append({"id": row["michelin_id"], "listing": row["distinction"], "detail": detail["distinction"]})
                row.update(detail)
            except (FetchError, ValueError) as exc:
                row.update(detail_status="error", detail_error=str(exc))
                report["detail_errors"].append({"id": row["michelin_id"], "name": row["name"], "error": str(exc)})
                if isinstance(exc, BlockedError):
                    blocked = True
    selected.sort(key=lambda row: (row["name"].casefold(), row["michelin_id"]))
    report.update({"exported_count": len(selected), "exported_award_counts": dict(Counter(row["distinction"] or "Unknown" for row in selected)),
                   "exported_borough_counts": dict(Counter(row["borough"] or "Unspecified/outside NYC" for row in selected)),
                   "green_star_count": sum(row["green_star"] is True for row in selected),
                   "detail_status_counts": dict(Counter(row["detail_status"] for row in selected)),
                   "blocked": blocked, "listing_only": args.listing_only})
    report["complete"] = (listing["complete"] and not blocked and not report["detail_errors"]
                          and not report.get("detail_award_changes")
                          and (args.listing_only or all(row["detail_status"] == "ok" for row in selected))
                          and (not args.diet_filters or report["dietary_filters_complete"] is True))
    write_output(args.out, selected, report)
    print(f"Exported {len(selected)} restaurants to {args.out.resolve()}")
    if not report["complete"]:
        print("Partial or inconsistent result; consult run_report.json.", file=sys.stderr)
    failed = bool(listing["errors"] or report["detail_errors"] or report.get("detail_award_changes")
                  or (args.diet_filters and report["dietary_filters_complete"] is not True))
    return 1 if failed or blocked else 0


if __name__ == "__main__":
    sys.exit(main())
