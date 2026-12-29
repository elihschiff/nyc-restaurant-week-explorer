#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10,<3.15"
# dependencies = ["pypdfium2==5.3.0", "pillow==12.0.0"]
# ///
"""Build public/data/menus.json from the restaurants' menu PDFs.

    uv run scripts/build_menus.py             # download what is new, rebuild
    uv run scripts/build_menus.py --refresh   # also re-check PDFs already cached
    uv run scripts/build_menus.py --only hutong,t-bar --explain

Downloads, glyphs, page images and OCR are cached in data/menu-cache/, so the
command can be interrupted and run again. OCR needs macOS (Vision).
"""
import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from menus import checks, fetch, layout, parse, season  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "menu-cache"


def load_pages(url, cache=CACHE):
    key = fetch.key_for(url)
    glyphs = json.loads((cache / "glyphs" / f"{key}.json").read_text())
    pages, ocr_pages, from_ocr = [], [], []
    for number, page in enumerate(glyphs["pages"]):
        path = cache / "ocr" / f"{key}-{number + 1}.json"
        ocr = json.loads(path.read_text()) if path.exists() else None
        lines, used = layout.read_page(page, ocr, number)
        pages.append(lines)
        ocr_pages.append(ocr)
        from_ocr.append(used)
    return pages, ocr_pages, from_ocr, glyphs["pageCount"]


def build_one(job):
    slug, url, listed, name = job
    pages, ocr_pages, from_ocr, count = load_pages(url)
    menus, problems = parse.parse_pages(pages, listed, name)
    text = parse.plain_text(pages)
    problems += checks.review(menus, pages, ocr_pages, from_ocr, listed, count, name)
    entry = {"sourceUrl": url, "quality": "rough" if problems else "good", "menus": menus}
    # An OCR copy can hold a heading that the text layer lacks, so both are searched.
    seen = " ".join(word for page in ocr_pages if page for line in page["lines"] for word, *_ in line["words"])
    entry["season"] = season.find(f"{text} {seen}")
    entry["uploaded"] = fetch.uploaded(url, CACHE)
    if problems:
        entry["menus"] = []
        entry["text"] = "" if checks.not_a_menu(text) else text
    return slug, entry, problems, any(from_ocr)


def main():
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("--refresh", action="store_true", help="re-check cached PDFs for changes")
    options.add_argument("--only", help="comma-separated slugs; prints instead of writing")
    options.add_argument("--explain", action="store_true", help="print why each menu is rough")
    options.add_argument("--restaurants", type=Path, default=ROOT / "public/data/restaurants.json")
    options.add_argument("--output", type=Path, default=ROOT / "public/data/menus.json")
    args = options.parse_args()

    restaurants = json.loads(args.restaurants.read_text())["restaurants"]
    jobs = [(r["slug"], r["menu"]["url"], r.get("mealPrices") or {}, r.get("name") or "") for r in restaurants if (r.get("menu") or {}).get("url")]
    if args.only:
        wanted = set(args.only.split(","))
        jobs = [j for j in jobs if j[0] in wanted]
    log = lambda message: print(message, file=sys.stderr, flush=True)
    errors = fetch.fetch_all(sorted({j[1] for j in jobs}), CACHE, args.refresh, log=log)
    ready = [j for j in jobs if not errors.get(j[1])]
    failed = {j[0]: errors[j[1]] for j in jobs if errors.get(j[1])}
    result, reasons, scanned = {}, {}, 0
    with ProcessPoolExecutor() as pool:
        for slug, entry, problems, ocr in pool.map(build_one, ready, chunksize=4):
            result[slug], reasons[slug] = entry, problems
            scanned += ocr
    for slug, url, *_ in jobs:
        if slug in failed:
            log(f"failed: {slug}: {failed[slug]}")
            result[slug] = {"sourceUrl": url, "quality": "rough", "menus": [], "text": ""}
    if args.explain:
        for slug, problems in sorted(reasons.items()):
            if problems:
                log(f"rough: {slug}: " + " | ".join(problems[:4]))
    if args.only:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        output = {"generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"), "menus": dict(sorted(result.items()))}
        fetch.write_atomic(args.output, json.dumps(output, ensure_ascii=False, separators=(",", ":")))
        fetch.write_atomic(CACHE / "report.json", json.dumps({"reasons": reasons, "failed": failed}, ensure_ascii=False, indent=1))
    counts = Counter(e["quality"] for e in result.values())
    log(f"{counts['good']} good, {counts['rough'] - len(failed)} rough, {len(failed)} failed; {scanned} read with OCR")


if __name__ == "__main__":
    main()
