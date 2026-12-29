#!/usr/bin/env python3
"""Maintain a growing archive of every NYC restaurant health inspection.

The city's open dataset only holds about three years of inspections, and only
for restaurants that are still open. This script merges it into health-archive/
without ever dropping an inspection that was stored before, so the archive
keeps what the city removes. See health-archive/README.md for the format.

    python3 scripts/build_health_archive.py               # refresh from the city
    python3 scripts/build_health_archive.py --snapshots   # also merge old Wayback captures
    python3 scripts/build_health_archive.py --verify      # compare with ABC Eats details
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import re
import shutil
import statistics
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ElementTree
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATASET = "43nn-pn8j"
API = f"https://data.cityofnewyork.us/resource/{DATASET}"
USER_AGENT = "public-data-archive/1.0"
PAGE_SIZE = 50_000
NEVER_INSPECTED = "1900-01-01"
BOROUGHS = ("Manhattan", "Bronx", "Brooklyn", "Queens", "Staten Island")
UNKNOWN_BOROUGH = "Unknown"

# Full-dataset captures of the same city export in the Internet Archive.
# (timestamp, format, scheme, query string)
_Q = "?accessType=DOWNLOAD"
SNAPSHOTS = (
    ("20150908031922", "csv", "https", _Q),
    ("20161210134227", "csv", "https", _Q),
    ("20170115232758", "csv", "https", _Q),
    ("20170422172238", "csv", "https", _Q),
    ("20201106020601", "csv", "https", _Q),
    ("20210529185923", "csv", "https", _Q),
    ("20220626053405", "csv", "https", ""),
    ("20221130103536", "csv", "https", _Q),
    ("20230510195616", "csv", "https", _Q),
    ("20230810232010", "csv", "https", _Q),
    ("20231117063638", "csv", "https", _Q),
    ("20240303100815", "xml", "https", _Q),
    ("20240708125510", "csv", "http", _Q),
    ("20240928031215", "csv", "https", _Q),
    ("20250201061947", "csv", "https", _Q),
    ("20250502071901", "csv", "https", _Q),
    ("20250722120827", "csv", "https", _Q),
    ("20251115135820", "csv", "https", _Q),
    ("20260121205029", "csv", "https", _Q),
    ("20260403010027", "csv", "https", _Q),
)

# Short labels for the city's long "action" sentences, which older exports write
# without the final full stop. Anything not listed is stored word for word.
RESULTS = {
    "Violations were cited in the following area(s)": "Violations cited",
    "No violations were recorded at the time of this inspection": "No violations",
    "Establishment Closed by DOHMH. Violations were cited in the following area(s) "
    "and those requiring immediate action were addressed": "Closed by DOHMH",
    "Establishment re-closed by DOHMH": "Re-closed by DOHMH",
    "Establishment re-opened by DOHMH": "Re-opened by DOHMH",
}
# The May 2021 export wrote letters instead of sentences. Their meaning was
# worked out from about 245,000 violation rows that the 2020 and 2022 exports
# also hold, where each letter lines up with one sentence.
RESULTS.update(dict.fromkeys("CDEFPSTU", "Violations cited"))
RESULTS.update({"B": "No violations", "G": "Closed by DOHMH", "O": "Re-opened by DOHMH"})
RESULTS.update(dict.fromkeys("8W", "Re-closed by DOHMH"))
# Severity: words normally, Y/N in the 2020 export, C/G/A/N/T in the 2021 one.
FLAG_FIELDS = {"critical": "critical", "not critical": "notCritical", "not applicable": "unflagged"}
FLAG_FIELDS.update({"": "unflagged", "y": "critical", "c": "critical"})
FLAG_FIELDS.update(dict.fromkeys("gant", "notCritical"))
VIOLATION_FIELDS = ("critical", "notCritical", "unflagged")
GRADES = {"Not Yet Graded": "N"}  # spelled out until about 2020
INFO_FIELDS = ("name", "borough", "address", "zip", "phone", "cuisine", "lat", "lon")

# (date, type) -> inspection
Inspections = Dict[Tuple[str, str], Dict[str, Any]]


# ---------------------------------------------------------------- cleaning


def clean(value: Any) -> str:
    text = str(value or "")
    if "\u00c2" in text or "\u00c3" in text:
        # Some old exports hold UTF-8 that was decoded as Latin-1 ("CafÃ©").
        try:
            text = text.encode("latin-1").decode("utf-8")
        except UnicodeError:
            pass
    return re.sub(r"\s+", " ", text).strip()


def parse_date(value: Any) -> Optional[str]:
    """Accept 2026-12-25T00:00:00.000 and 12/25/2026."""
    text = clean(value)
    match = re.match(r"(\d{4})-(\d\d)-(\d\d)", text)
    if match:
        return "-".join(match.groups())
    match = re.match(r"(\d\d?)/(\d\d?)/(\d{4})", text)
    if match:
        month, day, year = match.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}"
    return None


def parse_score(value: Any) -> Optional[int]:
    try:
        score = int(float(clean(value)))
    except ValueError:
        return None
    return score if score >= 0 else None  # some old exports write -1 for "none"


def parse_coordinate(value: Any) -> Optional[float]:
    try:
        number = round(float(clean(value)), 6)
    except ValueError:
        return None
    return number or None  # the city writes 0 when it has no location


def parse_borough(value: Any) -> str:
    text = clean(value).title()
    return text if text in BOROUGHS else UNKNOWN_BOROUGH


def column_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.replace("\ufeff", "").lower()).strip("_")


# ------------------------------------------------------------------ codes


class CodeBook:
    """Violation codes and every wording the city has used for each.

    The city rewrites and sometimes reassigns codes. The first wording stored
    for a code is referenced as "04L"; other wordings as "04L#2", "04L#3" and
    so on. The list only grows, so stored references stay valid.
    """

    def __init__(self, data: Optional[Dict[str, List[str]]] = None) -> None:
        self.wordings: Dict[str, List[str]] = {k: list(v) for k, v in (data or {}).items()}
        self._index = {
            (code, self._key(text)): position
            for code, texts in self.wordings.items()
            for position, text in reversed(list(enumerate(texts)))
        }

    @staticmethod
    def _key(text: str) -> str:
        """Ignore case, punctuation, spacing and broken characters."""
        return re.sub(r"[^a-z0-9]+", "", text.lower())

    def reference(self, code: str, text: str) -> Optional[str]:
        code, text = clean(code).upper(), clean(text)
        if not code:
            return text or None  # keep code-less violations as their text
        if not text:
            self.wordings.setdefault(code, [])
            return code
        key = (code, self._key(text))
        position = self._index.get(key)
        if position is None:
            texts = self.wordings.setdefault(code, [])
            texts.append(text)
            position = self._index[key] = len(texts) - 1
        return code if position == 0 else f"{code}#{position + 1}"

    def text(self, reference: str) -> str:
        code, _, number = reference.partition("#")
        texts = self.wordings.get(code)
        if texts is None:
            return reference
        return texts[int(number or 1) - 1] if texts else code


# ---------------------------------------------------------------- reading


def open_text(path: Path) -> io.TextIOBase:
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace", newline="")
    return open(path, "r", encoding="utf-8", errors="replace", newline="")


def read_csv(path: Path) -> Iterator[Dict[str, str]]:
    with open_text(path) as handle:
        reader = csv.reader(handle)
        header = [column_name(name) for name in next(reader)]
        for row in reader:
            if len(row) >= len(header) - 1:
                yield dict(zip(header, row))
            elif row:
                raise ValueError(f"{path.name}: broken row near line {reader.line_num}")


def read_xml(path: Path) -> Iterator[Dict[str, str]]:
    with gzip.open(path, "rb") as handle:
        for _event, element in ElementTree.iterparse(handle):
            if element.tag == "row":
                fields = {column_name(child.tag): child.text or "" for child in element}
                if "camis" in fields:
                    yield fields
                element.clear()


def read_source(path: Path) -> Iterator[Dict[str, str]]:
    return read_xml(path) if ".xml" in path.name else read_csv(path)


class Snapshot:
    """One export of the city dataset, with its rows grouped into inspections."""

    def __init__(self, rows: Iterable[Dict[str, str]], codes: CodeBook) -> None:
        self.rows = 0
        self.date = ""  # when the city produced the export
        self.info: Dict[str, Dict[str, Any]] = {}
        self.inspections: Dict[str, Inspections] = defaultdict(dict)
        self.conflicts = 0
        self.unrecognised: Counter = Counter()
        self._wordings: Counter = Counter()
        for row in rows:
            self.rows += 1
            self._add(row)
        self._resolve(codes)

    def _resolve(self, codes: CodeBook) -> None:
        """Swap (code, text) pairs for references, commonest wording first.

        Sorting makes the numbering independent of the row order.
        """
        order = sorted(self._wordings.items(), key=lambda pair: (pair[0][0], -pair[1], pair[0][1]))
        references = {pair: codes.reference(*pair) for pair, _count in order}
        for inspections in self.inspections.values():
            for inspection in inspections.values():
                resolved: Dict[str, str] = {}
                for pair, flag in inspection["violations"].items():
                    reference = references[pair]
                    if resolved.get(reference) != "critical":
                        resolved[reference] = flag
                inspection["violations"] = resolved

    def _add(self, row: Dict[str, str]) -> None:
        camis = clean(row.get("camis"))
        if not camis.isdigit():
            raise ValueError(f"unexpected CAMIS {camis!r} in row {self.rows}")
        self.date = max(self.date, parse_date(row.get("record_date")) or "")
        if camis not in self.info:
            address = clean(f"{row.get('building') or ''} {row.get('street') or ''}")
            self.info[camis] = {
                "name": clean(row.get("dba")),
                "borough": parse_borough(row.get("boro")),
                "address": address,
                "zip": clean(row.get("zipcode")).split(".")[0],
                "phone": clean(row.get("phone")),
                "cuisine": clean(row.get("cuisine_description")),
                "lat": parse_coordinate(row.get("latitude")),
                "lon": parse_coordinate(row.get("longitude")),
            }

        day = parse_date(row.get("inspection_date"))
        if day is None or day == NEVER_INSPECTED:
            return
        kind = sys.intern(clean(row.get("inspection_type")))
        action = clean(row.get("action"))
        grade = clean(row.get("grade"))
        if action.rstrip(".") not in RESULTS:
            self.unrecognised[f"action {action!r}"] += 1
        facts = {
            "result": sys.intern(RESULTS.get(action.rstrip("."), action)),
            "score": parse_score(row.get("score")),
            "grade": GRADES.get(grade, grade) or None,
            "gradeDate": parse_date(row.get("grade_date")),
        }
        inspection = self.inspections[camis].get((day, kind))
        if inspection is None:
            inspection = dict(facts, violations={})
            self.inspections[camis][(day, kind)] = inspection
        else:
            for field, value in facts.items():
                if value is None or value == inspection[field]:
                    continue
                if inspection[field] is not None:
                    self.conflicts += 1
                    # Rows of one inspection should agree. If not, pick the
                    # same value whatever the row order.
                    value = max(value, inspection[field])
                inspection[field] = value
        violation = (
            sys.intern(clean(row.get("violation_code")).upper()),
            sys.intern(clean(row.get("violation_description"))),
        )
        if any(violation):
            self._wordings[violation] += 1
            flag = clean(row.get("critical_flag")).lower()
            if flag not in FLAG_FIELDS:
                self.unrecognised[f"critical flag {flag!r}"] += 1
            field = FLAG_FIELDS.get(flag, "unflagged")
            previous = inspection["violations"].get(violation)
            if previous != "critical":
                inspection["violations"][violation] = field

    def warn(self) -> None:
        for what, count in self.unrecognised.most_common(10):
            print(f"  WARNING: {count:,} rows with unrecognised {what}, stored as is")

    @property
    def inspection_count(self) -> int:
        return sum(len(items) for items in self.inspections.values())


# ---------------------------------------------------------------- archive


def pack_facts(item: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"result": item["result"]}
    for field in ("score", "grade", "gradeDate"):
        if item[field] is not None:
            out[field] = item[field]
    for field in VIOLATION_FIELDS:
        references = sorted(ref for ref, flag in item["violations"].items() if flag == field)
        if references:
            out[field] = references
    return out


def unpack_facts(data: Dict[str, Any], seen: str) -> Dict[str, Any]:
    return {
        "result": data["result"],
        "score": data.get("score"),
        "grade": data.get("grade"),
        "gradeDate": data.get("gradeDate"),
        "violations": {ref: field for field in VIOLATION_FIELDS for ref in data.get(field, [])},
        "seen": seen,
    }


def pack_inspection(key: Tuple[str, str], item: Dict[str, Any], parent_seen: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {"date": key[0], "type": key[1], **pack_facts(item)}
    if item["seen"] != parent_seen:
        out["lastSeen"] = item["seen"]
    if item.get("revisions"):
        out["revisions"] = [dict(pack_facts(r), lastSeen=r["seen"]) for r in item["revisions"]]
    return out


def unpack_inspection(data: Dict[str, Any], parent_seen: str) -> Tuple[Tuple[str, str], Dict[str, Any]]:
    item = unpack_facts(data, data.get("lastSeen", parent_seen))
    item["revisions"] = [unpack_facts(r, r["lastSeen"]) for r in data.get("revisions", [])]
    return (data["date"], data["type"]), item


def combine(stored: Dict[str, Any], fresh: Dict[str, Any]) -> Dict[str, Any]:
    """The most recently published version wins.

    Scores are often lowered at a hearing and the city overwrites the original.
    A version with another score or result is kept under "revisions".
    """
    versions = sorted(
        [fresh, stored, *stored.get("revisions", [])], key=lambda v: v["seen"], reverse=True
    )
    latest = versions[0]
    others: Dict[Any, Dict[str, Any]] = {}
    for version in versions[1:]:
        outcome = (version["score"], version["result"])
        if outcome != (latest["score"], latest["result"]):
            others.setdefault(outcome, version)
    return dict(latest, revisions=list(others.values()))


class Archive:
    """All restaurants, each held as its compact JSON line to save memory."""

    def __init__(self) -> None:
        self.lines: Dict[str, str] = {}
        self.codes = CodeBook()
        self.source_date = ""
        self.sources: List[Dict[str, Any]] = []

    @classmethod
    def load(cls, directory: Path) -> "Archive":
        archive = cls()
        manifest_path = directory / "manifest.json"
        if not manifest_path.exists():
            if list(directory.glob("*.jsonl.gz")):
                raise SystemExit("health-archive/manifest.json is missing; restore it from git")
            return archive
        manifest = json.loads(manifest_path.read_text("utf-8"))
        archive.source_date = manifest["sourceDate"]
        archive.sources = manifest["sources"]
        archive.codes = CodeBook(
            json.loads((directory / "violation-codes.json").read_text("utf-8"))
        )
        for name in manifest["files"]:
            with gzip.open(directory / name, "rt", encoding="utf-8") as handle:
                for line in handle:
                    archive.lines[json.loads(line)["camis"]] = line.rstrip("\n")
        if len(archive.lines) != manifest["restaurants"]:
            raise SystemExit("health-archive files do not match their manifest; restore from git")
        return archive

    def _unpack(self, line: str) -> Tuple[Dict[str, Any], Inspections, str]:
        data = json.loads(line)
        seen = data.get("lastSeen", self.source_date)
        info = {field: data.get(field) for field in INFO_FIELDS}
        info["borough"] = info["borough"] or UNKNOWN_BOROUGH
        return info, dict(unpack_inspection(i, seen) for i in data["inspections"]), seen

    def merge(self, snapshot: Snapshot) -> Dict[str, int]:
        """Add a snapshot of any age. Newer facts win; nothing is removed."""
        if not snapshot.date:
            raise ValueError("snapshot has no record date")
        new_source_date = max(self.source_date, snapshot.date)
        added = Counter()
        for camis in set(self.lines) | set(snapshot.info):
            if camis in self.lines:
                info, inspections, seen = self._unpack(self.lines[camis])
            else:
                info, inspections, seen = {}, {}, ""
                added["restaurants"] += 1
            fresh = snapshot.info.get(camis)
            if fresh:
                newer = snapshot.date >= seen
                first, second = (fresh, info) if newer else (info, fresh)
                info = {
                    field: first.get(field)
                    if first.get(field) not in (None, "", UNKNOWN_BOROUGH)
                    else second.get(field) or first.get(field)
                    for field in INFO_FIELDS
                }
                seen = max(seen, snapshot.date)
                for key, item in snapshot.inspections.get(camis, {}).items():
                    stored = inspections.get(key)
                    item = dict(item, seen=snapshot.date)
                    if stored is None:
                        added["inspections"] += 1
                        inspections[key] = item
                    else:
                        inspections[key] = combine(stored, item)
            self.lines[camis] = self._pack(camis, info, inspections, seen, new_source_date)
        self.source_date = new_source_date
        return dict(added)

    @staticmethod
    def _pack(
        camis: str, info: Dict[str, Any], inspections: Inspections, seen: str, source_date: str
    ) -> str:
        out: Dict[str, Any] = {"camis": camis}
        out.update({f: info[f] for f in INFO_FIELDS if info[f] not in (None, "")})
        if seen != source_date:
            out["lastSeen"] = seen
        out["inspections"] = [
            pack_inspection(key, inspections[key], seen)
            for key in sorted(inspections, reverse=True)
        ]
        return json.dumps(out, ensure_ascii=False, separators=(",", ":"))

    def restaurants(self) -> Iterator[Dict[str, Any]]:
        for camis in sorted(self.lines, key=int):
            yield json.loads(self.lines[camis])

    def write(self, directory: Path, checked: str) -> Dict[str, Any]:
        directory.mkdir(parents=True, exist_ok=True)
        groups: Dict[str, List[str]] = defaultdict(list)
        totals, types, results, years = Counter(), Counter(), Counter(), Counter()
        dates: List[str] = []
        for data in self.restaurants():
            groups[data.get("borough", UNKNOWN_BOROUGH)].append(self.lines[data["camis"]])
            totals["gone"] += "lastSeen" in data
            totals["neverInspected"] += not data["inspections"]
            for item in data["inspections"]:
                totals["inspections"] += 1
                totals["notInSource"] += "lastSeen" in data or "lastSeen" in item
                totals["revised"] += "revisions" in item
                totals["violations"] += sum(len(item.get(f, [])) for f in VIOLATION_FIELDS)
                types[item["type"]] += 1
                results[item["result"]] += 1
                years[item["date"][:4]] += 1
                dates.append(item["date"])

        files: Dict[str, Any] = {}
        for borough in (*BOROUGHS, UNKNOWN_BOROUGH):
            if not groups.get(borough):
                continue
            name = f"{borough.lower().replace(' ', '-')}.jsonl.gz"
            body = ("\n".join(groups[borough]) + "\n").encode("utf-8")
            write_gzip_if_changed(directory / name, body)
            files[name] = {
                "restaurants": len(groups[borough]),
                "bytes": (directory / name).stat().st_size,
            }
        write_if_changed(
            directory / "violation-codes.json",
            (json.dumps(self.codes.wordings, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
            .encode("utf-8"),
        )
        manifest = {
            "checkedAt": checked,
            "sourceDate": self.source_date,
            "restaurants": len(self.lines),
            "restaurantsNoLongerInSource": totals["gone"],
            "restaurantsNeverInspected": totals["neverInspected"],
            "inspections": totals["inspections"],
            "inspectionsNoLongerInSource": totals["notInSource"],
            "inspectionsRevised": totals["revised"],
            "violations": totals["violations"],
            "firstInspection": min(dates, default=None),
            "lastInspection": max(dates, default=None),
            "inspectionsByYear": dict(sorted(years.items())),
            "inspectionsByType": dict(sorted(types.items())),
            "inspectionsByResult": dict(sorted(results.items())),
            "files": files,
            "sources": self.sources,
        }
        (directory / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return manifest


def write_gzip_if_changed(path: Path, body: bytes) -> None:
    # Compare the contents, so another Python or zlib version does not rewrite
    # an unchanged file with different compression.
    if path.exists() and gzip.decompress(path.read_bytes()) == body:
        return
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", compresslevel=9, fileobj=buffer, mtime=0) as out:
        out.write(body)
    write_if_changed(path, buffer.getvalue())


def write_if_changed(path: Path, body: bytes) -> None:
    if path.exists() and path.read_bytes() == body:
        return
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(body)
    temporary.replace(path)


# --------------------------------------------------------------- download


def fetch(url: str, destination: Path, attempts: int = 6, stall_seconds: int = 120) -> None:
    """Stream a URL into a gzip file; the file only appears once complete."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".tmp")
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=stall_seconds) as response:
                with gzip.open(partial, "wb", 6) as output:
                    shutil.copyfileobj(response, output, 1 << 16)
            partial.replace(destination)
            return
        except Exception as error:  # network errors come in many classes
            if attempt == attempts - 1:
                raise
            wait = 5 * 2**attempt
            print(f"  {error}; retrying in {wait}s")
            time.sleep(wait)


