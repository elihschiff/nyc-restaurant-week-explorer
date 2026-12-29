#!/usr/bin/env python3
"""Build public/data/history.json: past NYC Restaurant Week seasons, per restaurant.

Everything comes from Wayback Machine captures of the official site, plus the
menu PDFs those captures link to. Facts that the archive does not show stay null.

  python3 scripts/build_history.py --fetch     download what is missing (slow, resumable), then build
  python3 scripts/build_history.py             rebuild from the cache in data/ only
  python3 scripts/build_history.py --add-snapshot old-restaurants.json \
      --season-id summer-2026 --with-menus     add or replace one season from a
                                               restaurants.json-style file; no cache needed

When a new season goes live: first add the outgoing restaurants.json with
--with-menus (the site stops holding its menu text), then add the new one without.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote, unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# ".noindex" keeps macOS Spotlight from indexing hundreds of PDFs.
CACHE = ROOT / "data" / "history-cache.noindex"
OUTPUT = ROOT / "public" / "data" / "history.json"
MENUS_OUTPUT = ROOT / "public" / "data" / "history-menus.json"
CURRENT = ROOT / "public" / "data" / "restaurants.json"
SIZE_LIMIT = 4_000_000
WAYBACK = "https://web.archive.org/web/"
CDX = "https://web.archive.org/cdx/search/cdx"
BUCKET = "nyc-tourism-public.s3.amazonaws.com"
USER_AGENT = "Mozilla/5.0 (compatible; archive-research/1.0)"
REQUEST_GAP_SECONDS = 4.3  # the archive refuses connections above roughly 15 a minute

# Official dates, as printed on the archived programme pages. `folder` is where the
# site kept that season's menu PDFs; Winter 2026 reused Summer 2025's folder.
SEASONS = [
    {"id": "summer-2023", "start": "2023-07-24", "end": "2023-08-20", "folder": None},
    {"id": "winter-2024", "start": "2024-01-16", "end": "2024-02-04", "folder": "menus-"},
    {"id": "summer-2024", "start": "2024-07-22", "end": "2024-08-18", "folder": "srw24"},
    {"id": "winter-2025", "start": "2025-01-21", "end": "2025-02-09", "folder": "wrw25"},
    {"id": "summer-2025", "start": "2025-07-21", "end": "2025-08-17", "folder": "srw25"},
    {"id": "winter-2026", "start": "2026-01-20", "end": "2026-02-12", "folder": "srw25"},
    {"id": "summer-2026", "start": "2026-07-20", "end": "2026-08-16", "folder": "srw26"},
]
SEASON_BY_ID = {season["id"]: season for season in SEASONS}
MEALS = ("lunch", "sunday_lunch_brunch", "dinner", "sunday_dinner")
S23_LANDING = ("20230811122249", "https://www.nyctourism.com/restaurant-week")
S25_LANDING = ("20250818025910", "https://www.nyctourism.com/program/restaurant-week/")
# The API said 609 restaurants took part, but only its first page (12) was archived.
W26_API = ("20260110133306", "https://program-api.nyctourism.com/restaurant-week")


def season_label(season_id: str) -> str:
    name, year = season_id.split("-")
    return f"{name.capitalize()} {year}"


# --------------------------------------------------------------------------- parsing


def parse_offer(value: str) -> tuple[str, int] | None:
    """Read a price offer in either of the site's two notations.

    "$45 Sunday Lunch/Brunch Price" (listing API) or
    "Sunday_LunchBrunch_Price_45" / "Sunday_Dinner_45" (page data).
    """
    text = (value or "").strip()
    match = re.fullmatch(r"\$(\d+)\s+(.+?)(?:\s+Price)?", text)
    if match:
        price, meal = match.group(1), match.group(2)
    else:
        match = re.fullmatch(r"(.+?)(?:_Price)?_(\d+)", text)
        if not match:
            return None
        meal, price = match.group(1), match.group(2)
    key = re.sub(r"[^a-z]", "", meal.lower())
    meal_key = {
        "lunch": "lunch",
        "dinner": "dinner",
        "sundaylunchbrunch": "sunday_lunch_brunch",
        "sundaydinner": "sunday_dinner",
    }.get(key)
    return (meal_key, int(price)) if meal_key else None


def parse_offers(values) -> dict[str, list[int]] | None:
    found: dict[str, set[int]] = defaultdict(set)
    for value in values or []:
        offer = parse_offer(value)
        if offer:
            found[offer[0]].add(offer[1])
    return {meal: sorted(found[meal]) for meal in MEALS if meal in found} or None


MONTHS = {name: i + 1 for i, name in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split())}
DATE_RANGE = re.compile(
    r"\b(January|February|July|August|Jan|Feb|Jul|Aug)\.? (\d{1,2})(?:st|nd|rd|th)?(?:, 20\d\d)?,?"
    r"\s*(?:-|–|—|to|through)\s*(?:(January|February|July|August|Jan|Feb|Jul|Aug)\.? )?(\d{1,2})(?:st|nd|rd|th)?\b", re.I)


def season_from_dates(text: str, year: int) -> str | None:
    """The season whose own first week or whole run is printed in `text`.

    A date range counts when it starts on the season's first day and ends either
    on its last day or at the end of its first week. Other promotions on the page
    (Hotel Week, Broadway Week) start on different days.
    """
    hits = set()
    for m1, d1, m2, d2 in DATE_RANGE.findall(text):
        m2 = m2 or m1  # "Jan 16-21"
        for season in SEASONS:
            start = dt.date.fromisoformat(season["start"])
            end = dt.date.fromisoformat(season["end"])
            if start.year != year:
                continue
            if (MONTHS[m1[:3].lower()], int(d1)) != (start.month, start.day):
                continue
            last = dt.date(year, MONTHS[m2[:3].lower()], int(d2)) if int(d2) <= 28 or m2[:3].lower() != "feb" else None
            if last and (last == end or 4 <= (last - start).days <= 7):
                hits.add(season["id"])
    return hits.pop() if len(hits) == 1 else None


def season_from_capture(timestamp: str) -> str | None:
    """Season by capture date alone: two weeks before the start to one week after the end."""
    day = dt.datetime.strptime(timestamp[:8], "%Y%m%d").date()
    for season in SEASONS:
        start = dt.date.fromisoformat(season["start"]) - dt.timedelta(days=14)
        end = dt.date.fromisoformat(season["end"]) + dt.timedelta(days=7)
        if start <= day <= end:
            return season["id"]
    return None


def assign_season(timestamp: str, page_dates: str, menu_url: str | None) -> tuple[str | None, str]:
    """Season of a page capture, from what the page says about itself first.

    Returns (season id or None, evidence). A page that names its dates is trusted
    over the capture date. A page without dates needs its capture to fall in a
    season's run and its menu folder, if any, not to belong to another season.
    """
    dated = season_from_dates(page_dates, int(timestamp[:4]))
    if dated:
        return dated, "dates"
    captured = season_from_capture(timestamp)
    if not captured:
        return None, "no dates"
    folder = menu_folder(menu_url)
    if folder and folder != SEASON_BY_ID[captured]["folder"]:
        return None, "menu folder of another season"
    return captured, "capture"


def menu_folder(url: str | None) -> str | None:
    if not url or BUCKET not in url:
        return None
    path = url.split(BUCKET + "/", 1)[1]
    return "menus-" if path.startswith("menus-") else path.split("/", 1)[0]


SEASON_NAME = re.compile(
    r"\b(summer|winter)[^a-z0-9]{0,4}(?:(?:nyc|new york city|new york|restaurant|week|rw|menu|lunch|brunch|dinner|and)[^a-z0-9]{0,4}){0,6}(20\d\d)\b"
    r"|\b(20\d\d)[^a-z0-9]{0,4}(?:nyc[^a-z0-9]{0,4})?(summer|winter)\b"
    r"|\b(summer|winter)[^a-z0-9]{0,4}(20\d\d)\b", re.I)


def season_named_in_menu(text: str) -> str | None:
    """The one season a menu says it is for, e.g. "Restaurant Week Winter 2026"."""
    names = set()
    for m in SEASON_NAME.finditer(text or ""):
        kind = (m.group(1) or m.group(4) or m.group(5)).lower()
        names.add(f"{kind}-{m.group(2) or m.group(3) or m.group(6)}")
    for m1, d1, m2, d2 in DATE_RANGE.findall(text or ""):
        m2 = m2 or m1
        for season in SEASONS:
            start, end = (dt.date.fromisoformat(season[k]) for k in ("start", "end"))
            if ((MONTHS[m1[:3].lower()], int(d1)) == (start.month, start.day)
                    and (MONTHS[m2[:3].lower()], int(d2)) == (end.month, end.day)):
                names.add(season["id"])
    return names.pop() if len(names) == 1 else None


def years_in_menu(text: str) -> set[int]:
    """Years printed right beside "Restaurant Week". Others may be wine vintages."""
    found = re.findall(r"restaurant\s+week[^a-z0-9]{0,4}(20\d\d)|\b(20\d\d)\s+(?:nyc\s+)?restaurant\s+week", text or "", re.I)
    return {int(first or second) for first, second in found}


def menu_conflicts(text: str, season_id: str) -> bool:
    """True when the menu itself says it belongs to a different season."""
    named = season_named_in_menu(text)
    if named:
        return named != season_id
    years = years_in_menu(text)
    year = int(season_id.split("-")[1])
    # Winter menus are often labelled with the year they were written in.
    allowed = {year, year - 1} if season_id.startswith("winter") else {year}
    return bool(years) and not years & allowed


# --------------------------------------------------------------------------- matching


def normalize_name(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()
    text = re.sub(r"['’`®™]", "", text.replace("&", " and ").replace("+", " and "))
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return re.sub(r"^the ", "", text)


def normalize_borough(value: str | None) -> str | None:
    text = re.sub(r"[^a-z]+", " ", (value or "").lower()).strip()
    text = re.sub(r"^the ", "", text)
    return {"new york": "manhattan", "staten island": "staten island"}.get(text, text) or None


def metres_apart(a, b) -> float:
    lat = math.radians((a["lat"] + b["lat"]) / 2)
    return math.hypot((a["lat"] - b["lat"]) * 111_320, (a["lon"] - b["lon"]) * 111_320 * math.cos(lat))


def same_place(a: dict, b: dict) -> bool:
    """Both records are at one location: within 200 m, else same borough and neighborhood."""
    if a.get("coordinates") and b.get("coordinates"):
        return metres_apart(a["coordinates"], b["coordinates"]) <= 200
    return bool(
        a.get("borough") and a.get("neighborhood")
        and normalize_borough(a["borough"]) == normalize_borough(b.get("borough"))
        and normalize_name(a["neighborhood"]) == normalize_name(b.get("neighborhood") or ""))


class Registry:
    """Known restaurants, newest season first. Decides which older record is which.

    Joined: the same slug, or the same full name together with the same location or
    the same tourism-board account id. A name alone is never enough.
    """

    def __init__(self) -> None:
        self.records: dict[str, list[dict]] = {}
        self.by_name: dict[str, set[str]] = defaultdict(set)
        self.renamed: list[tuple[str, str]] = []

    def match(self, record: dict) -> str | None:
        slug = record.get("slug")
        if slug in self.records:
            return slug
        keys = {
            key for key in self.by_name.get(normalize_name(record["name"]), ())
            if any(same_place(known, record) or (record.get("crmId") and record["crmId"] == known.get("crmId"))
                   for known in self.records[key])}
        return keys.pop() if len(keys) == 1 else None

    def add(self, record: dict) -> str:
        key = self.match(record)
        if key is None:
            key = record["slug"]
            self.records[key] = []
            self.by_name[normalize_name(record["name"])].add(key)
        elif key != record["slug"]:
            self.renamed.append((record["slug"], key))
        self.records[key].append(record)
        self.by_name[normalize_name(record["name"])].add(key)
        return key


# --------------------------------------------------------------------------- menu text


def fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()


class Vocabulary:
    """Words seen in English or in the current season's menus, to spot failed extraction."""

    def __init__(self, menus) -> None:
        counts: Counter = Counter()
        for text in menus:
            counts.update(set(re.findall(r"[a-z]{3,}", fold(text))))
        self.words = {word for word, n in counts.items() if n >= 3}
        dictionary = Path("/usr/share/dict/words")
        if dictionary.exists():
            self.words |= set(dictionary.read_text().lower().split())

    def quality(self, text: str) -> tuple[int, float, float]:
        """(words, share of them that are known, share of tokens that are lone letters)."""
        plain = fold(text)
        words = re.findall(r"[a-z]{3,}", plain)
        tokens = re.findall(r"[a-z]+", plain)
        known = sum(w in self.words or w.rstrip("s") in self.words for w in words)
        return (len(words), known / len(words) if words else 0.0,
                sum(len(t) == 1 for t in tokens) / len(tokens) if tokens else 1.0)

    def is_clean(self, text: str, least: int = 25) -> bool:
        count, known, lone = self.quality(text)
        return (count >= least and known >= 0.85 and lone <= 0.12
                and "\ufffd" not in text and not printed_twice(text))

    def wants_ocr(self, text: str) -> bool:
        return not self.is_clean(text, 60)

    def choose(self, text: str, ocr: str) -> str | None:
        """The better of the PDF's own text and the OCR text, or None if neither is usable."""
        text, ocr = clean_text(text), clean_text(ocr)
        text_ok, ocr_ok = self.is_clean(text), self.is_clean(ocr)
        if text_ok and not (ocr_ok and self.quality(ocr)[0] > 1.4 * self.quality(text)[0]):
            return text
        if ocr_ok:
            return ocr
        best = max((text, ocr), key=lambda t: self.quality(t)[0] * self.quality(t)[1] ** 2 * (1 - self.quality(t)[2]))
        count, known, lone = self.quality(best)
        usable = (count >= 15 and known >= 0.75 and lone <= 0.2
                  and best.count("\ufffd") <= 2 and not printed_twice(best))
        return best if usable else None


