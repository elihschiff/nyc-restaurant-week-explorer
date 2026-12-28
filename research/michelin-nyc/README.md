# Michelin Guide NYC scraper

Standalone research files for the Restaurant Week Explorer repository. This directory is outside the site’s application and public assets.

A Python 3.9+ scraper for the MICHELIN Guide's New York City and surroundings restaurant selection. It reads listing pages, follows each restaurant's detail URL, and combines HTML and embedded Restaurant JSON-LD into one record per Michelin restaurant ID. It produces UTF-8 JSON and spreadsheet-ready CSV plus a run report.

Michelin's [NYC selection](https://guide.michelin.com/us/en/new-york-state/new-york/restaurants?view=list) displayed 344 restaurants on December 28, 2026. Those comprised 5 three-star, 15 two-star, 51 one-star, 76 Bib Gourmand and 197 Selected restaurants. The script discovers counts from the current site during each run.

Michelin's [robots.txt notice](https://guide.michelin.com/robots.txt) prohibits automated browsing and directs users to seek a license. Use the live mode with Michelin's authorization, or process HTML supplied under appropriate permissions in offline mode. The script makes sequential requests, uses an identifiable user agent and stops live fetching if the server denies access or rate-limits it.

## Installation

From this directory in Terminal:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run the scraper

To collect every restaurant in the Guide's NYC-and-surroundings selection from authorized live access:

```sh
python scrape_michelin.py --out output
```

To restrict the export to NYC proper and also collect Michelin's dietary filters:

```sh
python scrape_michelin.py --out output --nyc-only --diet-filters
```

Other examples:

```sh
# Listing pages only, without individual restaurant visits
python scrape_michelin.py --out listing_output --listing-only

# Short run to check the parser or connection
python scrape_michelin.py --out preview --max-pages 1 --max-details 3

# Fetch fresh HTML and overwrite the previous cached copies
python scrape_michelin.py --out output --refresh

# Parse previously saved pages, with zero HTTP requests
python scrape_michelin.py --out output --cache-dir saved_html --offline
```

`--include-review` adds Michelin's inspector prose when you have permission to use the review text. It is omitted by default. `--delay` controls the minimum interval between network requests (1.5 seconds by default). A full listing and profile run currently requires roughly 352 page requests and would take about 9 minutes or longer. The optional dietary filters require additional listing page requests.

## Exported fields

| Category | Fields |
| --- | --- |
| Identity | Stable Michelin ID, restaurant name, canonical guide URL |
| Distinctions | Main distinction, numeric star count, Bib Gourmand, Selected flag, Green Star flag, award code and label, guide year when supplied |
| Location | City, borough, NYC flag, region, country, full and street address, postal code, latitude, longitude, map URL |
| Food and price | All listed cuisine types, dollar signs, numeric price tier, price description, currency |
| Facilities and suitability | Good-for tags, facilities and services, credit cards and payment methods, optional dietary filter memberships |
| Hours and booking | Day-by-day opening intervals, closure days, phone, official website, bookability, booking provider and link |
| Other metadata | Chef if explicitly supplied, featured Michelin guides, associated hotel, photo URLs, inspector review date and optional review text |
| Provenance | Listing page source, original listing award code, detail status and detail error |

- `stars` equals 0 for both Bib Gourmand and Selected restaurants. The `distinction` and boolean fields distinguish them. Green Star is a separate flag, based on the current page's sustainability badge/metadata, and may be combined with any main distinction. Historical Green Stars require historical data.
- `guide_year` is blank if the page supplies no year. A Green Star or other distinction may change over time. Each run records its timestamp.
- `null` in JSON denotes unavailable, missing, or unrequested data. An empty list means that the parsed section had no values, or in the case of dietary filters that there are no identified memberships. `dietary_options_complete` shows whether every published diet filter was successfully collected.
- `in_nyc` uses the Guide's city and district fields. `borough` is blank if the source does not identify a borough. The default full selection may include nearby municipalities.
- Hours are arrays under each weekday so split lunch and dinner services and closed days survive the export.
- Photo URLs are metadata pointing to Michelin's images. No image files are downloaded. The site may omit chef names and per-restaurant special diet information. Menu contents, tasting menu prices, consumer ratings, and live reservation slots are outside the data returned by this script.

## Output files

- `restaurants.json` contains a JSON array of restaurants with native arrays, booleans, numbers, objects and nulls.
- `restaurants.csv` contains one row per restaurant. Arrays and objects are serialized as JSON in their respective cells.
- `run_report.json` contains the site's advertised totals, scraped totals, award distribution, borough counts, errors, partial-run indicators and detail status. Review `complete` before using a dataset as the full selection. Exit status 1 indicates an incomplete or inconsistent scrape caused by errors.
- `html/` is the local HTML cache unless `--cache-dir` is supplied. Re-running with the same cache avoids downloading successful pages again. Delete or refresh an outdated snapshot before collecting a new selection.

For offline imports, name listing HTML files `list-1.html`, `list-2.html`, and so on. Save each restaurant HTML under `details/<michelin_id>.html`. For example, the restaurant with ID 68335 would use `details/68335.html`. Dietary pages are `diet-<filter-code>-<page>.html`, using the filter codes from Michelin's listing HTML.

## Validation

The parser was checked on the first two actual NYC listing pages (96 unique results, with four hidden suggestions from Philadelphia on page one excluded). Three real restaurant profiles were validated across the starred, Bib Gourmand and Selected categories. The committed [`sample-data/`](sample-data/) directory contains **97 unique restaurant records** in both JSON and CSV. This comprises the first two listing pages (96 rows) plus one additional restaurant profile. Three of the records have full profile details, and the remaining 94 have listing information. The sample `run_report.json` documents the selection coverage, category totals and profile coverage. A full live crawl and complete dietary-filter collection were not run.