def fetch_json(query: Dict[str, str]) -> Any:
    url = f"{API}.json?{urllib.parse.urlencode(query)}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.load(response)
        except Exception:
            if attempt == 4:
                raise
            time.sleep(3 * 2**attempt)


def source_counts() -> Dict[str, Any]:
    """The city's own totals, to check the download against."""
    row = fetch_json(
        {"$select": "count(*) as rows,count(distinct camis) as restaurants,max(record_date) as day"}
    )[0]
    inspections = fetch_json(
        {
            "$query": "select camis, inspection_date, inspection_type "
            "where inspection_date > '1900-01-02' "
            "group by camis, inspection_date, inspection_type "
            "|> select count(*) as n"
        }
    )[0]
    return {
        "rows": int(row["rows"]),
        "restaurants": int(row["restaurants"]),
        "inspections": int(inspections["n"]),
        "date": parse_date(row["day"]),
    }


def download_current(cache: Path, rows: int, date: str, workers: int) -> List[Path]:
    """Page through today's dataset. (The bulk CSV export was retired in 2026.)"""
    folder = cache / "current" / date
    pages = [folder / f"{offset:07d}.csv.gz" for offset in range(0, rows, PAGE_SIZE)]

    def load(path: Path) -> None:
        if path.exists():
            return
        query = {"$limit": PAGE_SIZE, "$offset": int(path.name[:7]), "$order": ":id"}
        fetch(f"{API}.csv?{urllib.parse.urlencode(query)}", path)
        print(f"  fetched {path.name}")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(load, pages))
    return pages


