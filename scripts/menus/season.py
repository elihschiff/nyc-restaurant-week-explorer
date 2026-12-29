"""Work out which Restaurant Week a menu was written for."""
import re

LABELS = (
    re.compile(r"\b(?P<half>winter|summer)\b[^.\d]{0,40}(?P<year>20[2-3]\d|[’'‘]\d\d)\b", re.I),
    re.compile(r"\b(?P<year>20[2-3]\d)\b[^.\d]{0,25}\b(?P<half>winter|summer)\b", re.I),
)
# Dates count only with a year or a full range, so "since January 2027" elsewhere is not enough.
MONTHS = {"jan": "Winter", "feb": "Winter", "jul": "Summer", "aug": "Summer"}
DATED = re.compile(r"\b(jan|feb|jul|aug)[a-z]*\.?\s*\d{1,2}(?:st|nd|rd|th)?\b[^.]{0,45}?\b(20[2-3]\d)\b", re.I)


def find(text):
    """Return the newest season named in the text, such as "Winter 2027", or None."""
    text = re.sub(r"\s+", " ", text)
    found = set()
    for pattern in LABELS:
        for match in pattern.finditer(text):
            year = int(re.sub(r"\D", "", match["year"])[-2:]) + 2000
            found.add((year, match["half"].title()))
    for match in DATED.finditer(text):
        found.add((int(match[2]), MONTHS[match[1].lower()]))
    if not found:
        return None
    year, half = max(found, key=lambda item: (item[0], item[1] == "Summer"))
    return f"{half} {year}"
