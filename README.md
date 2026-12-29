# NYC Restaurant Week Explorer

A personal site for choosing where to eat during NYC Restaurant Week.

**Live site:** https://elihschiff.github.io/nyc-restaurant-week-explorer/

It currently holds the **Summer 2026** list: 620 restaurants, 440 menus, 234 deal reviews, 539 reservation links and 604 matched health records. Winter 2027 runs January 19 to February 11, and its list comes out January 6 at 10 AM ET.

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

Every push to `main` deploys. The same workflow also runs weekly to pick up new health records. It does not commit them, so run `build_health_archive.py` and commit the result each season: the city drops old inspections, and the archive only keeps what has been committed.

## Load a new season

1. In `lib/season.ts`, check the `NEXT_SEASON` dates.
2. Download the list:

   ```bash
   python3 scrape_restaurant_week.py --season "Winter 2027" --event-start 2027-01-19 --event-end 2027-02-11 --output-dir data/winter-2027
   ```

3. Build the site data from the JSON file it writes:

   ```bash
   npm run data:build -- --input data/winter-2027/<name>.json
   ```

4. Run these in order. Each one adds to the result of the one before.

   ```bash
   python3 scripts/fix_locations.py
   python3 scripts/enrich_health_inspections.py --refresh
   python3 scripts/build_health_archive.py
   python3 scripts/find_booking_links.py
   uv run scripts/build_menus.py
   ```

5. Review the deals again. Old reviews stay attached by restaurant and are tagged with their season. A warning appears if the reviewed price is no longer offered.

Menu scanning needs macOS, because it uses Apple's text recognition.

## Hand-made fixes

`overrides.json` holds one-off corrections for single restaurants, such as a booking link, a map position, or a health permit under another name. They win over what the scripts find. Give each one a reason, and use one freely when a general rule is not worth writing.

## Data files

| File | Contents | Made by |
| --- | --- | --- |
| `public/data/restaurants.json` | The list, with prices, places and latest health record | `build_ui_data.py`, then `fix_locations.py` and `enrich_health_inspections.py` |
| `public/data/menus.json` | Menus as courses, dishes and extra charges | `build_menus.py` |
| `data/next-season-menus.json` | Coming-season menus found on restaurants' own sites before the official list. Empty it, or change its season, once the new list loads | Collected by hand |
| `data/michelin.json` | Michelin stars and Bib Gourmands citywide since 2006, from Wikipedia, plus some of the restaurants listed without an award (`data/michelin-listed.json`) | `build_michelin.py` |
| `public/data/booking-links.json` | Reservation links found on restaurants' own sites. When none is found, the site links to the restaurant's website | `find_booking_links.py` |
| `public/data/deals.json` | Deal reviews and their sources | Written by AI from the sources it links |
| `public/data/health-history.json` | Every stored inspection for listed restaurants | `build_health_archive.py` |
| `health-archive/` | Inspections for every restaurant in the city. The site does not use it yet; see its README | `build_health_archive.py` |
| `public/data/ui/` | Smaller files the page loads. Generated, not committed | `split-data.mjs` |

## Data notes

- The Summer 2026 list was copied from NYC Tourism on July 18, 2026.
- Regular prices come from restaurants, published guides or [prix.nyc](https://www.prix.nyc/). Each review says which.
- Health records come from [NYC Health](https://a816-health.nyc.gov/ABCEatsRestaurants/). Uncertain matches are left out.
- NYC Tourism pinned 13 restaurants in the wrong place. `fix_locations.py` corrects them using the city's address lookup.
- The map uses MapLibre with OpenFreeMap tiles and OpenStreetMap data.
