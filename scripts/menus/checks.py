"""Independent checks of a parsed menu against the page and the listing."""
import re

from . import words as vocab
from .layout import Segment
from .parse import SAFE_CODES, SUPPLEMENTS, soften_caps

NOT_FOOD = re.compile(r"google maps|\bdrive \d+(?:\.\d+)? miles|\bmerge onto\b|turn (?:left|right) onto|invoice|\bto[- ]?do list|shopping list|prep list", re.I)


def not_a_menu(text):
    return len(NOT_FOOD.findall(text)) >= 2


def tokens(text):
    return re.findall(r"[^\W\d_]{3,}", vocab.fold(text))


def review(menus, pages, ocr_pages, from_ocr, listed, page_count, name=""):
    problems = []
    lines = [s for page in pages for s in page if isinstance(s, Segment)]
    text = "\n".join(s.text for s in lines)
    if not_a_menu(text):
        return ["this file is not a menu"]
    if page_count > len(pages):
        problems.append("the PDF has more pages than were read")
    if not menus:
        return problems
    published = []
    for menu in menus:
        for section in menu["sections"]:
            published.append(section["title"])
            published.append(section["instruction"] or "")
            for item in section["items"]:
                published += [item["name"], item["description"] or ""]
        published += menu["notes"]
    solid = vocab.squash(" ".join(published))
    glued = [w for text in published for w in re.findall(r"[^\W\d_]{20,}", text)]
    if glued:
        problems.append("words run together: " + glued[0][:40])
    # Every dish word on the page must be in the output, or in a known kind of
    # line that is left out on purpose (titles, dates, addresses, fine print).
    lost = []
    for line in lines:
        if vocab.squash(line.text) in solid:
            continue
        words = [w for w in tokens(re.sub(r"gluten[- ]free|dairy[- ]free", " ", line.text, flags=re.I)) if w not in SAFE_CODES]
        missing = [w for w in words if vocab.squash(w) not in solid]
        if len(missing) >= 2 and len(missing) >= 0.4 * len(words):
            lost.append(line)
    first_y = {}
    for line in lines:
        if vocab.heading(line.text) == "strong":
            first_y.setdefault(line.page, line.y)
    dishes = {}
    for line in lines:
        dishes.setdefault(line.page, []).append(vocab.squash(line.text) in solid)
    names = {vocab.squash(i["name"]) for m in menus for s in m["sections"] for i in s["items"]}
    faces = {l.words[0].style for l in lines if any(len(n) > 5 and vocab.squash(l.text).startswith(n) for n in names)}
    for line in lost:
        if line.words[0].style in faces and line.y > first_y.get(line.page, 0) and (len(line.text) < 60 or ":" in line.text) and not vocab.WEEK.search(re.sub(r"(?<=\w )per (?:person|guest)\W*$", "", line.text)) and not vocab.legal(line.text) and not vocab.CONTACT.search(line.text) and not vocab.DATES.search(line.text) and not (vocab.meals(line.text) and (len(line.text.split()) < 3 or re.search(r"\d|\bmenu\b|\bserved\b|day", line.text, re.I))) and not vocab.DRINK.search(line.text) and not (vocab.instruction(line.text) and ":" not in line.text):
            problems.append("text left out: " + line.text[:60])
            continue
        if vocab.squash(line.text) in vocab.squash(name + " menu") and name:
            continue
        if len(name) > 4 and vocab.squash(name) in vocab.squash(line.text) and len(line.text.split()) < len(name.split()) + 4:
            continue
        if vocab.DRINK.search(line.text):
            if len(menus) == 1 and re.search(r"\d", line.text) and vocab.squash(line.text) not in solid:
                menus[0]["notes"].append(soften_caps(line.text))
            continue
        if sum(dishes[line.page]) < 3:
            continue  # a cover page
        if line.y < first_y.get(line.page, -1) or vocab.legal(line.text) or vocab.CONTACT.search(line.text) or vocab.DATES.search(line.text) or vocab.WEEK.search(line.text) or vocab.LEGEND.search(line.text) or vocab.meals(line.text) or vocab.instruction(line.text):
            continue
        if line.size < 0.93 * sorted(l.size for l in lines)[len(lines) // 2]:
            continue
        problems.append("text left out: " + line.text[:60])
    # Every printed supplement must be somewhere in the output.
    if len(menus) == 1:
        kept = [float(i["supplement"]) for m in menus for s in m["sections"] for i in s["items"] if i["supplement"] is not None]
        kept += [float(n) for p in published for n in re.findall(r"\d+(?:\.\d+)?", p)]
        for line in lines:
            if line.y < first_y.get(line.page, 0) and "+" not in line.text or vocab.DRINK.search(line.text) or re.search(r"pairing", line.text, re.I) or vocab.legal(line.text) or vocab.CONTACT.search(line.text):
                continue
            for start, end in find_amounts(line.text):
                amount = float(re.search(r"\d+(?:\.\d+)?", line.text[start:end]).group(0))
                if amount in kept:
                    kept.remove(amount)
                elif amount not in (30, 45, 60):
                    problems.append("supplement not kept: " + line.text[:60])
    offered = {p for prices in listed.values() for p in prices}
    if offered and any(m["price"] in (30, 45, 60) for m in menus) and not any(m["price"] in offered for m in menus if m["price"]) and any(m["price"] and not m["priceNote"] for m in menus):
        problems.append("printed price does not match the listing")
    # A supplement the picture shows but the file's text does not.
    printed = re.findall(r"\d+", text)
    extra = r"\+\s?\$?\s?([1-9]\d?)\b|\$\s?([1-9]\d?)\s*(?:supp|extra|add)"
    pictured = sum(len(re.findall(extra, l["text"], re.I)) for page, used in zip(ocr_pages, from_ocr) if page and not used for l in page["lines"])
    for page, used in zip(ocr_pages, from_ocr):
        for line in (page["lines"] if page and not used and pictured > len(re.findall(extra, text, re.I)) else []):
            for amount in re.findall(extra, line["text"], re.I):
                if line["confidence"] > 0.4 and "".join(amount) not in printed:
                    problems.append("supplement seen only in the picture: " + line["text"][:60])
    # Compare dish names with an independent reading of the picture.
    seen = vocab.squash(" ".join(l["text"] for page in ocr_pages if page for l in page["lines"]))
    if seen and not all(from_ocr):
        words = [w for m in menus for s in m["sections"] for i in s["items"] for w in tokens(i["name"])]
        found = sum(vocab.squash(w) in seen for w in words)
        if words and found < 0.7 * len(words):
            problems.append(f"only {found} of {len(words)} dish-name words were also seen by OCR")
    if any(from_ocr):
        weak = [l for page, used in zip(ocr_pages, from_ocr) if used and page for l in page["lines"] if l["confidence"] < 0.45 and len(l["text"]) > 6]
        if len(weak) > 3:
            problems.append("OCR was unsure of several lines")
    return problems


def find_amounts(text):
    spans = []
    for pattern in SUPPLEMENTS:
        for match in pattern.finditer(text):
            if not re.search(r"[$+]|[a-z]", match.group(0), re.I):
                continue
            if not any(match.start() < b and match.end() > a for a, b in spans):
                spans.append(match.span())
    return spans