def printed_twice(text: str) -> bool:
    """Some PDFs draw each line twice, so its text comes out as "Soup of the daySoup of the day"."""
    lines = [line for line in text.splitlines() if len(line) >= 12]
    doubled = sum(any(sum(c.isalpha() for c in m.group(1)) >= 4 for m in re.finditer(r"(.{5,}) ?\1", line)) for line in lines)
    return doubled >= 4 and doubled > 0.15 * len(lines)


def clean_text(text: str) -> str:
    text = re.sub(r"[\ufffc\u200b\u00ad\ufeff]|[\x00-\x08\x0b-\x1f\x7f]", "", (text or "").replace("\r", "\n").replace("\x0c", "\n"))
    text = "".join(c for c in text if unicodedata.category(c) != "Co")
    text = "\n".join(re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.splitlines())
    return re.sub(r"\n{3,}", "\n\n", text).strip()


SWIFT_SOURCE = r"""
import AppKit
import Foundation
import PDFKit
import Vision
// usage: pdftext input output.json [ocr]
let a = CommandLine.arguments
let wantOCR = a.count == 4
var failed = false
func ocr(_ img: NSImage) -> String {
    var r = NSRect(origin: .zero, size: img.size)
    guard let cg = img.cgImage(forProposedRect: &r, context: nil, hints: nil) else { failed = true; return "" }
    let q = VNRecognizeTextRequest()
    q.recognitionLevel = .accurate
    q.usesLanguageCorrection = true
    q.recognitionLanguages = ["en-US"]
    do { try VNImageRequestHandler(cgImage: cg, options: [:]).perform([q]) } catch { failed = true }
    return (q.results ?? []).compactMap { $0.topCandidates(1).first }.filter { $0.confidence >= 0.3 }
        .map { $0.string }.joined(separator: "\n")
}
let url = URL(fileURLWithPath: a[1])
var text: [String] = [], scan: [String] = [], pages = 1
guard let data = try? Data(contentsOf: url) else { exit(2) }
let isPDF = data.prefix(1024).range(of: Data("%PDF".utf8)) != nil
if isPDF, let doc = PDFDocument(data: data) {
    pages = doc.pageCount
    for i in 0..<min(doc.pageCount, 12) {
        autoreleasepool {
            guard let p = doc.page(at: i) else { return }
            text.append(p.string ?? "")
            if wantOCR {
                let b = p.bounds(for: .cropBox)
                let s = min(200.0 / 72.0, 5000.0 / max(b.width, b.height, 1))
                scan.append(ocr(p.thumbnail(of: NSSize(width: b.width * s, height: b.height * s), for: .cropBox)))
            }
        }
    }
} else if let img = NSImage(data: data) {
    if wantOCR { scan.append(ocr(img)) }
} else { exit(2) }
if failed { exit(3) }
var o: [String: Any] = ["text": text.joined(separator: "\n\n"), "pages": pages]
if wantOCR { o["ocr"] = scan.joined(separator: "\n\n") }
try! JSONSerialization.data(withJSONObject: o).write(to: URL(fileURLWithPath: a[2]))
"""


