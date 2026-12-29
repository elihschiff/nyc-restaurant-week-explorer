#!/usr/bin/env python3
"""Update the whole site, then list only what still needs a person or AI.

    python3 scripts/update.py                 re-check everything for the list on file
    python3 scripts/update.py --new-season    load the season named in season.json first
    python3 scripts/update.py --only booking,menus
    python3 scripts/update.py --report        only rewrite the list of open items

Answers from last time are kept and re-tested, so a run changes little. What the
scripts cannot settle goes to NEEDS-ATTENTION.md, newest first. Fix an item in
overrides.json or reviews.json, or silence it under "ignore" in overrides.json.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT / "public/data/restaurants.json"
PREVIOUS = ROOT / "data/previous-restaurants.json"
STATE = ROOT / "data/open-items.json"
REPORT = ROOT / "NEEDS-ATTENTION.md"
PYTHON = [sys.executable]
STEPS = {
    "locations": [*PYTHON, "scripts/fix_locations.py"],
    "health": [*PYTHON, "scripts/enrich_health_inspections.py", "--refresh"],
    "archive": [*PYTHON, "scripts/build_health_archive.py"],
    "booking": [*PYTHON, "scripts/find_booking_links.py"],
    "menus": ["uv", "run", "scripts/build_menus.py", "--refresh"],
    "michelin": [*PYTHON, "scripts/build_michelin.py"],
}
# These write restaurants.json, so they go first and in this order. The rest run together.
IN_ORDER = ("locations", "health")
SECTIONS = {
    "step": "A step failed",
    "review-changed": "Good deals to check again",
    "review-rule": "Rated Worth booking without a reason to go that week",
    "review-new": "Not reviewed, but looks promising",
    "booking": "Reservation links",
    "closed": "May have closed",
    "health": "No health record matched",
    "menu": "Menus that could not be read",
    "override": "Hand-made fixes that may be out of date",
}


def read(path: Path, fallback=None):
    path = ROOT / path
    return json.loads(path.read_text("utf-8")) if path.exists() else fallback


def season_id(label: str) -> str:
    return label.lower().replace(" ", "-")


def list_season(dataset: dict) -> str:
    return dataset["event"]["name"].replace("NYC Restaurant Week", "").strip()


def run(command: list[str]) -> str | None:
    """Run one step; return the end of its output if it failed."""
    done = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines = done.stdout.strip().splitlines()
    print(f"{'ok    ' if done.returncode == 0 else 'FAILED'} {' '.join(command[1:])}: {lines[-1] if lines else ''}", flush=True)
    return None if done.returncode == 0 else " / ".join(lines[-3:])[:400]


def same_list(old: dict, new: dict) -> bool:
    """True when a download is only the old season's list again."""
    before = {r["slug"]: r["mealPrices"] for r in old["restaurants"]}
    after = {r["slug"]: r["mealPrices"] for r in new["restaurants"]}
    same = sum(before.get(slug) == prices for slug, prices in after.items())
    return same >= 0.95 * max(len(before), len(after), 1)


def load_new_season(force: bool) -> None:
    coming, old = read(Path("season.json")), read(LIST)
    label = coming["label"]
    if list_season(old) == label:
        print(f"{label} is already loaded; refreshing it.")
        return
    if not force and datetime.now(timezone.utc) < datetime.fromisoformat(coming["listLive"]):
        sys.exit(f"The {label} list is not out until {coming['listLive']}. Nothing was changed.")
    folder = ROOT / "data" / season_id(label)
    problem = run([*PYTHON, "scrape_restaurant_week.py", "--season", label, "--event-start", coming["start"],
                   "--event-end", coming["end"], "--output-dir", str(folder)])
    found = [p for p in folder.glob("*.json") if not p.name.endswith(".raw.json") and p.name != "validation_report.json"]
    if len(found) != 1:
        sys.exit(f"The download did not finish, so nothing was changed. {problem or ''}")
    draft = folder / "site-list.json.tmp"
    if run([*PYTHON, "scripts/build_ui_data.py", "--input", str(found[0]), "--output", str(draft)]):
        sys.exit("The new list could not be read, so nothing was changed.")
    new = read(draft)
    if len(new["restaurants"]) < 200:
        sys.exit(f"Only {len(new['restaurants'])} restaurants came back, so nothing was changed.")
    if same_list(old, new) and not force:
        sys.exit("NYC Tourism still shows the old list, so nothing was changed. Try again later.")
    # The outgoing list goes into the history with its menu text before it is replaced.
    old_id = season_id(list_season(old))
    if run([*PYTHON, "scripts/build_history.py", "--add-snapshot", str(LIST), "--season-id", old_id, "--with-menus"]):
        sys.exit("The old season could not be saved to the history, so the list was not replaced.")
    shutil.copy(LIST, PREVIOUS)
    draft.replace(LIST)
    run([*PYTHON, "scripts/build_history.py", "--add-snapshot", str(LIST), "--season-id", season_id(label), "--places", str(PREVIOUS)])