def snapshot_path(cache: Path, stamp: str, extension: str) -> Path:
    return cache / "wayback" / f"{stamp}.{extension}.gz"


def snapshot_url(stamp: str, extension: str, scheme: str, query: str) -> str:
    return (
        f"https://web.archive.org/web/{stamp}id_/{scheme}://data.cityofnewyork.us"
        f"/api/views/{DATASET}/rows.{extension}{query}"
    )


# ----------------------------------------------------------------- output


def site_history(archive: Archive, restaurants: List[Dict[str, Any]], generated: str) -> Dict[str, Any]:
    used, out = set(), {}
    for restaurant in restaurants:
        camis = str((restaurant.get("healthInspection") or {}).get("camis") or "")
        if camis not in archive.lines:
            continue
        inspections = []
        for item in json.loads(archive.lines[camis])["inspections"]:
            codes = sorted(ref for field in VIOLATION_FIELDS for ref in item.get(field, []))
            used.update(codes)
            inspections.append(
                {
                    "date": item["date"],
                    "type": item["type"],
                    "result": item["result"],
                    "score": item.get("score"),
                    "grade": item.get("grade"),
                    "critical": len(item.get("critical", [])),
                    "violations": len(codes),
                    "codes": codes,
                }
            )
        out[restaurant["slug"]] = {"camis": camis, "inspections": inspections}
    return {
        "generatedAt": generated,
        "sourceDate": archive.source_date,  # date of the newest city export used
        "source": {
            "name": "NYC Health Department restaurant inspections (NYC Open Data)",
            "url": f"https://data.cityofnewyork.us/d/{DATASET}",
        },
        "restaurants": dict(sorted(out.items())),
        "codes": {code: archive.codes.text(code) for code in sorted(used)},
    }