def extract_text(files: list[Path], vocabulary: Vocabulary) -> None:
    """Write <file>.txt.json beside each PDF; OCR only where its own text is poor. macOS only."""
    binary = Path(tempfile.gettempdir()) / (
        "rw-history-pdftext-" + hashlib.sha256(SWIFT_SOURCE.encode()).hexdigest()[:12])
    jobs: queue.Queue = queue.Queue()
    for path in files:
        done = read_json(Path(str(path) + ".txt.json"))
        if done is None or ("ocr" not in done and vocabulary.wants_ocr(clean_text(done["text"]))):
            jobs.put(path)
    print(f"text extraction: {jobs.qsize()} files", flush=True)
    if jobs.empty():
        return
    if not binary.exists():
        source = binary.with_suffix(".swift")
        source.write_text(SWIFT_SOURCE)
        subprocess.run(["swiftc", "-O", str(source), "-o", str(binary)], check=True)

    def run(path: Path, *flags: str) -> bool:
        try:
            result = subprocess.run([str(binary), str(path), str(path) + ".txt.json", *flags],
                                    capture_output=True, timeout=300, check=False)
            if result.returncode:
                print(f"unreadable ({result.returncode}): {path.name}", flush=True)
            return result.returncode == 0
        except subprocess.TimeoutExpired:
            print(f"timed out: {path.name}", flush=True)
            return False

    def worker() -> None:
        while True:
            try:
                path = jobs.get_nowait()
            except queue.Empty:
                return
            sidecar = Path(str(path) + ".txt.json")
            if read_json(sidecar) is None and not run(path):
                continue
            if vocabulary.wants_ocr(clean_text(read_json(sidecar)["text"])):
                for _ in range(3):  # Vision sometimes fails when the machine is busy
                    if run(path, "ocr"):
                        break
                    time.sleep(3)

    run_threads(worker, 1)  # parallel Vision requests fail on macOS


