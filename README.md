# NYC Restaurant Week Explorer

A personal site for choosing where to eat during NYC Restaurant Week.

**Live site:** https://elihschiff.github.io/nyc-restaurant-week-explorer/

It currently holds the **Summer 2026** list: 620 restaurants, 440 menus, 251 deal reviews, 487 reservation links and 604 matched health records. Winter 2027 runs January 19 to February 11, and its list comes out January 6 at 10 AM ET.

## What it does

- Search by restaurant, dish, cuisine or area, and filter by deal verdict, price, meal, week, distance, health grade and more
- A map colored by deal verdict, with a Near me button
- Deal reviews with sources, the regular price, and how each saving was worked out
- A calculator for the real cost with extras, tax and tip
- Reservation links that carry your date and party size
- Menus, past seasons, and health inspection history
- Saved places, side-by-side comparison, and links you can share

Anything tied to one season carries a tag, such as "From Summer 2026", so old information is easy to spot.

## Run it

Needs Node.js 22.13 or newer.

```bash
npm install
npm run dev
```

Before pushing:

```bash
npm run lint
npm test
npm run build:pages
```

Every push to `main` deploys. The same workflow also runs weekly to pick up new health records. It does not commit them. Run `scripts/update.py` and commit the result each season, because the city drops old inspections and the archive only keeps what has been committed.

## Update it

One command does the work and then lists what is left:

```bash
python3 scripts/update.py                 # re-check everything for the list on file
python3 scripts/update.py --new-season    # load the season named in season.json, then re-check
```

It takes about two minutes, plus the download for a new season. It fixes map pins, matches health records, tests every reservation link, re-reads menus that changed, and updates Michelin awards. `--only booking,menus` runs some of the steps.

For a new season:

1. Put its name, dates and release time in `season.json`.
2. Run `python3 scripts/update.py --new-season`. It stops without changing anything if the list is not out yet, is still the old one, or comes back incomplete. Otherwise it saves the outgoing season to the history first.
3. Open `NEEDS-ATTENTION.md`. It lists only what the scripts could not settle, with new items first: good deals whose price or menu changed, promising places nobody reviewed, broken or missing reservation links, and unmatched health records.
4. Fix those in the two files below, run `python3 scripts/update.py --report`, then check and push.

Last season's answers are kept and tested again, so restaurants that return unchanged need no work. Reading menus needs a Mac, because it uses Apple's text recognition.

## Files to edit by hand

- `overrides.json`: one-off fixes for single restaurants, such as a booking link, a map position, a health permit under another name, or a closure. They win over what the scripts find. Give each one a reason. `ignore` silences an item in `NEEDS-ATTENTION.md`.
- `reviews.json`: the deal reviews, best first. "Worth booking" needs a regular price or a saving, with its source; a test enforces it. `basis` records the prices and menu file a review was written from. After checking a review again, copy in the new values so it stops being listed.
- `season.json`: the coming season's name and dates.

Resy and OpenTable do not tell scripts whether a page is live. For those, a link counts as working while the restaurant's own website still shows it.

## Data files

| File | Contents | Made by |
| --- | --- | --- |
| `public/data/restaurants.json` | The list, with prices, places and latest health record | `build_ui_data.py`, then `fix_locations.py` and `enrich_health_inspections.py` |
| `public/data/menus.json` | Menus as courses, dishes and extra charges | `build_menus.py` |
| `data/next-season-menus.json` | Coming-season menus found on restaurants' own sites before the official list. Empty it, or change its season, once the new list loads | Collected by AI |
| `data/michelin.json` | Michelin stars and Bib Gourmands citywide since 2006, from Wikipedia, plus some of the restaurants listed without an award (`data/michelin-listed.json`) | `build_michelin.py` |
| `public/data/booking-links.json` | Reservation links found on restaurants' own sites. When none is found, the site links to the restaurant's website | `find_booking_links.py` |
| `reviews.json` | Deal reviews and their sources | Written by AI from the sources it links |
| `data/evidence.json` | Short research notes per restaurant. Shown with the review of the same restaurant | Collected by AI |
| `public/data/health-history.json` | Every stored inspection for listed restaurants | `build_health_archive.py` |
| `health-archive/` | Inspections for every restaurant in the city. The site does not use it yet; see its README | `build_health_archive.py` |
| `public/data/ui/` | Smaller files the page loads. Generated, not committed | `split-data.mjs` |

## Data notes

- The Summer 2026 list was copied from NYC Tourism on July 18, 2026.
- Regular prices come from restaurants, published guides or [prix.nyc](https://www.prix.nyc/). Each review says which.
- Health records come from [NYC Health](https://a816-health.nyc.gov/ABCEatsRestaurants/). Uncertain matches are left out.
- NYC Tourism pinned 13 restaurants in the wrong place. `fix_locations.py` corrects them using the city's address lookup.
- The map uses MapLibre with OpenFreeMap tiles and OpenStreetMap data.