def write_site_history(path: Path, history: Dict[str, Any]) -> None:
    if path.exists():
        previous = json.loads(path.read_text("utf-8"))
        if {**previous, "generatedAt": ""} == {**history, "generatedAt": ""}:
            return  # nothing changed, so keep the old timestamp too
    path.write_text(
        json.dumps(history, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )


# ----------------------------------------------------------------- verify


def verify(archive: Archive, details: Path) -> Dict[str, Any]:
    """Compare every cached ABC Eats record with the archive."""
    report = Counter()
    problems: List[str] = []
    for path in sorted(details.glob("*.json")):
        data = json.loads(path.read_text("utf-8"))
        camis = path.stem
        abc = sorted(data.get("InspectionCollection") or [], key=lambda i: i["InspectionDate"])
        if camis not in archive.lines or not abc:
            report["skipped"] += 1
            continue
        report["restaurants"] += 1
        by_date = defaultdict(list)
        stored = json.loads(archive.lines[camis])
        for item in stored["inspections"]:
            by_date[item["date"]].append(item)
        latest = abc[-1]["InspectionDate"][:10]
        if stored["inspections"] and stored["inspections"][0]["date"] == latest:
            report["latest date equal"] += 1
        else:
            problems.append(f"{camis}: ABC latest {latest}, archive {stored['inspections'][:1]}")
        for item in abc:
            report["visits"] += 1
            same_day = by_date.get(item["InspectionDate"][:10], [])
            score = parse_score(item.get("TotalScore"))
            if not same_day:
                problems.append(f"{camis} {item['InspectionDate']}: not in archive")
            elif score not in [visit.get("score") for visit in same_day]:
                problems.append(
                    f"{camis} {item['InspectionDate']}: ABC score {item.get('TotalScore')}, "
                    f"archive {[visit.get('score') for visit in same_day]}"
                )
            else:
                report["visits with equal date and score"] += 1
        grade = (data.get("Entity") or {}).get("Grade")
        issued = [i["grade"] for i in stored["inspections"] if i.get("grade")]
        report["grade equal" if issued[:1] == [grade] else f"grade: ABC {grade}, archive {(issued or [None])[0]}"] += 1
        if stored["inspections"] and abc[0]["InspectionDate"][:10] > stored["inspections"][-1]["date"]:
            report["archive goes back further"] += 1
    return {"summary": dict(report), "problems": problems}


# ------------------------------------------------------------------- main


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--archive", type=Path, default=ROOT / "health-archive")
    parser.add_argument("--cache", type=Path, default=ROOT / "data/health-archive-cache")
    parser.add_argument("--restaurants", type=Path, default=ROOT / "public/data/restaurants.json")
    parser.add_argument("--site-output", type=Path, default=ROOT / "public/data/health-history.json")
    parser.add_argument("--details", type=Path, default=ROOT / "data/abc-eats-cache/details")
    parser.add_argument("--workers", type=int, default=3, help="parallel downloads (max 4)")
    parser.add_argument("--snapshots", action="store_true", help="also merge Wayback captures (slow)")
    parser.add_argument("--cached-snapshots-only", action="store_true", help="with --snapshots: do not download")
    parser.add_argument("--site-only", action="store_true", help="only rewrite health-history.json")
    parser.add_argument("--verify", action="store_true", help="only compare with ABC Eats details")
    args = parser.parse_args()
    workers = max(1, min(4, args.workers))
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    archive = Archive.load(args.archive)
    if args.verify:
        print(json.dumps(verify(archive, args.details), indent=2, ensure_ascii=False))
        return

    if not args.site_only:
        counts = source_counts()
        print(f"City dataset {counts['date']}: {counts['rows']:,} rows")
        previous = next((s for s in archive.sources if s["kind"] == "open-data"), None)
        if previous and counts["rows"] < 0.7 * previous["rows"]:
            raise SystemExit(
                f"The city dataset shrank from {previous['rows']:,} to {counts['rows']:,} rows; "
                "not merging. Check the source first."
            )
        pages = download_current(args.cache, counts["rows"], counts["date"], workers)
        current = Snapshot((row for page in pages for row in read_source(page)), archive.codes)
        found = {
            "rows": current.rows,
            "restaurants": len(current.info),
            "inspections": current.inspection_count,
            "date": current.date,
        }
        if found != counts:
            shutil.rmtree(args.cache / "current" / counts["date"])
            raise SystemExit(f"Download {found} does not match the city's totals {counts}; run again.")
        print(f"  download matches the city's totals; {current.conflicts} conflicting rows")
        current.warn()
        print(f"  added {archive.merge(current)}")
        archive.sources = [s for s in archive.sources if s["kind"] != "open-data"]
        archive.sources.insert(0, {"kind": "open-data", "url": f"{API}.json", **found})

        if args.snapshots:
            wanted = list(reversed(SNAPSHOTS))  # newest first: current wordings get number 1
            if not args.cached_snapshots_only:
                with ThreadPoolExecutor(max_workers=min(3, workers)) as pool:
                    list(
                        pool.map(
                            lambda s: snapshot_path(args.cache, s[0], s[1]).exists()
                            or fetch(snapshot_url(*s), snapshot_path(args.cache, s[0], s[1])),
                            wanted,
                        )
                    )
            for stamp, extension, scheme, query in wanted:
                url = snapshot_url(stamp, extension, scheme, query)
                path = snapshot_path(args.cache, stamp, extension)
                if not path.exists() or any(s["url"] == url for s in archive.sources):
                    continue
                old = Snapshot(read_source(path), archive.codes)
                added = archive.merge(old)
                print(f"  {stamp} ({old.date}): {old.rows:,} rows, added {added}")
                old.warn()
                archive.sources.append(
                    {
                        "kind": "wayback",
                        "url": url,
                        "rows": old.rows,
                        "restaurants": len(old.info),
                        "inspections": old.inspection_count,
                        "date": old.date,
                    }
                )
            archive.sources[1:] = sorted(
                archive.sources[1:], key=lambda s: (s["date"], s["url"]), reverse=True
            )
        manifest = archive.write(args.archive, now)
        print(
            f"Archive: {manifest['restaurants']:,} restaurants, {manifest['inspections']:,} "
            f"inspections, {manifest['firstInspection']} to {manifest['lastInspection']}"
        )

    restaurants = json.loads(args.restaurants.read_text("utf-8"))["restaurants"]
    history = site_history(archive, restaurants, now)
    write_site_history(args.site_output, history)
    lengths = [len(r["inspections"]) for r in history["restaurants"].values()]
    print(
        f"Site: {len(lengths)} restaurants, median {statistics.median(lengths or [0])} inspections, "
        f"{args.site_output.stat().st_size / 1024:.0f} KiB"
    )


if __name__ == "__main__":
    main()