# --------------------------------------------------------------------------- cache


def read_json(path: Path):
    return json.loads(path.read_text()) if path.exists() else None


def run_threads(target, count: int) -> None:
    threads = [threading.Thread(target=target) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


class Archive:
    """Rate-limited, cached Wayback downloads. Each response is stored gzipped with a sidecar."""

    def __init__(self) -> None:
        self.next_slot = 0.0
        self.lock = threading.Lock()

    def wait(self) -> None:
        with self.lock:
            at = max(time.time(), self.next_slot)
            self.next_slot = at + REQUEST_GAP_SECONDS
        time.sleep(max(0.0, at - time.time()))

    def get(self, url: str) -> tuple[bytes, dict]:
        for attempt in range(7):
            self.wait()
            try:
                request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
                with urllib.request.urlopen(request, timeout=120) as response:
                    body = response.read()
                    if response.headers.get("Content-Encoding") == "gzip" and body[:2] == b"\x1f\x8b":
                        body = gzip.decompress(body)
                    if not body or b"Temporarily Offline" in body[:600]:
                        raise OSError("archive offline")
                    return body, {
                        "url": response.geturl(),
                        "lastModified": response.headers.get("x-archive-orig-last-modified")}
            except urllib.error.HTTPError as error:
                if error.code in (308, 403, 404):
                    raise
                failure: Exception = error
            except OSError as error:
                failure = error
            with self.lock:
                self.next_slot = max(self.next_slot, time.time()) + 60
            print(f"retry {attempt + 1}: {url[-70:]}: {failure}", flush=True)
        raise OSError(f"gave up on {url}")

    def fetch_all(self, items: list[tuple[Path, str]]) -> None:
        jobs: queue.Queue = queue.Queue()
        for path, url in items:
            if not path.exists() and not path.with_suffix(".missing").exists():
                jobs.put((path, url))
        total = jobs.qsize()
        print(f"archive downloads: {total}", flush=True)

        def worker() -> None:
            while True:
                try:
                    path, url = jobs.get_nowait()
                except queue.Empty:
                    return
                try:
                    body, meta = self.get(url)
                except urllib.error.HTTPError as error:
                    path.with_suffix(".missing").write_text(str(error))
                    continue
                except OSError as error:
                    print(error, flush=True)
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix(".part")
                temporary.write_bytes(gzip.compress(body))
                temporary.replace(path)
                path.with_suffix(".json").write_text(json.dumps(meta))
                if jobs.qsize() % 25 == 0:
                    print(f"left {jobs.qsize()} of {total}", flush=True)

        run_threads(worker, 3)


def read_cdx(name: str) -> list[dict]:
    rows = []
    for line in (CACHE / "cdx" / f"{name}.txt").read_text().splitlines():
        timestamp, url, status, _, digest = line.split()
        if status == "200":
            rows.append({"timestamp": timestamp, "url": url, "digest": digest})
    return rows


def page_captures() -> list[dict]:
    """One row per distinct archived restaurant page taken during or near a past season."""
    seen, rows = set(), []
    for row in read_cdx("restaurant-week"):
        match = re.search(r"/restaurant-week/([a-z0-9-]+)/?(?:\?|$)", row["url"])
        day = row["timestamp"][:8]
        near = any(
            season["id"] != "summer-2026"
            and season["start"].replace("-", "")[:6] <= f"{int(day[:6]) + 1}"
            and day[:6] <= f"{int(season['end'].replace('-', '')[:6]) + 1}"
            for season in SEASONS)
        if not match or match.group(1) == "about" or not near or row["digest"] in seen:
            continue
        seen.add(row["digest"])
        rows.append({**row, "slug": match.group(1), "path": CACHE / "pages" / f"{row['timestamp']}-{match.group(1)}.gz"})
    return rows


def pdf_path(row: dict) -> Path:
    name = re.sub("[^A-Za-z0-9.-]+", "_", row["url"].split("/")[-1])[:80]
    return CACHE / "pdf" / f"{row['timestamp']}-{name}-{row['digest'][:6]}.gz"


def archive_url(timestamp: str, url: str, raw: bool = False) -> str:
    return f"{WAYBACK}{timestamp}{'id_' if raw else ''}/{quote(url, safe=':/%&()+,~?=' + chr(39))}"


def live_path(url: str) -> Path:
    return CACHE / "live" / hashlib.sha1(unquote(url).encode()).hexdigest()[:16]


def fetch_live(urls) -> None:
    """Download originals that are still online, noting their SHA-1.

    The archive publishes the SHA-1 of every capture, so a match proves that the
    file is byte for byte the archived one without another archive request.
    """
    (CACHE / "live").mkdir(parents=True, exist_ok=True)
    for url in sorted(set(urls)):
        base = live_path(url)
        if Path(f"{base}.json").exists():
            continue
        meta = {"url": url}
        try:
            request = urllib.request.Request(quote(url, safe=":/%&()+,~?='"), headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=90) as response:
                body = response.read()
                meta.update(status=200, lastModified=response.headers.get("Last-Modified"), sha1=base64.b32encode(hashlib.sha1(body).digest()).decode())
            Path(f"{base}.pdf").write_bytes(body)
        except urllib.error.HTTPError as error:
            meta["status"] = error.code
        except OSError as error:
            print(f"live copy failed: {url}: {error}", flush=True)
            continue
        Path(f"{base}.json").write_text(json.dumps(meta))
        time.sleep(0.2)


def fetch_everything() -> None:
    archive = Archive()
    (CACHE / "cdx").mkdir(parents=True, exist_ok=True)
    fields = "&fl=timestamp,original,statuscode,length,digest&limit=20000"
    for name, query in {
        "restaurant-week": "url=www.nyctourism.com/restaurant-week/*&filter=statuscode:200",
        "s3-pdf": f"url={BUCKET}/*&filter=mimetype:application/pdf",
        "ctf-pdf": "url=assets.ctfassets.net/1aemqu6a6t65/*&filter=original:.*pdf.*",
    }.items():
        path = CACHE / "cdx" / f"{name}.txt"
        if not path.exists():
            path.write_bytes(archive.get(f"{CDX}?{query}{fields}")[0])
    items = [(CACHE / "landing" / f"{t}-{kind}.gz", archive_url(t, u, raw=True))
             for (t, u), kind in ((S23_LANDING, "landing"), (S25_LANDING, "landing"), (W26_API, "api"))]
    archive.fetch_all(items)
    archive.fetch_all([(row["path"], archive_url(row["timestamp"], row["url"], raw=True)) for row in page_captures()])
    pdf_rows = [r for r in read_cdx("s3-pdf") if menu_folder(r["url"]) in {"menus-", "srw24", "wrw25", "srw25"}]
    linked = [r["menuUrl"] for r in page_records() + landing_records() if r["menuUrl"]]
    fetch_live([r["url"] for r in pdf_rows] + linked)
    # Only versions that are no longer online have to come from the archive itself.
    wanted = {}
    for row in pdf_rows:
        live = read_json(Path(f"{live_path(row['url'])}.json")) or {}
        if live.get("sha1") != row["digest"]:
            wanted.setdefault((unquote(row["url"]), row["digest"]), row)
    archive.fetch_all([(pdf_path(r), archive_url(r["timestamp"], r["url"], raw=True)) for r in wanted.values()])


# --------------------------------------------------------------------------- reading captures


def next_data(html: str) -> dict | None:
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    return json.loads(match.group(1)) if match else None


def walk(value):
    yield value
    children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    for child in children:
        yield from walk(child)


def attachment_urls(fields: dict) -> list[str]:
    urls = []
    for item in fields.get("restaurantPdfAsset") or []:
        for node in walk(item):
            url = isinstance(node, dict) and isinstance(node.get("file"), dict) and node["file"].get("url")
            if url and url not in urls:
                urls.append(url)
    return ["https:" + u if u.startswith("//") else u for u in urls]


def participant_record(fields: dict, source_url: str, timestamp: str, slug: str | None = None) -> dict | None:
    """One restaurant's programme entry, as the old site stored it."""
    venue = (fields.get("promocodeFor") or {}).get("fields") or {}
    title = re.match(r"\s*(\d+) - .*?\| (.+?) Venue\s*$", fields.get("title") or "")
    name = venue.get("displayTitle") or venue.get("title") or (title and title.group(2))
    if not name:
        return None
    parts = [p.strip() for p in (venue.get("venueAddress") or "").split(",")]
    attachments = attachment_urls(fields)
    return {
        "slug": venue.get("slug") or slug or re.sub(r"[^a-z0-9]+", "-", fold(name)).strip("-"), "name": name.strip(), "crmId": title and title.group(1),
        "borough": parts[-3] if len(parts) >= 4 else None, "neighborhood": None,
        "coordinates": venue.get("location"),
        "mealPrices": parse_offers(fields.get("restaurantOfferTags")),
        "weeks": len(set(fields.get("restaurantInclusionWeek") or [])) or None,
        "menuUrl": fields.get("menuFileUrl") or fields.get("fileUrl") or (attachments[0] if len(attachments) == 1 else None),
        "sourceUrl": source_url, "timestamp": timestamp,
    }


def read_page(html: str, slug: str) -> tuple[dict | None, str]:
    """(programme fields, the page's own date text) for one archived restaurant page."""
    data = next_data(html)
    if data:
        props = data["props"]["pageProps"]
        fields = props.get("page") or {}
        dates = " ".join(
            f"{w['start']} - {w['end']}" for w in (props.get("rwWeeks") or {}).values()
            if isinstance(w, dict) and w.get("start") and w.get("end"))
        return (fields if "restaurantInclusionWeek" in fields else None), dates or html
    import scrape_restaurant_week as scraper

    records = scraper.extract_flight_records(html)
    fields = None
    for root in records.values():
        for node in walk(root):
            if isinstance(node, dict) and "restaurantInclusionWeek" in node and (
                    fields is None or node.get("menuFileUrl")):
                fields = scraper.resolve_flight_value(
                    {k: node.get(k) for k in ("title", "restaurantInclusionWeek", "restaurantOfferTags", "menuFileUrl")}, records)
    if fields:
        venue = None
        try:
            venue = scraper.extract_venue_entry(html, slug)
        except scraper.ScrapeError:
            pass
        fields["promocodeFor"] = venue
    weeks = " ".join(re.findall(r"Week \d \(([^)]*)\)", html))
    return fields, weeks or html


def page_records() -> list[dict]:
    records = []
    for row in page_captures():
        if not row["path"].exists():
            continue
        html = gzip.decompress(row["path"].read_bytes()).decode("utf-8", "replace")
        fields, dates = read_page(html, row["slug"])
        record = fields and participant_record(fields, archive_url(row["timestamp"], row["url"]), row["timestamp"], row["slug"])
        if not record:
            continue
        record["season"], record["evidence"] = assign_season(row["timestamp"], dates, record["menuUrl"])
        records.append(record)
    return records


def landing_records() -> list[dict]:
    """Listings embedded in archived landing pages, plus one page of the Winter 2026 listing."""
    records = []
    for (timestamp, url), season_id in ((S23_LANDING, "summer-2023"), (S25_LANDING, "summer-2025")):
        html = gzip.decompress((CACHE / "landing" / f"{timestamp}-landing.gz").read_bytes()).decode("utf-8", "replace")
        assert season_from_dates(html, int(timestamp[:4])) == season_id
        for node in walk(next_data(html)):
            if isinstance(node, dict) and "restaurantInclusionWeek" in node:
                record = participant_record(node, archive_url(timestamp, url), timestamp)
                if record:
                    records.append({**record, "season": season_id, "evidence": "dates"})
    timestamp, url = W26_API
    listing = json.loads(gzip.decompress((CACHE / "landing" / f"{timestamp}-api.gz").read_bytes()))
    # Only the first page of this listing was archived: 12 of 609 restaurants.
    for item in listing["items"]:
        weeks = item.get("restaurantInclusionWeek") or []
        assert not weeks or any(season_from_dates(w, 2026) == "winter-2026" or "Week 1 " not in w for w in weeks)
        records.append({
            "slug": item["slug"], "name": item["shortTitle"].strip(), "crmId": None, "borough": item.get("borough"),
            "neighborhood": item.get("neighborhood"), "coordinates": None,
            "mealPrices": parse_offers(item.get("mealTypes")), "weeks": len(weeks) or None,
            "menuUrl": item.get("menuFileUrl") or None, "sourceUrl": archive_url(timestamp, url),
            "timestamp": timestamp, "season": "winter-2026", "evidence": "dates"})
    return records


# --------------------------------------------------------------------------- menus


def is_cut_short(path: Path) -> bool:
    """Some captures stop at exactly 5 MiB, which leaves a file nobody can open."""
    if path.stat().st_size != 5 * 1024 * 1024:
        return False
    with path.open("rb") as handle:
        handle.seek(-2048, os.SEEK_END)
        return b"%%EOF" not in handle.read()


class Menus:
    """Finds the archived version of a menu PDF that belongs to one season."""

    def __init__(self, vocabulary: Vocabulary) -> None:
        self.vocabulary = vocabulary
        self.captures: dict[str, list[dict]] = defaultdict(list)
        for row in read_cdx("s3-pdf") + read_cdx("ctf-pdf"):
            self.captures[unquote(row["url"])].append(row)
        self.rejected: list[tuple[str, str, str]] = []
        self.unreadable: list[tuple[str, str]] = []

    def files(self) -> list[Path]:
        for packed in (CACHE / "pdf").glob("*.gz"):
            plain = packed.with_suffix(".pdf")
            if not plain.exists():
                plain.write_bytes(gzip.decompress(packed.read_bytes()))
        return sorted(p for folder in ("live", "pdf") for p in (CACHE / folder).glob("*.pdf") if not is_cut_short(p))

    def text_of(self, path: Path) -> str | None:
        done = read_json(Path(str(path) + ".txt.json"))
        return self.vocabulary.choose(done["text"], done.get("ocr", "")) if done else None

    def versions(self, url: str) -> list[dict]:
        """Every held version of a file with its capture day; live-only versions have no capture."""
        live = read_json(Path(f"{live_path(url)}.json")) or {}
        found, captured = [], set()
        rows = self.captures.get(unquote(url), [])
        held = {r["digest"]: pdf_path(r).with_suffix(".pdf") for r in rows if pdf_path(r).with_suffix(".pdf").exists()}
        for row in rows:
            path = Path(f"{live_path(url)}.pdf") if live.get("sha1") == row["digest"] else held.get(row["digest"])
            if path and not is_cut_short(path):
                captured.add(row["digest"])
                found.append({"day": row["timestamp"][:8], "path": path, "url": archive_url(row["timestamp"], row["url"]), "digest": row["digest"]})
        if live.get("sha1") and live["sha1"] not in captured:
            modified = live.get("lastModified")
            day = dt.datetime.strptime(modified, "%a, %d %b %Y %H:%M:%S %Z").strftime("%Y%m%d") if modified else None
            found.append({"day": None, "modified": day, "path": Path(f"{live_path(url)}.pdf"), "url": url, "digest": live["sha1"]})
        return found

    def mentions(self, url: str, name: str) -> bool:
        """The restaurant's name, without its branch, is printed in the menu."""
        brand = normalize_name(re.split(r" [-–] ", name)[0]).replace(" ", "")
        texts = (self.text_of(version["path"]) or "" for version in self.versions(url))
        return len(brand) >= 5 and any(brand in normalize_name(text).replace(" ", "") for text in texts)

    def find(self, season_id: str, url: str, linked: bool) -> dict | None:
        """The season's version of `url`, or None.

        `linked` says that a page of this season points at the file. Without that
        link, a file in a folder two seasons shared needs its own text to say which
        season it is for.
        """
        folder = menu_folder(url)
        choices = []
        for version in self.versions(url):
            day, modified = version["day"], version.get("modified")
            if folder is None:  # Contentful assets never change behind one address
                ok = linked
            elif folder != SEASON_BY_ID[season_id]["folder"]:
                ok = False
            elif season_id == "summer-2025":
                ok = "20250601" <= (day or modified or "") <= "20251130"
            elif season_id == "winter-2026":
                # A file changed after February 2026 may be a Summer 2026 submission. It counts
                # only if a Winter 2026 page links to it and the menu itself says Winter 2026.
                ok = "20260101" <= day <= "20260315" if day else linked and (modified or "9") <= "20260630"
                version["mustSaySeason"] = not linked or (not day and modified > "20260228")
            else:
                end = SEASON_BY_ID[season_id]["end"].replace("-", "")
                ok = bool(day) or (modified or "9") <= f"{int(end) + 10000}"
            if ok:
                choices.append(version)
        start = SEASON_BY_ID[season_id]["start"].replace("-", "")
        choices.sort(key=lambda v: (v["day"] is None, abs(int(v["day"] or start) - int(start))))
        for version in choices:
            text = self.text_of(version["path"])
            named = season_named_in_menu(text or "")
            if text and menu_conflicts(text, season_id):
                self.rejected.append((season_id, version["url"], named or "another year"))
                continue
            if version.get("mustSaySeason") and named != season_id:
                self.rejected.append((season_id, version["url"], "season not certain"))
                continue
            if not text:
                self.unreadable.append((season_id, version["url"]))
            return {"menuUrl": version["url"], "menuText": text}
        return None


def file_name_matches(url: str, name: str) -> bool:
    """A menu file is called <account id>-<RestaurantName>-menu.pdf."""
    match = re.search(r"(?:/|menus-)(\d+)-(.+?)-menu\.pdf$", unquote(url), re.I)
    if not match:
        return False
    in_file, in_name = (
        re.sub(r"^the", "", normalize_name(value).replace(" ", "")) for value in (match.group(2), name))
    return in_file == in_name


# --------------------------------------------------------------------------- output


def snapshot_records(snapshot: dict, season_id: str, with_menus: bool = False) -> list[dict]:
    """Records from a restaurants.json-style file."""
    records = []
    for item in snapshot["restaurants"]:
        menu = item.get("menu") or {}
        file_id = re.search(r"/(\d+)-[^/]*$", menu.get("url") or "")
        prices = {meal: sorted(item["mealPrices"][meal]) for meal in MEALS if (item.get("mealPrices") or {}).get(meal)}
        records.append({
            "slug": item["slug"], "name": item["name"], "crmId": file_id and file_id.group(1),
            "borough": item.get("borough"), "neighborhood": item.get("neighborhood"),
            "coordinates": item.get("coordinates"), "mealPrices": prices or None,
            "weeks": len(item.get("weeksParticipating") or []) or None,
            "menuUrl": menu.get("url"), "menuText": menu.get("text") if with_menus else None,
            "sourceUrl": item.get("officialDetailUrl"), "season": season_id})
    return records


def season_entry(record: dict) -> dict:
    return {k: record.get(k) for k in ("mealPrices", "weeks", "menuUrl", "menuText", "sourceUrl")}


def season_header(season_id: str, start: str, end: str, listing: str, source: str) -> dict:
    return {"id": season_id, "label": season_label(season_id), "start": start, "end": end,
            "listing": listing, "restaurants": 0, "withMenus": 0, "source": source}


def finish(history: dict) -> dict:
    """Recount, order and stamp."""
    history["generatedAt"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    history["seasons"].sort(key=lambda s: s["start"])
    order = [s["id"] for s in history["seasons"]]
    for season in history["seasons"]:
        held = [r["seasons"][season["id"]] for r in history["restaurants"].values() if season["id"] in r["seasons"]]
        season["restaurants"] = len(held)
        season["withMenus"] = sum(bool(e["menuUrl"]) for e in held)
    history["restaurants"] = {
        slug: {"name": r["name"], "seasons": {i: r["seasons"][i] for i in order if i in r["seasons"]}}
        for slug, r in sorted(history["restaurants"].items()) if r["seasons"]}
    return {"generatedAt": history["generatedAt"], "seasons": history["seasons"], "restaurants": history["restaurants"]}


def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"


def write(history: dict, output: Path, menus_output: Path) -> None:
    """Write history.json, moving menu texts to a second file when it would be too large."""
    text = dump(history)
    if len(text.encode()) > SIZE_LIMIT:
        menus: dict[str, dict[str, str]] = {}
        light = json.loads(text)
        for slug, restaurant in light["restaurants"].items():
            for season_id, entry in restaurant["seasons"].items():
                if entry["menuText"]:
                    menus.setdefault(slug, {})[season_id] = entry["menuText"]
                    entry["menuText"] = None
        menus_output.write_text(dump(menus), encoding="utf-8")
        text = dump(light)
    elif menus_output.exists():
        menus_output.unlink()
    output.write_text(text, encoding="utf-8")
    print(f"wrote {output.name}: {len(text.encode()):,} bytes")


def load_history(output: Path, menus_output: Path) -> dict:
    history = json.loads(output.read_text(encoding="utf-8"))
    for slug, texts in (read_json(menus_output) or {}).items():
        for season_id, text in texts.items():
            history["restaurants"][slug]["seasons"][season_id]["menuText"] = text
    return history


def add_snapshot(history: dict, snapshot: dict, season_id: str, *, with_menus: bool = False,
                 start: str | None = None, end: str | None = None, places: dict | None = None) -> dict:
    """Add or replace one season. The newest season's slugs become the keys.

    `places` is a restaurants.json-style file that says where already known slugs
    are. A restaurant whose slug changed is joined only if its location is known
    there; otherwise it stays separate.
    """
    event = snapshot.get("event") or {}
    start, end = start or event.get("official_program_start"), end or event.get("official_program_end")
    if not start or not end:
        raise ValueError("the snapshot has no programme dates; pass --start and --end")
    history["seasons"] = [s for s in history["seasons"] if s["id"] != season_id]
    for restaurant in history["restaurants"].values():
        restaurant["seasons"].pop(season_id, None)
    newest = all(s["start"] < start for s in history["seasons"])
    history["seasons"].append(season_header(
        season_id, start, end, "complete", "The official Restaurant Week listing, saved while the season was live."))
    known = {r["slug"]: r for r in (places or {}).get("restaurants", [])}
    registry = Registry()
    for slug, restaurant in history["restaurants"].items():
        registry.add({**known.get(slug, {}), "slug": slug, "name": restaurant["name"]})
    for record in snapshot_records(snapshot, season_id, with_menus):
        key = registry.match(record)
        if key is None or season_id in history["restaurants"][key]["seasons"]:
            key = record["slug"]
            history["restaurants"].setdefault(key, {"name": record["name"], "seasons": {}})
        elif newest and key != record["slug"]:
            history["restaurants"][record["slug"]] = history["restaurants"].pop(key)
            key = record["slug"]
        if newest:
            history["restaurants"][key]["name"] = record["name"]
        history["restaurants"][key]["seasons"][season_id] = season_entry(record)
    return finish(history)


SOURCES = {
    "summer-2023": ("complete", "The full list on the official Restaurant Week page, archived August 11, 2023."),
    "winter-2024": ("partial", "Official restaurant pages and menu files that the Wayback Machine happened to save."),
    "summer-2024": ("partial", "Official restaurant pages and menu files that the Wayback Machine happened to save."),
    "winter-2025": ("partial", "Official restaurant pages and menu files that the Wayback Machine happened to save."),
    "summer-2025": ("partial", "Official restaurant pages, featured lists and menu files that the Wayback Machine happened to save."),
    "winter-2026": ("partial", "Official restaurant pages and menu files that the Wayback Machine happened to save."),
}


def merge_captures(records: list[dict]) -> dict:
    """One season of one restaurant from several captures: the latest capture that has each fact.

    Captures taken after the season's last day come last, since they may be stale.
    """
    end = SEASON_BY_ID[records[0]["season"]]["end"].replace("-", "")
    ordered = sorted(records, key=lambda r: (r["timestamp"][:8] <= end, r["timestamp"]), reverse=True)
    base = dict(next((r for r in ordered if r["mealPrices"]), ordered[0]))
    base["menuUrls"] = list(dict.fromkeys(r["menuUrl"] for r in ordered if r["menuUrl"]))
    return base


def build(report_path: Path) -> dict:
    snapshot = json.loads(CURRENT.read_text(encoding="utf-8"))
    vocabulary = Vocabulary((r.get("menu") or {}).get("text") or "" for r in snapshot["restaurants"])
    menus = Menus(vocabulary)
    extract_text(menus.files(), vocabulary)

    registry = Registry()
    history: dict = {"seasons": [], "restaurants": {}}
    for record in snapshot_records(snapshot, "summer-2026"):
        key = registry.add(record)
        history["restaurants"][key] = {"name": record["name"], "seasons": {"summer-2026": season_entry(record)}}
    current = SEASON_BY_ID["summer-2026"]
    history["seasons"].append(season_header(
        "summer-2026", current["start"], current["end"], "complete", "The official Restaurant Week listing, saved in July 2026."))

    records = landing_records() + page_records()
    report: dict = {"undated": [], "movedOrReused": [], "priceChangedWithinSeason": [], "unmatchedMenus": []}
    report["undated"] = [(r["sourceUrl"], r["evidence"]) for r in records if not r["season"]]
    report["seasonEvidence"] = {f"{s} {e}": n for (s, e), n in sorted(
        Counter((str(r["season"]), r["evidence"]) for r in records).items())}
    by_season: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        if record["season"] and record["season"] != "summer-2026":
            by_season[record["season"]].append(record)

    crm_names: dict[str, dict[str, str]] = defaultdict(dict)  # account id -> key -> name
    for key, known in registry.records.items():
        for r in known:
            if r["crmId"]:
                crm_names[r["crmId"]][key] = r["name"]
    past = [s for s in reversed(SEASONS) if s["id"] != "summer-2026"]
    grouped: dict[str, dict[str, list[dict]]] = {}
    for season in past:  # newest first, so that keys settle on the most recent slug
        groups: dict[str, list[dict]] = defaultdict(list)
        for record in by_season[season["id"]]:
            key = registry.add(record)
            first = registry.records[key][0]
            if first.get("coordinates") and record.get("coordinates") and metres_apart(first["coordinates"], record["coordinates"]) > 300:
                report["movedOrReused"].append((season["id"], key, first["name"], record["name"], round(metres_apart(first["coordinates"], record["coordinates"]))))
            if record["crmId"]:
                crm_names[record["crmId"]][key] = record["name"]
            groups[key].append(record)
        grouped[season["id"]] = groups

    for season in past:
        season_id = season["id"]
        listing, source = SOURCES[season_id]
        history["seasons"].append(season_header(season_id, season["start"], season["end"], listing, source))
        entries: dict[str, dict] = {}
        used: set[str] = set()
        for key, group in grouped[season_id].items():
            record = merge_captures(group)
            prices = {json.dumps(r["mealPrices"], sort_keys=True) for r in group if r["mealPrices"]}
            if len(prices) > 1:
                report["priceChangedWithinSeason"].append((season_id, key, sorted(prices)))
            record["menuUrl"], record["menuText"] = None, None
            for url in record["menuUrls"]:
                used.add(unquote(url))
                menu = menus.find(season_id, url, linked=True)
                if menu:
                    record.update(menu)
                    break
            entries[key] = record
        # Menu files saved without a page: joined by account id and restaurant name together.
        for url in sorted(menus.captures):
            if menu_folder(url) != season["folder"] or season["folder"] is None or url in used:
                continue
            account = re.search(r"(?:/|menus-)(\d+)-", url)
            known = crm_names.get(account.group(1)) if account else None
            if known:
                keys = [k for k, name in known.items() if file_name_matches(url, name)]
            else:
                # Unknown account: one restaurant of exactly this name, which the menu itself must repeat.
                keys = sorted({k for k, rs in registry.records.items() if any(file_name_matches(url, r["name"]) for r in rs)})
                keys = keys if len(keys) == 1 and menus.mentions(url, registry.records[keys[0]][0]["name"]) else []
            if len(keys) != 1:
                report["unmatchedMenus"].append((season_id, url))
                continue
            menu = menus.find(season_id, url, linked=False)
            if not menu:
                continue
            entry = entries.get(keys[0])
            if entry is None:
                if listing == "complete":
                    report["unmatchedMenus"].append((season_id, url))
                    continue
                entries[keys[0]] = {"name": registry.records[keys[0]][0]["name"], "mealPrices": None, "weeks": None, "sourceUrl": menu["menuUrl"], **menu}
            elif not entry["menuUrl"]:
                entry.update(menu)
        for key, record in entries.items():
            restaurant = history["restaurants"].setdefault(key, {"name": record["name"], "seasons": {}})
            restaurant["seasons"][season_id] = season_entry(record)

    report["renamedSlugs"] = registry.renamed
    report["menusFromOtherSeasons"] = menus.rejected
    report["unreadableMenus"] = menus.unreadable
    report_path.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    return finish(history)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fetch", action="store_true", help="download missing captures first")
    parser.add_argument("--add-snapshot", type=Path, metavar="JSON", help="restaurants.json-style file to add as a season")
    parser.add_argument("--season-id", help='for --add-snapshot, e.g. "winter-2027"')
    parser.add_argument("--start", help="for --add-snapshot: first day, if the file does not say")
    parser.add_argument("--end", help="for --add-snapshot: last day, if the file does not say")
    parser.add_argument("--with-menus", action="store_true", help="for --add-snapshot: keep the menu texts")
    parser.add_argument("--places", type=Path, default=CURRENT, help="for --add-snapshot: file with the locations of known slugs")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    menus_output = args.output.with_name(MENUS_OUTPUT.name)
    if args.add_snapshot:
        if not re.fullmatch(r"(summer|winter)-20\d\d", args.season_id or ""):
            parser.error("--season-id must look like winter-2027")
        history = add_snapshot(
            load_history(args.output, menus_output), json.loads(args.add_snapshot.read_text(encoding="utf-8")),
            args.season_id, with_menus=args.with_menus, start=args.start, end=args.end, places=read_json(args.places))
    else:
        if args.fetch:
            fetch_everything()
        history = build(CACHE / "report.json")
    write(history, args.output, menus_output)
    for season in history["seasons"]:
        prices = sum(bool(r["seasons"].get(season["id"], {}).get("mealPrices")) for r in history["restaurants"].values())
        texts = sum(bool(r["seasons"].get(season["id"], {}).get("menuText")) for r in history["restaurants"].values())
        print(f"{season['label']}: {season['restaurants']} restaurants ({season['listing']}), {prices} with prices, "
              f"{season['withMenus']} menu links, {texts} menu texts")


if __name__ == "__main__":
    main()