def refresh(wanted: list[str]) -> dict[str, str]:
    failed = {}
    for name in [step for step in IN_ORDER if step in wanted]:
        problem = run(STEPS[name])
        if problem:
            failed[name] = problem
    rest = [step for step in wanted if step not in IN_ORDER]
    running = {name: subprocess.Popen(STEPS[name], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for name in rest}
    for name, process in running.items():
        lines = process.communicate()[0].strip().splitlines()
        print(f"{'ok    ' if process.returncode == 0 else 'FAILED'} {name}: {lines[-1] if lines else ''}", flush=True)
        if process.returncode:
            failed[name] = " / ".join(lines[-3:])[:400]
    return failed


def review_items(restaurants: dict, menus: dict, reviews: dict, evidence: list[dict]) -> list[tuple[str, str, str]]:
    items = []
    for slug, review in reviews.items():
        if review["verdict"] == "book" and not review["saving"] and review["savingBasis"] == "none" and review["regular"] == "Not found":
            items.append(("review-rule", slug, "give a regular price or saving with its source, or lower the rating"))
    for slug, review in reviews.items():
        place = restaurants.get(slug)
        if not place or review["verdict"] not in ("book", "catch"):
            continue
        reasons = []
        if place["mealPrices"] != review["basis"]["prices"]:
            reasons.append("prices changed")
        file = menus.get(slug, {}).get("file")
        if file and file != review["basis"]["menu"]:
            reasons.append("new menu")
        if reasons:
            items.append(("review-changed", slug, f"{' and '.join(reasons)} since the {review['season']} review ({review['verdict']})"))
    signs: dict[str, list[str]] = {}
    for row in evidence:
        if row["kind"] in ("rw_value", "rw_meal") and row["sentiment"] == "good" and row.get("why_that_week"):
            signs.setdefault(row["slug"], []).append(row["why_that_week"])
    for slug, reasons in signs.items():
        if slug in restaurants and slug not in reviews:
            items.append(("review-new", slug, reasons[0]))
    return items


def booking_items(restaurants: dict, booking: dict, fixed: dict) -> list[tuple[str, str, str]]:
    items = []
    links, status, hand = booking["restaurants"], booking.get("status", {}), booking.get("handMade", {})
    for slug, place in restaurants.items():
        state = status.get(slug, "")
        if slug in fixed:
            # Some hand-made links were never on the site; only a change matters.
            if state in ("dead", "removed", "missing", "replaced") and hand.get(slug, {}).get("confirmed"):
                items.append(("booking", slug, "the hand-made link is no longer on the restaurant's site"))
        elif state == "replaced":
            items.append(("booking", slug, f"the site now links to {links[slug]['url']} instead of {links[slug]['was']}"))
        elif state in ("dead", "removed", "missing"):
            items.append(("booking", slug, "the stored link is dead" if state == "dead" else "the restaurant's site no longer shows its booking link"))
        elif slug not in links and (place.get("reservation") or {}).get("partner_id"):
            items.append(("booking", slug, f"takes bookings, but no link was found ({state or 'no website listed'})"))
    return items


def override_items(restaurants: dict, overrides: dict, booking: dict, menus: dict) -> list[tuple[str, str, str]]:
    items = []
    for slug in overrides["closed"]:
        if slug not in restaurants:
            items.append(("override", slug, "closed: no longer listed, so this can be deleted"))
    for slug in overrides["menuLinkRemoved"]:
        if slug in restaurants and (menus.get(slug, {}).get("uploaded") or "") > overrides["menuLinkRemoved"][slug].get("checked", ""):
            items.append(("override", slug, "menuLinkRemoved: the file was replaced, so check the link again"))
    return items


def collect(failed: dict[str, str]) -> tuple[list[tuple[str, str, str]], dict]:
    dataset = read(LIST)
    restaurants = {r["slug"]: r for r in dataset["restaurants"]}
    overrides = read(Path("overrides.json"))
    menus = read(Path("public/data/menus.json"), {"menus": {}})["menus"]
    booking = read(Path("public/data/booking-links.json"), {"restaurants": {}})
    reviews = read(Path("reviews.json"))["reviews"]
    items = [("step", name, problem) for name, problem in failed.items()]
    items += review_items(restaurants, menus, reviews, read(Path("data/evidence.json"), {"rows": []})["rows"])
    items += booking_items(restaurants, booking, overrides["booking"])
    items += override_items(restaurants, overrides, booking, menus)
    for slug, place in restaurants.items():
        if not place.get("healthInspection"):
            items.append(("health", slug, "add its permit number under health in overrides.json, if it has one"))
        entry = menus.get(slug)
        if entry and not entry["menus"] and not entry.get("text"):
            items.append(("menu", slug, "no text could be read from its file"))
    ignored = overrides.get("ignore", {})
    items = [item for item in items if item[0] not in ignored.get(item[1], {}) and (item[1] not in overrides["closed"] or item[0] == "override")]
    before = {r["slug"] for r in (read(PREVIOUS) or {"restaurants": []})["restaurants"]}
    facts = {
        "season": list_season(dataset),
        "restaurants": len(restaurants),
        "reviewed": sum(slug in reviews for slug in restaurants),
        "added": sorted(r["name"] for slug, r in restaurants.items() if before and slug not in before),
        "dropped": len(before - set(restaurants)),
        "names": {slug: r["name"] for slug, r in restaurants.items()},
    }
    return items, facts


def write_report(items: list[tuple[str, str, str]], facts: dict) -> tuple[int, int]:
    today = date.today().isoformat()
    known = read(STATE, {})
    state = {}
    for kind, slug, detail in items:
        state.setdefault(kind, {})[slug] = {"since": known.get(kind, {}).get(slug, {}).get("since", today), "detail": detail}
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", "utf-8")
    lines = [
        "# Needs attention", "",
        f"Made by `scripts/update.py` on {today}. The list on file is {facts['season']}: {facts['restaurants']} restaurants, {facts['reviewed']} of them reviewed.", "",
        "Fix an item in `overrides.json` or `reviews.json` and run `python3 scripts/update.py --report`. To drop an item that needs no fix, add `\"<slug>\": {\"<kind>\": \"why\"}` under `ignore` in `overrides.json`.", "",
    ]
    if facts["added"]:
        lines += [f"Since the last season, {len(facts['added'])} restaurants are new and {facts['dropped']} are gone. New: {', '.join(facts['added'])}.", ""]
    fresh = 0
    for kind, title in SECTIONS.items():
        rows = sorted(state.get(kind, {}).items(), key=lambda row: (row[1]["since"] != today, facts["names"].get(row[0], row[0]).casefold()))
        if not rows:
            continue
        new = sum(row["since"] == today for _, row in rows)
        fresh += new
        lines += [f"## {title} (`{kind}`)", "", f"{len(rows)} open, {new} new today.", ""]
        lines += [f"- {'**New** ' if row['since'] == today else ''}{facts['names'].get(slug, slug)} (`{slug}`): {row['detail']}" for slug, row in rows]
        lines.append("")
    REPORT.write_text("\n".join(lines), "utf-8")
    return sum(len(rows) for rows in state.values()), fresh


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--new-season", action="store_true", help="load the season in season.json, then refresh")
    parser.add_argument("--force", action="store_true", help="with --new-season: skip the release-time and same-list checks")
    parser.add_argument("--only", help=f"comma-separated steps: {', '.join(STEPS)}")
    parser.add_argument("--report", action="store_true", help="run no steps")
    args = parser.parse_args()
    wanted = args.only.split(",") if args.only else list(STEPS)
    if set(wanted) - set(STEPS):
        parser.error(f"unknown step; choose from {', '.join(STEPS)}")
    if args.new_season:
        load_new_season(args.force)
    failed = {} if args.report else refresh(wanted)
    total, fresh = write_report(*collect(failed))
    print(f"{total} open items, {fresh} new today. See NEEDS-ATTENTION.md")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
