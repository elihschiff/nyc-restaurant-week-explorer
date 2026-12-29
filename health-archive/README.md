# NYC restaurant health inspection archive

Every inspection the NYC Health Department has published for every restaurant
in the city, as far as copies of the data still exist. Nothing on the site reads
this folder directly; the site uses `public/data/health-history.json`, which is
cut from it.

## Refresh

```sh
python3 scripts/build_health_archive.py
```

This downloads the city's current dataset (about 170 MB, under a minute), checks
it against the city's own totals, merges it in and rewrites
`public/data/health-history.json`. Run it at least once a year, ideally
monthly: the city only keeps about three years and drops restaurants that close,
so anything not picked up in time is lost.

- `--site-only` rewrites only the site file, for example after restaurants are re-matched.
- `--verify` compares the archive with the cached ABC Eats records.
- `--snapshots` also merges the Internet Archive captures listed in the script.
  They are already in here, and downloading them again takes hours.

Records are only ever added or updated, never removed. Running it again on
unchanged data leaves every file byte-identical except `checkedAt` in the manifest.

## Files

| File | Contents |
| --- | --- |
| `manhattan.jsonl.gz`, `bronx…`, `brooklyn…`, `queens…`, `staten-island…` | One restaurant per line, sorted by CAMIS |
| `unknown.jsonl.gz` | Restaurants the city lists without a borough |
| `violation-codes.json` | Violation code → list of the wordings the city has used |
| `manifest.json` | Counts, date range, file sizes, and every source with its date |

## Restaurant fields

`camis` (the city's permanent restaurant ID), `name`, `borough`, `address`, `zip`,
`phone`, `cuisine`, `lat`, `lon`, `inspections` (newest first). Empty values are
left out. An empty `inspections` list means a new restaurant that has not been
inspected yet (the city writes the date 1900-01-01 for these).

`lastSeen` is present only when the restaurant is **no longer in the city's
dataset**, usually because it closed. It is the date of the last export that had it.

## Inspection fields

| Field | Meaning |
| --- | --- |
| `date` | Day of the visit |
| `type` | `Program / Kind`, as the city writes it. One day can have several |
| `result` | `Violations cited`, `No violations`, `Closed by DOHMH`, `Re-closed by DOHMH`, `Re-opened by DOHMH`, otherwise the city's own words |
| `score` | Violation points; lower is better. Missing means not scored, which differs from 0 |
| `grade` | `A`, `B`, `C`; `N` not yet graded; `Z` grade pending; `P` grade pending after a closure re-opening. Missing when the visit gave no grade |
| `gradeDate` | Date the grade was issued |
| `critical`, `notCritical`, `unflagged` | Violation codes by severity; `unflagged` means the city gave no severity |
| `lastSeen` | Present when this inspection was last published earlier than the restaurant itself, normally because it aged out |
| `revisions` | Earlier published versions with another score or result, each with its own `lastSeen`. Scores are often lowered at a hearing and the city overwrites the original |

Only `Cycle Inspection` and `Pre-permit (Operational)` visits lead to letter
grades. `Smoke-Free Air Act`, `Trans Fat`, `Calorie Posting`, `Sodium Warning` and
`Administrative Miscellaneous` are other programs: leave them out when comparing
food-safety scores.

## Violation codes

`04L` refers to the first wording in the list for that code. `04L#2` is the second,
and so on. Most extra wordings are small edits, but the city has also reused codes
for different violations, so look up the full reference, and use the part before
`#` only for rough grouping. A violation the city published without a code is
stored as its text.

## Sources and limits

- Current data: NYC Open Data, *DOHMH New York City Restaurant Inspection Results*,
  dataset `43nn-pn8j`.
- Older data: full copies of that same export saved by the Internet Archive. The
  manifest lists each one.
- ABC Eats, the city's lookup site, was checked and holds the same visits as the open
  data, no more. It is used only for verification.
- No full copy was found between April 2017 and November 2020. A restaurant that
  closed in between lacks its inspections after April 2017, so counts for mid-2017
  to 2020 are too low.
- The first copy is from September 2015 and reaches back about three years.
  Restaurants that closed before then are missing, and 2011 to mid-2012 is partial.
  The handful of inspections before 2011 are strays.
- Routine inspections stopped in mid-March 2020 and resumed in July 2021 (pandemic).
  That is a real pause, not missing data.
- Between two copies, a restaurant that opened and closed again can be missed.
- The May 2021 copy used letters for results and severity. The script decodes them by
  comparison with the 2020 and 2022 copies.
- Name, address, phone and cuisine are the most recent published values.

## Reading it

```python
import gzip, json

with gzip.open("health-archive/manhattan.jsonl.gz", "rt", encoding="utf-8") as f:
    for line in f:
        r = json.loads(line)
        closures = [i["date"] for i in r["inspections"] if i["result"] == "Closed by DOHMH"]
        if closures:
            print(r["name"], r["address"], closures)
```

```sh
gzip -dc health-archive/*.jsonl.gz | jq -c 'select(.name | test("KATZ"))'
```
