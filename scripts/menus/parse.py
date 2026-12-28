"""Turn lines in reading order into menus, sections and dishes.

Anything the rules cannot place with confidence is reported in `problems`;
one problem is enough to publish the menu as "rough" (clean text plus the PDF).
"""
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from statistics import median

from . import words as vocab
from .layout import Mark, Segment, mend_split_words, tidy

SMALL = {"a", "an", "and", "or", "of", "the", "with", "in", "on", "for", "to", "de", "di", "da", "del", "della", "dei", "al", "alla", "allo", "ai", "e", "y", "con", "la", "le", "les", "du", "des", "et", "au", "aux", "à", "en", "el", "los", "las", "von", "w/", "by", "from", "oz", "oz.", "pc", "pcs", "pc.", "pcs.", "n", "alle", "ao", "per", "lb"}
KEEP_CAPS = {"NY", "NYC", "BLT", "BBQ", "A5", "XO", "USDA", "PEI", "EVOO", "BYO", "XL", "XXL", "OG", "TV", "USA", "U.S.", "N.Y.", "LTD", "PB&J", "PB", "MB", "IPA", "XLB", "II", "III", "IV", "NV", "UFO", "KFC", "JFC", "DOP", "IGP", "D.O.P.", "VSOP", "DIY", "AAA", "LI", "NZ", "UK", "R&D", "B&B"}
TAG_CODES = {"v", "vg", "vgn", "ve", "veg", "vn", "gf", "gfo", "gfa", "df", "dfo", "n", "nf", "sf", "agf", "vo", "vgo", "k", "p", "g", "d", "s", "m", "c", "h", "vgo", "nut", "vegan", "vegetarian", "gluten free", "gluten-free", "dairy free", "dairy-free", "vv", "pb", "avg", "ag", "gfn", "gfm", "f", "sh", "t", "e", "r", "w", "l"}
SAFE_CODES = {"v", "vg", "vgn", "ve", "vn", "gf", "gfo", "df", "nf", "agf", "vo", "vgo", "vegan", "vegetarian", "gluten free", "gluten-free", "dairy free", "dairy-free", "vv", "pb", "veg"}


# ---------------------------------------------------------------- text style

def is_caps(text):
    letters = [c for c in text if c.isalpha() and c.lower() != c.upper()]
    return len(letters) >= 3 and sum(c.isupper() for c in letters) >= 0.9 * len(letters)


def fix_word(word, first):
    bare = word.strip("()[],.;:!?*\"“”'’‘+")
    if bare.upper() in KEEP_CAPS and bare.isupper():
        return word
    if "-" in word.strip("-") and any(part in KEEP_CAPS for part in word.split("-")):
        return "-".join(fix_word(part, first) for part in word.split("-"))
    lower = word.lower()
    if not first and lower.strip("(),.;:") in SMALL:
        return lower
    if re.fullmatch(r"[^\w]*\d+(?:oz|pc|pcs|lb|g|ml|st|nd|rd|th|hr|hrs)\W*", lower):
        return lower

    def cap(match):
        return match.group(0)[0].upper() + match.group(0)[1:]

    out = re.sub(r"[^\W\d_]+(?:['’`´][^\W\d_]+)*", cap, lower)
    # L'Oignon, D'Anjou, O'Brien; but Chef's, Don't.
    return re.sub(r"\b([DLO])(['’])([^\W\d_])(?=[^\W\d_]{2})", lambda m: m.group(1) + m.group(2) + m.group(3).upper(), out)


def soften_caps(text):
    """STEAK FRITES -> Steak Frites. Mixed-case text is left as printed."""
    if not is_caps(text):
        # Only soften long shouted runs inside otherwise mixed text.
        return text
    words = text.split(" ")
    return " ".join(fix_word(w, i == 0 or words[i - 1][-1:] in ":–—-/|") for i, w in enumerate(words))


def clean_piece(text):
    text = tidy(text)
    text = re.sub(r"\.{4,}|_{3,}|(?:\. ){3,}\.?", " ", text)
    text = re.sub(r"^(?:[-–—•·*▪◦●|:~,;/➢►✦◆♦»>]+\s*)+", "", text)
    text = re.sub(r"\s*(?:[-–—•·▪◦●|:~,;/✦◆♦«<]+\s*)+$", "", text)
    return tidy(text)


# ------------------------------------------------------ supplements and tags

AMOUNT = r"(\d{1,3}(?:\.\d{1,2})?)"
SUPP_WORD = r"(?:supplement(?:al|ary)?|suppl?\b\.?|sup\b\.?|add-?on(?: option)?|additional(?: charge| cost| fee)?|extra(?: charge)?|up[- ]?charge|surcharge|upgrade|suplemento|supplemento|supplément|prix[- ]?fixe)"
TAIL = r"(?:\s*(?:per person|per guest|p\.?p\.?|each|/\s?person|usd|dollars))?"
SUPPLEMENTS = [
    re.compile(rf"[(\[{{]\s*(?:an?\s+)?(?:{SUPP_WORD}|add|plus|for)?\s*:?\s*(?:of\s+)?[+*]*\s*\$?\s*\+?\s*{AMOUNT}\s*\$?\+?\s*(?:{SUPP_WORD}\s*)*{TAIL}\s*(?:{SUPP_WORD})?\s*[)\]}}]", re.I),
    re.compile(rf"(?:\bsupp?\w*\.?\s*)?\+\s*\$?\s*{AMOUNT}\b\s*\$?(?!\s*(?:oz|pc|pieces|ml|%|years?|day|hour|g\b))\s*(?:{SUPP_WORD})?{TAIL}(?:\s*{SUPP_WORD})?", re.I),
    re.compile(rf"\$\s*{AMOUNT}\s*\+?\s*(?:{SUPP_WORD}){TAIL}", re.I),
    re.compile(rf"\$\s*{AMOUNT}\s*\(\s*{SUPP_WORD}\s*\)", re.I),
    re.compile(rf"\b{AMOUNT}\s*\$?\s*(?:{SUPP_WORD})", re.I),
    re.compile(rf"(?<=[a-z]\s)\$?{AMOUNT}\s?pp\.?$", re.I),
    re.compile(rf"\b{SUPP_WORD}\s*(?:of\s*|for\s*|:\s*|[-–—]\s*)?\+?\s*\$?\s*{AMOUNT}(?:\s*\$)?{TAIL}", re.I),
    re.compile(rf"\b(?:add|plus)\s*\+?\s*\$\s*{AMOUNT}{TAIL}(?=\W*$)", re.I),
    re.compile(rf"\$\s*{AMOUNT}\s*\+(?!\d)", re.I),
]
ADD_ON = re.compile(r"\b(?:add|with|w/|extra|additional|sub(?:stitute)?|for|make it|upgrade|choice|or|and|plus|side)\b[^.;()]*$", re.I)
BARE_PRICE = re.compile(rf"(?:^|\s)[(\[]?\$?\s?({AMOUNT[1:-1]})\.?[)\]]?$")


def take_supplement(text):
    """Return (text without its supplement, amount, uncertain).

    A price for an optional extra ("add shrimp +$8", "(Duck +$9)") is not the
    dish's own supplement, so it stays in the text.
    """
    found = []
    for pattern in SUPPLEMENTS:
        for match in pattern.finditer(text):
            if re.fullmatch(r"\W*\d+\W*", match.group(0)) and not re.search(r"[$+]", match.group(0)):
                continue  # "(2)" counts pieces
            if not any(match.start() < end and match.end() > start for start, end, _ in found):
                found.append((match.start(), match.end(), float(match.group(1))))
    if not found:
        return text, None, False
    found.sort()
    kept = []
    for start, end, amount in found:
        before = text[:start]
        opened = before.rfind("(") > before.rfind(")")
        clause = re.split(r"[.;(|•]", before)[-1]
        inside = opened and not text[start] in "([" and re.search(r"\w", clause)
        extra = re.search(r"(?:^|[^\w])(?:add|with your choice|make it|upgrade to|substitute|sub|addition of|option(?:al)?)\b\s*[\w ,&'’-]*$", clause, re.I)
        after = text[end:].strip(" .,)*")
        if inside or extra or re.match(r"(?:for|to add|add|with|per)\b", after, re.I):
            continue
        kept.append((start, end, amount))
    if len(kept) != 1:
        return text, None, len(kept) > 1
    start, end, amount = kept[0]
    rest = tidy(text[:start] + " " + text[end:])
    rest = re.sub(r"\(\s*\)|\[\s*\]", "", rest)
    return clean_piece(rest), int(amount) if amount == int(amount) else amount, False


def only_tags(text):
    """True for a run such as "GF" or "V, GF" standing on its own."""
    parts = [p for p in re.split(r"[\s,/|&•·()]+", text) if p]
    return bool(parts) and all(p.lower() in TAG_CODES for p in parts) and any(p.lower() in SAFE_CODES for p in parts)


def take_tags(text, codes):
    """Pull trailing dietary codes such as "(V, GF)" off a line."""
    tags = []
    starred = re.search(r"\*\s?([a-z]{1,3})$", text.strip())
    if starred and starred.group(1) in codes and (len(starred.group(1)) > 1 or starred.group(1) in codes.singles):
        tags = [starred.group(1).upper()]  # "Meatballs* s"
        text = text.strip()[: starred.start()]
    text = re.sub(r"\s+,", ",", text)
    text = re.sub(r"(?:\s+[+◊¤✿†‡§#^~°])+\s*$", "", text)
    text = re.sub(r"\s[lI]\s+(?=(?:GF|V|VG|DF|N)(?:\W|$))", " | ", text)  # a bar set as the letter l
    opening = re.match(r"\s*\(\s*([^()]{1,14})\s*\)\s*(?=\w)", text)
    if opening and only_tags(opening.group(1)):
        tags = [p.upper() for p in re.split(r"[\s,/|•·]+", opening.group(1)) if p]
        text = text[opening.end():]
    opening = re.match(r"\s*((?:VG|GF|DF|NF|SF|VE|VGN|V|N)(?:[ ,/|]+(?:VG|GF|DF|NF|SF|VE|VGN|V|N))*)[ ,|]+(?=\w)", text)
    if opening:
        tags += re.split(r"[ ,/|]+", opening.group(1))
        text = text[opening.end():]
    opening = re.match(r"\s*([a-z]{1,3})\s+(?=\w)", text)
    if opening and opening.group(1) in codes and (len(opening.group(1)) > 1 or opening.group(1) in codes.singles):
        tags.append(opening.group(1).upper())
        text = text[opening.end():]
    listed = re.search(r"\s((?:[A-Za-z]{1,3})(?:\s*[,/|•·]\s*[A-Za-z]{1,3})+)\s*$", text)
    if listed and only_tags(listed.group(1)) and (listed.group(1).isupper() or listed.group(1).islower()):
        tags += [p.upper() for p in re.split(r"[\s,/|•·]+", listed.group(1)) if p]
        text = text[: listed.start()]
    group = re.compile(r"\s*[(\[]\s*([^()\[\]]{1,28})\s*[)\]]\s*$")
    split = lambda body: [t.strip().lower().strip(".*") for t in re.split(r"\s*[,/|&+•·]\s*|\s+(?=\w{1,3}\b)", body) if t.strip(" .*")]
    while True:
        match = group.search(text)
        if match:
            parts = split(match.group(1))
            whole = match.group(1).strip().lower()
            if whole in codes:
                parts = [whole]
            if parts and all(p in codes or tags and re.fullmatch(r"[a-z]{2,3}", p) for p in parts):
                tags = [p.upper() if len(p) <= 3 else p.capitalize() for p in parts] + tags
                text = text[: match.start()]
                continue
        match = re.search(r"(?:^|[\s,–-])((?:[A-Za-z]{1,3})(?:\s*[,/|&•·]\s*[A-Za-z]{1,3}|\s+[A-Za-z]{1,3})*)\s*$", text)
        if match and match.start() > 0:
            pieces = re.split(r"[\s,/|&•·]+", match.group(1))
            taken = []
            while pieces and pieces[-1].lower() in codes and (pieces[-1].isupper() or pieces[-1].islower() and pieces[-1] in codes) and (len(pieces[-1]) > 1 or pieces[-1].lower() in codes.singles):
                taken.insert(0, pieces.pop())
            if taken and not (len(taken) == 1 and len(taken[0]) == 1 and taken[0].lower() not in codes.singles):
                stem = text
                for piece in reversed(taken):
                    stem = re.sub(rf"[\s,/|&•·–-]*{re.escape(piece)}\s*$", "", stem)
                if stem.strip():
                    tags = [p.upper() for p in taken] + tags
                    text = stem
                    continue
        return text.rstrip(), tags


class Codes(set):
    """Dietary codes a menu may use; single letters need a printed legend."""
    singles = frozenset()


def codes_for(lines):
    codes = Codes(SAFE_CODES)
    singles = set()
    joined = " \n ".join(lines)
    for code, meaning in re.findall(r"(?:^|[\s(|•*,/·])\(?([A-Za-z]{1,3})\)?\s*[=:–—-]\s*(vegetarian|vegan|gluten|dairy|contains?|nuts?|tree|peanut|pescatarian|available|shellfish|kosher|spicy|can be|lactose|sesame|mushroom|soy|egg)", joined, re.I):
        codes.add(code.lower())
        if len(code) == 1:
            singles.add(code.lower())
    for line in lines:  # "vg Vegetarian • v Vegan • n Contains Nuts"
        pairs = re.findall(r"(?:^|[•·|,/]\s*)([a-z]{1,3}|[A-Z]{1,3})\s+(?:vegetarian|vegan|gluten|dairy|contains?|nuts?|available|shellfish|spicy|can be)\b", line, re.I)
        if len(pairs) >= 2 or pairs and re.search(r"can be made", line, re.I):
            codes.update(p.lower() for p in pairs)
            singles.update(p.lower() for p in pairs if len(p) == 1)
    if re.search(r"\(\s*v\s*\)", joined, re.I) or re.search(r"\bgf\b", joined, re.I):
        singles.add("v")
    codes.singles = frozenset(singles)
    return codes


# -------------------------------------------------------------- line features

def leading_caps(text):
    """True when a line opens with a capitalised dish name: "BEET SALAD goat cheese"."""
    first = re.findall(r"[^\W\d_]{2,}", vocab.latin_only(text))
    return bool(first) and first[0].isupper() and (is_caps(" ".join(first[:2])) or len(first) > 2 and is_caps(" ".join(first[:3])) or len(first[0]) >= 4)


class Line:
    def __init__(self, segment, style_of):
        self.segment = segment
        self.text = segment.text
        self.page, self.flow = segment.page, segment.flow
        self.x0, self.x1, self.y, self.size = segment.x0, segment.x1, segment.y, segment.size
        self.runs = []
        for word in segment.words:
            style = style_of(word)
            if self.runs and (self.runs[-1][0] == style or not re.search(r"\w", word.text)):
                self.runs[-1][1].append(word.text)
            else:
                self.runs.append([style, [word.text]])
        if len(self.runs) > 1 and not re.search(r"\w", "".join(self.runs[0][1])):
            self.runs[1][1] = self.runs[0][1] + self.runs[1][1]
            self.runs.pop(0)
        if len(self.runs) > 1 and re.fullmatch(r"\W*\w{1,3}\W*", "".join(self.runs[0][1])) and only_tags(" ".join(self.runs[0][1])):
            self.absorb()  # "(v)" in another colour before the name
        self.style = self.runs[0][0]
        self.scanned = segment.words[0].style[0] == "ocr"
        self.caps = is_caps(" ".join(self.runs[0][1])) or leading_caps(self.text)

    @property
    def main_style(self):
        return self.style

    def absorb(self):
        self.runs[1][1] = self.runs[0][1] + self.runs[1][1]
        self.runs.pop(0)
        self.style = self.runs[0][0]

    def label(self):
        """Words of a margin label ("desserts   CHOCOLATE") at the line start."""
        if len(self.runs) < 2 or vocab.heading(self.text) or vocab.heading(" ".join(self.runs[0][1])) != "strong":
            return 0
        rest = " ".join(w for _, run in self.runs[1:] for w in run)
        count = len(self.runs[0][1])
        words = self.segment.words
        wide = words[count].x0 - words[count - 1].x1 > (0.25 if re.match(r"[A-Z0-9“\"']", rest) and words[0].style[2] != words[count].style[2] else 0.9) * self.size
        return count if wide and re.search(r"[^\W\d]{3}", rest) and not vocab.instruction(rest) else 0

    def __repr__(self):
        return f"Line({self.text!r})"


class Styles:
    """Cluster fonts, sizes and colours that a reader sees as one style."""

    def __init__(self):
        self.known = []

    def __call__(self, word):
        font, size, colour, bold = word.style
        for index, (f, s, c, b) in enumerate(self.known):
            if f == font and b == bold and abs(s - size) <= (0.09 if font == "ocr" else 0.045) * s and self.near(c, colour, 150 if font == "ocr" else 40):
                return index
        self.known.append((font, size, colour, bold))
        return len(self.known) - 1

    @staticmethod
    def near(a, b, limit):
        return sum(abs(((a >> shift) & 255) - ((b >> shift) & 255)) for shift in (0, 8, 16)) <= limit

    def merge_small_caps(self, segments):
        """Treat "S" + "OUP" drawn at two sizes as one style within a word."""
        for segment in segments:
            words = segment.words
            for a, b in zip(words, words[1:]):
                if a.style[0] == b.style[0] and a.style[0] != "ocr" and a.style[2:] == b.style[2:] and b.text.isupper() and a.text[:1].isupper() and (a.text.isupper() or len(a.text) == 1) and 0.62 < b.size / a.size < 0.88:
                    b.style = a.style


# --------------------------------------------------------------- menu builder

class Section:
    def __init__(self, title, line=None):
        self.title, self.line = title, line
        self.instruction, self.lines, self.explicit = None, [], line is not None
        self.breaks = set()  # indexes in lines that follow an "or" or rule
        self.late_choice = False


class Menu:
    def __init__(self):
        self.header, self.sections, self.notes, self.problems = [], [], [], []
        self.meals, self.prices, self.price_notes = [], [], []

    @property
    def filled(self):
        return any(s.lines for s in self.sections)


RW_PRICES = {30, 45, 60}


def header_prices(text):
    if re.search(r"pairing|wine|cocktail|supplement|\badd\b|extra", text, re.I):
        return []
    found = [float(a or b or c) for a, b, c in re.findall(r"\$\s?(\d{2,3}(?:\.\d\d)?)|\b(\d{2,3})\s?(?:\$|dollars?|per person|pp\b|p/p|usd|/\s?person|[- ]dollar)|(?:^|\|\s?|[-–—:•]\s?|dinner |lunch |brunch |menu |fixe |^\W*)(\d{2})(?=\W*$)", text, re.I)]
    return [int(p) for p in found if p == int(p) and 15 <= p <= 200]


def find_prices(text):
    return re.findall(r"(?<![\d.])\d{1,2}(?:\.\d\d)?(?![\d.]|\s?(?:oz|pc|g\b))", text)


def split_menus(stream, heading_styles, styles):
    """Group the reading-order stream into menus and raw sections."""
    menus, menu, section = [Menu()], None, None
    menu = menus[0]
    page = None
    saved = {}
    dropped = []
    pending_rule = False
    previous = None

    def start_menu():
        nonlocal menu, section
        if menu.filled or menu.sections:
            menu = Menu()
            menus.append(menu)
        section = None

    for position, item in enumerate(stream):
        if isinstance(item, Mark):
            if item.index == 0:
                saved[item.group] = (menu, section, len(section.lines) if section else 0, len(menu.sections))
            elif item.index is not None and item.group in saved:
                old_menu, old_section, count, sections = saved[item.group]
                if old_menu is menu and len(menu.sections) == sections and old_section is section:
                    pass
                section_after = section
                if section_after is not old_section or old_menu is not menu:
                    menu.column_open = (old_menu, old_section, count)
                previous = None
            pending_rule = False
            continue
        line = item
        text = line.text
        if line.page != page:
            if page is not None:
                menu.page_turn = True
                if not menu.filled:
                    menu.meals, menu.prices = [], [] if not menu.sections else menu.prices
            page = line.page
            previous = None
            if menu.filled:
                menu.column_open = "page"
        if re.fullmatch(r"\W*(?:nyc|new york)\W*", text, re.I):
            continue  # part of a badge or picture
        if vocab.separator(text):
            pending_rule = True
            if section is None and getattr(menu, "loose", None):
                menu.loose_breaks.add(len(menu.loose))
            if section is not None and section.lines:
                section.breaks.add(len(section.lines))
            continue
        styled = line.main_style in heading_styles
        following = stream[position + 1] if position + 1 < len(stream) else None
        kind = vocab.heading(text)
        found_meals = vocab.meals(text)
        words = len(re.findall(r"\w+", vocab.latin_only(text)))
        if kind == "strong" and heading_styles and not styled and menu.sections and words > 2 and re.search(r"\d|\bfrom\b|\bwith\b", vocab.heading_core(text)) and not re.search(r"course", text, re.I):
            kind = None
        if not kind and styled and text.rstrip().endswith(":") and words <= 4 and menu.filled:
            kind = "strong"
        if not kind and isinstance(following, Line) and vocab.instruction(following.text) and menu.filled and section is not None and section.lines and words <= 4 and 0 < following.y - line.y < 2.5 * line.size and (styled or line.style not in {l.style for s in menu.sections for l in s.lines}):
            kind = "strong"
        if not kind and styled and not menu.sections and heading_styles.exclusive(line) and words <= 4 and not re.search(r"\d", text) and not found_meals and not vocab.WEEK.search(text) and not vocab.CONTACT.search(text) and isinstance(following, Line) and following.style != line.style and not vocab.heading(following.text) and not vocab.meals(following.text) and not vocab.WEEK.search(following.text) and not vocab.DATES.search(following.text) and not header_prices(following.text) and 0 < following.y - line.y < 4 * line.size:
            kind = "strong"
        if kind == "weak" and styled and not heading_styles.exclusive(line) and not (isinstance(following, Line) and vocab.instruction(following.text)) and any(l.style == line.style and is_caps(l.text) == is_caps(text) for s in menu.sections for l in s.lines):
            styled = False  # "Cheese Pizza" among dishes set just like the headings
        plain = section is not None and len(section.lines) >= 2 and all(l.style == line.style for l in section.lines) and line.size < 0.9 * section.line.size
        if kind == "strong" and plain and words > 2 and not styled_apart(line, menu):
            kind = None  # "Soup and Salad Appetizer" among the dishes
        if kind == "weak" and vocab.DRINK.search(text) and menu.sections and words <= 6:
            styled = True
        # Meal and price titles -------------------------------------------------
        if found_meals and header_prices(text) and menu.filled and not menu.prices and found_meals == menu.meals and words <= 8:
            menu.prices += header_prices(text)  # "Lunch $30 per person" under the last dish
            continue
        titled = bool(found_meals) and words <= 16 and not re.search(r"\bavailable\b|\bserved (?:from|until|daily|with)\b|not (?:valid|available)|add ", text, re.I)
        if titled and kind == "strong" and vocab.rank(vocab.heading_core(text)):
            titled = False  # "Dinner Entrees"
        if titled and section is not None and section.lines and words > len(found_meals) and line.style in {l.style for l in section.lines} and not header_prices(text) and not vocab.WEEK.search(text) and not re.search(r"\bmenu\b", text, re.I):
            titled = False  # "Teriyaki Lunch Special" is a dish
        only_dates = found_meals and vocab.DATES.search(text) and not header_prices(text) and not vocab.WEEK.search(text) and words > 4
        if titled and not only_dates:
            looks_title = header_prices(text) or vocab.WEEK.search(text) or words <= 3 or re.search(r"\bmenu\b", text, re.I)
            if looks_title:
                if menu.filled:
                    small_print = line.size < 0.9 * (section.lines[0].size if section and section.lines else line.size) and words > 5
                    if small_print:
                        menu.notes.append(text)
                        continue
                    start_menu()
                elif menu.sections:
                    menu.sections, section = [], None
                menu.column_open = None
                menu.header.append(text)
                menu.loose, menu.loose_breaks = [], set()
                for meal in found_meals:
                    if meal not in menu.meals:
                        menu.meals.append(meal)
                menu.prices += header_prices(text)
                previous = line
                continue
        # Section headings ------------------------------------------------------
        if kind == "strong" and section is not None and not section.lines and vocab.instruction(text) and re.search(r"\b(?:1|one|2|two)\b", text, re.I):
            kind = None
        repeat = None
        if kind == "strong" or kind == "weak" and styled or not kind and styled and menu.sections and words <= 6 and not vocab.instruction(text) and not found_meals and not vocab.legal(text) and not vocab.WEEK.search(text) and not vocab.CONTACT.search(text) and not vocab.DATES.search(text) and not re.search(r"\d", text) and heading_styles.exclusive(line) and not (line.scanned and section is not None and not section.lines):
            title = clean_piece(vocab.heading_core(text)) or clean_piece(text)
            key = vocab.squash(title)
            repeat = any(vocab.squash(s.title) == key and s.lines for s in menu.sections)
            turned = getattr(menu, "page_turn", False)
            here, last = vocab.rank(title), max((vocab.rank(s.title) for s in menu.sections if s.lines), default=0)
            if menu.filled and (repeat or turned and here and here <= last and here in (1, 2) and last >= 2 or here == 1 and last == 4):
                start_menu()
            menu.page_turn = False
            if section is not None and not section.lines and section.explicit and section in menu.sections and previous is not None:
                # Two headings in a row: a group title over its first part.
                close = abs(previous.y - line.y) < 0.4 * line.size
                if vocab.squash(section.title) == key:
                    menu.sections.remove(section)
                elif close or line.main_style == section.line.main_style and line.y - section.line.y < 1.5 * line.size:
                    title = f"{section.title} {title}"
                    menu.sections.remove(section)
                else:
                    menu.sections.remove(section)
                    if vocab.WEEK.search(section.title) or re.fullmatch(r"(?:one|two|three|four|[1-4]) courses?", section.title, re.I):
                        section.title = ""
                    elif vocab.heading(section.line.text) is None:
                        menu.problems.append("unclear heading: " + section.title[:50])
                    elif vocab.rank(section.title) and vocab.rank(title) and vocab.rank(section.title) != vocab.rank(title):
                        section.title = ""  # the end of "one starter, one main, one dessert"
                    title = f"{section.title}: {title}" if section.title else title
            menu.column_open = None
            section = Section(title, line)
            section.instruction = heading_instruction(text)
            menu.sections.append(section)
            previous = line
            pending_rule = False
            continue
        if not re.search(r"[a-z0-9]", vocab.fold(vocab.latin_only(text))) and len(text) <= 2 and (section is None or not section.lines or line.size > 1.3 * line_size(menu)):
            continue  # a seal or decorative character
        if vocab.instruction(text):
            choice = clean_piece(text)
            if section is None:
                menu.header.append(text)
                if len(getattr(menu, "loose", [])) < 5:
                    menu.loose, menu.loose_breaks = [], set()
            elif not section.lines:
                section.instruction = section.instruction or choice
            else:
                section.late_choice = True
                section.lines.append(line)
            previous = line
            continue
        # Fine print ------------------------------------------------------------
        if vocab.LEGEND.search(text) and (section is None or section.lines) and words >= 2:
            menu.notes.append(text)
            continue
        smallish = section is None or not section.lines or line.size <= 1.02 * median(l.size for l in section.lines)
        if (vocab.legal(text) and words >= 3 or re.fullmatch(r"\W*no (?:substitutions?|sharing|splitting).*", text, re.I)) and not (words <= 6 and re.search(r"\braw\b", text, re.I)):
            dropped.append(line)
            if section is not None and section.lines and not smallish and not vocab.CERTAIN.search(text):
                menu.problems.append("fine print inside a section: " + text[:60])
            menu.prices += [p for p in header_prices(text) if p in RW_PRICES]
            line.fine_print = True
            previous = line
            continue
        if section is not None and section.lines and SERVED.search(text):
            menu.notes.append(text.strip("* "))
            continue
        if section is not None and section.lines and vocab.OFFER.search(text) and not (kind and styled):
            menu.notes.append(f"{soften_caps(section.title)}: {text}")
            menu.offer = line
            continue
        offer = getattr(menu, "offer", None)
        if offer is not None and section is not None and section.lines:
            menu.offer = line if re.search(r"\d", text) else None
            if line.page == offer.page and 0 < line.y - offer.y < 2 * line.size and (len(find_prices(text)) >= 2 or vocab.is_price_only(clean_piece(text)) or line.style == offer.style):
                menu.notes[-1] = tidy(menu.notes[-1] + " " + text)
                continue
            menu.offer = None
        if section is None and (vocab.OFFER.search(text) or header_prices(text)) and not menu.filled:
            menu.prices += header_prices(text)
            (menu.notes if vocab.OFFER.search(text) else menu.header).append(text)
            if len(getattr(menu, "loose", [])) < 5:
                menu.loose, menu.loose_breaks = [], set()
            continue
        drinks = section is not None and vocab.DRINK.search(section.title)
        if drinks and line.y > section.line.y and re.search(r"\b(?:19|20)\d\d\b", text) and not vocab.WEEK.search(text):
            section.lines.append(line)  # a wine and its year
            previous = line
            continue
        if re.match(r"\W*\d{1,4}\b(?: \d/\d)? [A-Z]", text) and isinstance(following, Line) and vocab.CONTACT.search(following.text) and following.style == line.style and 0 < following.y - line.y < 2 * line.size:
            dropped.append(line)  # street line above "New York, NY 10012"
            continue
        if vocab.CONTACT.search(text) or (vocab.DATES.search(text) or vocab.WEEK.search(text)) and not vocab.meals(text) and (section is None or not section.lines or words <= 14) and not re.search(r"\baged\b|\bday (?:braise|dry)|day-", text, re.I):
            if section is None or not re.search(r"supplement", text, re.I):
                if vocab.WEEK.search(text):
                    if getattr(menu, "column_open", None) == "page" and sum(bool(s.lines) for s in menu.sections) >= 2 and line.size >= line_size(menu):
                        start_menu()  # a new title at the top of a page
                    if menu.filled and header_prices(text) and section is not None and section.lines and line.size >= section.lines[0].size:
                        start_menu()
                    if not menu.filled:
                        menu.prices += header_prices(text)
                menu.header.append(text)
                dropped.append(line)
                continue
        if section is None:
            menu.header.append(text)
            if not getattr(menu, "loose", None):
                menu.loose, menu.loose_breaks = [], set()
            menu.loose.append(line)
            continue
        # Printed continuation of small legal text.
        if previous is not None and getattr(previous, "fine_print", False) and abs(line.size - previous.size) < 0.06 * line.size and 0 < line.y - previous.y < 1.6 * line.size and line.main_style == previous.main_style:
            line.fine_print = True
            dropped.append(line)
            previous = line
            continue
        if pending_rule and section.lines:
            section.breaks.add(len(section.lines))
        pending_rule = False
        opened = getattr(menu, "column_open", None)
        if opened:
            if vocab.is_price_only(text):
                menu.header.append(text)
                continue
            dish_style = any(line.style == l.style for s in menu.sections for l in s.lines[:1])
            if not dish_style and (opened == "page" or line.size > 1.25 * line_size(menu) or opened[0] is not menu or vocab.WEEK.search(text)):
                # A logo or caption above the next heading, not a dish.
                menu.header.append(text)
                continue
            menu.column_open = None
            if opened == "page":
                opened = (menu, section, 1)
                section.breaks.add(len(section.lines))
            old_menu, old_section, count = opened
            if section is old_section and old_menu is menu:
                section.lines.append(line)
                previous = line
                continue
            # Second column starts without a heading while the first had its own.
            if old_menu is menu and old_section is not None and old_section in menu.sections and count == 0:
                section = old_section
                if section.lines:
                    section.breaks.add(len(section.lines))
            else:
                menu.problems.append("column continues without a heading: " + text[:50])
        if not section.lines and vocab.is_price_only(text):
            section.instruction = " · ".join(filter(None, [section.instruction, text]))
            continue
        if section.lines and re.fullmatch(r"[-–—~ ]*\$?\d+[-–—~ ]*", text) and re.match(r"\s*[-–—~]", text) and int(re.sub(r"\D", "", text)) in RW_PRICES:
            menu.prices.append(int(re.sub(r"\D", "", text)))  # "- 60 -"
            continue
        if section.lines and vocab.is_price_only(text) and "+" not in text and set(header_prices("menu " + text)) & RW_PRICES:
            menu.prices += header_prices("menu " + text)
            continue
        if not section.lines and re.search(r"\bminimum\b|\bto share\b|for (?:two|2)\W*$|\bserved with\b.*\b(?:all|every|each)\b", text, re.I) and isinstance(following, (Line, Mark)) and (isinstance(following, Mark) or following.style != line.style):
            section.instruction = " · ".join(filter(None, [section.instruction, text]))
            continue
        section.lines.append(line)
        previous = line
    for menu in menus:
        # No printed course names: keep the dishes together under one title.
        loose = getattr(menu, "loose", [])
        if not menu.sections and len(loose) >= 6:
            before = len(loose)
            while loose and (vocab.WEEK.search(loose[0].text) or loose[0].size > 1.35 * median(l.size for l in loose)):
                loose.pop(0)
            menu.loose_breaks = {b - before + len(loose) for b in menu.loose_breaks}
            section = Section("Menu")
            section.lines, section.breaks = loose, set(b for b in menu.loose_breaks if 0 < b < len(loose))
            menu.sections.append(section)
            menu.headless = True
    return [m for m in menus if m.filled], dropped


def line_size(menu):
    return median([l.size for s in menu.sections for l in s.lines] or [10])


def heading_instruction(text):
    parts = []
    match = re.search(r"(?:please\s+)?\b(?:choose|select|pick|choice of)\b[^)|\]\[–—]*", text, re.I)
    if match and vocab.instruction(match.group(0)):
        parts.append(clean_piece(match.group(0)))
    price = re.search(r"\(\s*supp[^)]*\d[^)]*\)|\+\s*\$?\s*\d{1,3}(?:\.\d\d)?(?:\s*(?:supp\w*|per person|pp))?|\$\d{1,3}(?:\.\d\d)?(?:\s*(?:supp\w*|per person|pp|additional|extra))?", text, re.I)
    if price:
        parts.append(tidy(price.group(0).strip("() ")))
    return " · ".join(parts) or None


# ------------------------------------------------------------- dish building

class HeadingStyles(set):
    """Styles used by known headings; `exclusive` ones are never used by dishes."""

    def __init__(self, lines):
        super().__init__()
        self.votes, self.other = Counter(), Counter()
        self.caps = {}
        for line in lines:
            if vocab.heading(line.text) == "strong":
                self.votes[line.main_style] += 1
                self.caps.setdefault(line.main_style, []).append(is_caps(vocab.heading_core(line.text)))
            else:
                self.other[line.main_style] += 1
        for style, count in self.votes.items():
            if count >= 2 or self.other[style] <= 3:
                self.add(style)

    def exclusive(self, line):
        style = line.main_style
        caps = self.caps.get(style, [])
        if caps and all(caps) and not is_caps(vocab.heading_core(line.text)) or caps and not any(caps) and is_caps(line.text):
            return False
        return self.votes[style] >= 2 and self.other[style] <= self.votes[style]


INLINE = re.compile(r"\s+[-–—|~]+\s*|\s*[–—|~]+\s+|:\s+|\s*[-–—]\s+(?=[a-z])|\s\.\s|\s/{1,2}\s(?=.*,)")
CONNECT_END = re.compile(r"(?:\b(?:and|with|of|or|in|on|de|di|al|alla|con|w/|the|a|e|y|au|aux|et|to|over|del|della|served|style)|[&,/+(–-])\s*$", re.I)
CONNECT_START = re.compile(r"^\s*(?:&|and\b|with\b|w/|or\b|in\b|on\b|of\b|over\b|served\b|con\b|\+\s?[a-z]|,|\()", re.I)


def split_inline(line, name_styles, caps_mode, lead=False):
    """Split one line into (name, description) by style, case or a dash."""
    name, rest, inside = [], [], True
    if lead and len(line.runs) and not is_caps(line.text):
        words = [w for _, run in line.runs for w in run]
        cut = next((i for i, w in enumerate(words) if re.search(r"[a-zà-ÿ]{2}", w) or i > 1 and w == "a"), 0)
        if cut > 2 and words[cut - 1] == "A" and words[cut - 2] in "-–—:":
            cut -= 1  # "SALAD - A vibrant mix"
        if cut and is_caps(" ".join(words[:cut])):
            while cut > 1 and (words[cut - 1] in "&+-–(" or re.match(r"[($+]", words[cut - 1])):
                cut -= 1
            return " ".join(words[:cut]), " ".join(words[cut:])
    for number, (style, words) in enumerate(line.runs):
        later = line.runs[number + 1] if number + 1 < len(line.runs) else None
        if inside and name and later and later[0] in name_styles and words[-1].lower() in ("or", "&", "and") and (len(words) == 1 or only_tags(" ".join(words[:-1]))):
            name.append(words[-1])  # "ICE CREAM or SORBET"
            continue
        if inside and (style in name_styles or caps_mode and is_caps(" ".join(words))):
            name += words
        elif inside and not re.search(r"\w", " ".join(words)):
            name += words
        else:
            inside = False
            rest += words
    if not name:
        return "", " ".join(rest)
    if caps_mode and name:
        cut = len(name)
        for index, word in enumerate(name):
            letters = [c for c in word if c.isalpha()]
            if any(c.islower() for c in letters) and not re.fullmatch(r"\W*(?:oz|pc|pcs|w/|or|and|with|of|lb|g|add|supp|supplement|extra|additional|de|di|la|le|con|al)\W*|\W*\d+\w+\W*|\W*Mc[A-Z]+", word, re.I):
                cut = index
                break
        if 0 < cut < len(name) and is_caps(" ".join(name[:cut])):
            rest = name[cut:] + rest
            name = name[:cut]
            if name and name[-1] in "(+$[":
                rest.insert(0, name.pop())
    name, rest = " ".join(name), " ".join(rest)
    if not re.search(r"\w", rest) or not rest:
        match = INLINE.search(name)
        if match and match.start() > 1 and re.search(r"[^\W\d]{2}", name[: match.start()]) and re.search(r"[^\W\d]{2}", name[match.end():]) and not vocab.is_price_only(name[match.end():]):
            tail = name[match.end():]
            if not take_supplement("x " + tail)[0].strip() == "x":
                return name[: match.start()], tail
    return name, rest


def gap_blocks(lines, breaks):
    """Group lines by vertical space. None when spacing shows no grouping."""
    gaps = []
    for index, (a, b) in enumerate(zip(lines, lines[1:]), 1):
        if index in breaks or a.page != b.page or a.flow != b.flow or b.y <= a.y:
            gaps.append(None)
        else:
            gaps.append((b.y - a.y) / max(a.size, b.size))
    return gaps


def choose_threshold(values):
    values = sorted(v for v in values if v is not None)
    if len(values) < 2:
        return None
    best, cut = 0, None
    for a, b in zip(values, values[1:]):
        ratio = b / max(a, 0.1)
        if ratio > best:
            best, cut = ratio, (a + b) / 2
    return cut if best >= 1.22 else None


class Learned:
    """How this menu marks a dish name: by style, capitals, spacing or per line."""

    def __init__(self, sections):
        firsts = Counter()
        everything = [l for s in sections for l in s.lines]
        for section in sections:
            starts = [0] + [b for b in section.breaks if b < len(section.lines)]
            for index in starts:
                firsts[section.lines[index].style] += 1 if index else 2
        main = firsts.most_common(1)[0][0]
        first_lines = [s.lines[0] for s in sections]
        self.size = median(l.size for l in first_lines)
        self.latin = sum(bool(re.search(r"[a-z]{3}", vocab.fold(vocab.latin_only(l.text)))) for l in first_lines) >= 0.6 * len(first_lines)
        # Other fonts that also open sections are the same role in disguise.
        after_name = Counter(b.style for s in sections for a, b in zip(s.lines, s.lines[1:]) if a.style == main and b.style != main)
        self.names = {main} | {style for style, votes in firsts.items() if votes >= 2 and after_name[style] < 2 and votes >= 0.3 * sum(1 for l in everything if l.style == style)}
        seconds = Counter(l.runs[1][0] for l in everything if len(l.runs) > 1 and l.style == main)
        self.names -= {style for style in self.names if style != main and seconds[style] >= 3}
        # "BEET SALAD goat cheese, walnuts" on one line, throughout.
        mixed = [l for l in everything if re.match(r"\W*[^\W\d]{4,}|\W*[^\W\d]+\W+[^\W\d]{2,}", l.text) and leading_caps(l.text) and not is_caps(l.text) and re.search(r"[a-z]{3}", l.text)]
        self.lead = len(mixed) >= 0.45 * len(everything)
        same = [l for l in everything if l.style in self.names]
        other = [l for l in everything if l.style not in self.names]
        caps = sum(l.caps for l in first_lines)
        leads, shouted = Counter(l.style for l in everything), Counter(l.style for l in everything if l.caps)
        # The same face and size as the names in another colour, always set
        # above a description, is a name too.
        def face(line):
            return line.segment.words[0].style[0], line.segment.words[0].style[3]
        faces = {face(l) for l in everything if l.style == main}
        pairs = [(a, b) for s in sections for a, b in zip(s.lines, s.lines[1:] + [None])]
        for style in {l.style for l in everything} - self.names:
            own = [(a, b) for a, b in pairs if a.style == style]
            detail = Counter(b.style for a, b in pairs if a.style == main and b is not None and b.style != main).most_common(1)
            small = max((l.size for l in everything if detail and l.style == detail[0][0]), default=0)
            if detail and detail[0][0] != style and all(not a.scanned and (face(a) in faces or a.size > 1.07 * small) and 0.93 < a.size / self.size < 1.07 and (b is None or b.style in (detail[0][0], a.style) or b.style == main) for a, b in own) and sum(b is not None and b.style == detail[0][0] for a, b in own) >= 0.5 * len(own):
                self.names.add(style)
        # "Sformato di Spinaci  Spinach souffle" in a stray font: same line shape.
        shape = Counter(l.runs[1][0] for l in everything if l.style == main and len(l.runs) > 1).most_common(1)
        if shape and shape[0][1] >= 3 and shape[0][1] >= 0.6 * sum(l.style == main for l in everything):
            for style in {l.style for l in everything} - self.names - {shape[0][0]}:
                if all(len(l.runs) > 1 and l.runs[1][0] == shape[0][0] and not l.scanned for l in everything if l.style == style):
                    self.names.add(style)
        self.capital = {style for style, count in leads.items() if shouted[style] >= 0.6 * count and (style in self.names or count >= 2) or style in self.names}
        plain = [l for l in everything if not l.caps and re.search(r"[a-z]{3}", l.text)]
        if caps >= 0.9 * len(first_lines):
            # One name set in a slightly different font is still a name.
            self.capital |= {style for style, count in leads.items() if shouted[style] == count and all(0.9 < l.size / self.size < 1.1 for l in everything if l.style == style)}
        self.caps_mode = caps >= 0.7 * len(first_lines) and len(plain) >= 0.15 * len(everything)
        inline = sum(1 for l in same if len(l.runs) > 1 and re.search(r"[^\W\d]{3}", " ".join(l.runs[1][1])))
        spread = sum(1 for s in sections if any(l.style not in self.names for l in s.lines))
        self.styled = self.caps_mode or len(other) >= 0.12 * len(everything) and spread >= 0.5 * len(sections) or inline >= 0.4 * len(everything)
        self.agreement = sum(1 for l in first_lines if self.is_name(l)) / len(first_lines)
        self.details = {l.style for l in other}
        self.threshold = None
        if not self.styled:
            self.threshold = choose_threshold([g for s in sections for g in gap_blocks(s.lines, s.breaks)])
        self.name_lower = sum(l.text[:1].islower() for l in first_lines) > 0.5 * len(first_lines)

    def is_name(self, line):
        if self.latin and not re.search(r"[a-z]", vocab.fold(vocab.latin_only(line.text))):
            return False
        if self.caps_mode:
            return (0.68 if line.scanned else 0.8) < line.size / self.size < 1.3 and line.caps and (line.scanned or line.style in self.capital)
        return line.style in self.names


ADD_ON_LINE = re.compile(r"^\W*(?:supplement\w*:?\s*)?[^\d$+]*[^\W\d]{3}[^\d$+]*(?:\(?\+\s?\$?|\$)\s?\d{1,3}\)?\s*$", re.I)


def build_items(section, learned, codes, problems):
    lines, breaks = section.lines, section.breaks
    items = []
    where = section.title
    if learned.styled and not any(learned.is_name(l) for l in lines[:2]):
        # This section is set differently from the others: read it on its own.
        local = Learned([section])
        steps = [g for g in gap_blocks(lines, breaks) if g]
        plain_list = len({l.style for l in lines}) == 1 and len(lines) <= 6 and (not steps or min(steps) > 1.45 and max(steps) < 1.15 * min(steps)) and all(len(l.text) < 60 for l in lines)
        if len(lines) > 1 and not plain_list and not learned.caps_mode and any(style in learned.details for style in local.names):
            problems.append(f"{where}: dish style changes: {lines[0].text[:40]}")
        if local.styled or local.threshold is not None or len({l.style for l in lines}) == 1:
            learned = local

    def new(name, description, line):
        if description and only_tags(description):
            name, description = f"{name} {description}", ""
        if not re.search(r"\w", name) and re.search(r"\w", description):
            name, description = line.text, ""
        items.append({"name": name, "description": [description] if description else [], "line": line, "last": line, "lines": [line]})

    if learned.styled:
        starts = [l for l in lines if learned.is_name(l)]
        to_name = []
        tight = []
        for a, b in zip(lines, lines[1:]):
            if b.page == a.page and b.flow == a.flow and b.y > a.y and learned.is_name(b):
                (tight if learned.is_name(a) else to_name).append((b.y - a.y) / b.size)
        usual = median(to_name) if to_name else None
        for index, line in enumerate(lines):
            text = line.text
            if learned.is_name(line):
                name, rest = split_inline(line, learned.names, learned.caps_mode, learned.lead)
                previous = items[-1] if items else None
                wrap = False
                if previous and index not in breaks and previous["last"].flow == line.flow and previous["last"].page == line.page and line.y > previous["last"].y:
                    gap = (line.y - previous["last"].y) / line.size
                    before = previous["last"].text
                    follows = learned.is_name(previous["last"]) and not previous["description"]
                    if follows and gap < 1.75:
                        if CONNECT_END.search(before) or CONNECT_START.search(text) and not re.match(r"\s*\(\s*\w{0,3}\W*\)", text) or text[:1].islower() and not learned.name_lower:
                            wrap = True
                        elif usual and gap < 0.8 * usual and gap < 1.45 and previous["last"].x1 - previous["last"].x0 > 0.0:
                            wrap = True
                    elif gap < 1.75 and previous["description"] and vocab.is_price_only(text):
                        wrap = True
                if vocab.is_price_only(text) and previous:
                    wrap = True
                if wrap:
                    previous["name"] += " " + name
                    if rest:
                        previous["description"].append(rest)
                    previous["last"] = line
                    previous["lines"].append(line)
                else:
                    new(name, rest, line)
            elif items:
                first = items[-1]["lines"][0]
                if len(items[-1]["lines"]) == 1 and len(first.runs) == 1 and items[-1]["description"] and len(items[-1]["description"][0].split()) <= 3 and "," not in first.text:
                    # "Bistro Steak - Bavette" above its own description line.
                    items[-1]["name"], items[-1]["description"] = first.text, []
                items[-1]["description"].append(text)
                items[-1]["last"] = line
                items[-1]["lines"].append(line)
            else:
                if len(lines) > 1 and any(learned.is_name(l) for l in lines[1:]) and index == 0:
                    section.instruction = " · ".join(filter(None, [section.instruction, clean_piece(text)]))
                    if len(text.split()) < 5:
                        problems.append(f"{where}: unplaced first line: {text[:50]}")
                else:
                    problems.append(f"{where}: first dish has another style: {text[:50]}")
                    new(text, "", line)
        if not starts and len(lines) > 1:
            problems.append(f"{where}: no line uses the dish style")
        return items

    gaps = gap_blocks(lines, breaks)
    dashed = [split_inline(l, {l.style}, False) for l in lines]
    has_dash = sum(1 for d in dashed if d[1])
    starts = [i for i in range(len(lines)) if not i or gaps[i - 1] is None or gaps[i - 1] > (learned.threshold or 0)]
    commas = [("," in l.text) for l in lines]
    inside = [c for i, c in enumerate(commas) if i not in starts]
    listed = inside and sum(inside) >= 0.7 * len(inside) and sum(commas[i] for i in starts) >= 0.7 * len(starts) and not any(l.text.rstrip().endswith((",", "&")) for l in lines)
    if learned.threshold is not None and not listed:
        for index, line in enumerate(lines):
            gap = gaps[index - 1] if index else None
            if index == 0 or gap is None or gap > learned.threshold:
                name, rest = split_inline(line, {line.style}, False)
                new(name, rest, line)
            elif CONNECT_END.search(items[-1]["last"].text) and not items[-1]["description"] and len(items[-1]["name"].split()) < 6 and not items[-1]["last"].text.rstrip().endswith(","):
                items[-1]["name"] += " " + line.text
                items[-1]["last"] = line
                items[-1]["lines"].append(line)
            else:
                items[-1]["description"].append(line.text)
                items[-1]["last"] = line
                items[-1]["lines"].append(line)
        return items
    width = max((l.x1 - l.x0 for l in lines), default=0)
    wraps = 0
    for index, line in enumerate(lines):
        name, rest = dashed[index]
        joined = index and gaps[index - 1] is not None and index not in breaks
        before = lines[index - 1].text if index else ""
        if joined and (CONNECT_END.search(before) or CONNECT_START.search(line.text) or line.text[:1].islower() and not learned.name_lower):
            wraps += 1
            if items[-1]["description"] or line.text[:1] == "(" or not CONNECT_END.search(before) or before.rstrip().endswith(","):
                items[-1]["description"].append(line.text)
            else:
                items[-1]["name"] += " " + line.text
            items[-1]["last"] = line
            items[-1]["lines"].append(line)
        else:
            new(name, rest, line)
    if len(lines) >= 4 and not has_dash and not wraps:
        # A plain list is fine; name/description pairs without any cue are not.
        commas = [len(re.findall(r",", l.text)) >= 1 for l in lines]
        if sum(commas) >= 0.3 * len(lines) and not all(commas) and not listed:
            problems.append(f"{where}: names and descriptions look the same")
    if has_dash and has_dash < 0.6 * len(items):
        problems.append(f"{where}: only some dishes have a printed separator")
    return items


def finish_item(item, codes, problems, where):
    name = item["name"]
    english = [d for d in item["description"] if re.search(r"[a-z]{3}", vocab.fold(vocab.latin_only(d)))]
    if english and not re.search(r"[a-z]{2}", vocab.fold(vocab.latin_only(name))) and re.search(r"[^\W\d]{2}", name):
        # 辣牛肉 / Mala Beef: lead with the line an English reader can use.
        item["description"].remove(english[0])
        item["description"].insert(0, name)
        name = english[0]
    if re.search(r"[a-zA-Z]{3}", name):
        # Second-language names set in patched-up fonts come out scrambled.
        item["description"] = [d for d in item["description"] if not (CJK.search(d) and not re.search(r"[a-zA-Z]{2}", d) and re.search(r"[^\s]\s+[^\s]", d))]
    description = tidy(unradical(" ".join(keep_extras(item["description"]))))
    split = re.match(r"\s*(\$?\d{1,3}(?:\.\d\d)?)(?!\s?(?:oz|pc|%))(?=\s|$)(.*)", description)
    if re.search(r"\+\s*\$?\s*$", name) and split:
        name, description = name + " " + split.group(1), split.group(2).strip()
    description = re.sub(r"(?<=[a-zà-ÿ])- (?=[a-zà-ÿ])", "-", description)
    result = {"name": "", "description": None, "supplement": None, "tags": []}
    amounts = []
    parts = []
    for number, part in enumerate((name, description)):
        tags = []
        part, found = take_tags(part, codes)
        tags = found
        whole = part
        part, amount, uncertain = take_supplement(part)
        if uncertain and not number:
            problems.append(f"{where}: more than one supplement on {name[:40]}")
        if number and amounts and amount not in (None, amounts[0]):
            part, amount = whole, None  # extras under a dish that has its own supplement
        if amount is not None:
            amounts.append(amount)
            part, found = take_tags(part, codes)
            tags = found + tags
        result["tags"] += [t for t in dict.fromkeys(tags) if t not in result["tags"]]
        parts.append(clean_piece(part))
    if len(set(amounts)) > 1:
        problems.append(f"{where}: two supplements on {name[:40]}")
    result["supplement"] = amounts[0] if amounts else None
    name, description = parts
    bare = BARE_PRICE.search(name) if not amounts else None
    item["price"] = None
    if bare and re.search(r"[^\W\d]{3}", name[: bare.start()]):
        value = float(bare.group(1))
        dollar = "$" in bare.group(0)
        pieces = "(" in bare.group(0) and not dollar and value <= 12  # "Oysters (4)"
        if dollar or value >= 4 and not pieces and not re.search(r"\b(?:aged|no\.?|day|year)\s*$", name[: bare.start()], re.I):
            item["price"] = value
            item["dollar"] = dollar
    elif description and not amounts:
        bare = BARE_PRICE.search(description)
        if bare and not re.search(r"\+\s?[^\W\d]|\b(?:add|with|sub|make it|upgrade|extra|optional)\b[^.;|]*$", description[: bare.start()], re.I) and (("$" in bare.group(0)) or re.search(r"[a-z)]\s+\d{1,2}\.?$", description)):
            item["price"] = float(bare.group(1))
    if description:
        description = description.replace("\ue000", "+").replace("\ue001", "$")
        if amounts:
            description = re.sub(r"^supp?l?\.\s+(?=\w)", "", description, flags=re.I)
    result["name"] = soften_caps(name)
    result["description"] = soften_caps(description) if description else None
    return result


CJK = re.compile(r"[\u2e80-\u9fff\uac00-\ud7af]")


def unradical(text):
    """Replace look-alike radical code points with the ordinary characters."""
    return re.sub(r"[\u2e80-\u2fdf]", lambda m: unicodedata.normalize("NFKC", m.group(0)), text)


UPSELL = re.compile(r"\b(?:pairings?|cocktails?|wines?|sangria|bottles?|glass(?:es)?|add[- ]?ons?|upgrade|martini|beer|sake|spritz|mocktail|complimentary|bottomless|unlimited|tasting)\b", re.I)


COCKTAIL = re.compile(r"\b(?:glass of|margaritas?|old fashioned|negronis?|prosecco|ros[ée])\b", re.I)


def loose_footnote(menu, items):
    """Resolve "* $10 supplement" footnotes onto dishes that carry the mark."""
    kept = []
    for note in menu.notes:
        kept.append(note)
        match = re.match(r"\s*(\*{1,3}|†|\+)\s*(.*)", note)
        if not match:
            continue
        if not re.match(r"\W*(?:\d|an?\b|supp|add|extra|up-?charge|surcharge|additional|these|items?|dish|denotes|indicates|with)", match.group(2), re.I) or re.search(r":\s*\w+ \w+", match.group(2)):
            continue  # it names a dish of its own
        amount = take_supplement("x " + match.group(2))[1]
        if amount is None:
            continue
        for item in items:
            if item["marker"] == match.group(1) and item["supplement"] is None:
                item["supplement"] = amount
    menu.notes = kept


def footer_start(section, menu):
    """Index where a logo, credit or offer below the last dish begins."""
    lines = section.lines
    steps = [b.y - a.y for a, b in zip(lines, lines[1:]) if a.page == b.page and a.flow == b.flow and b.y > a.y]
    if section is not [s for s in menu.sections if s.lines][-1] or len(steps) < 2:
        return None
    for index in range(len(lines) - 1, max(1, len(lines) - 6), -1):
        a, b = lines[index - 1], lines[index]
        step = b.y - a.y
        if a.page == b.page and b.size > 1.6 * max(l.size for l in lines[:index]) and step > 1.5 * min(steps) and len(lines) - index <= 2:
            return index  # a logo
        if a.page == b.page and step > 2.6 * b.size and step > 1.9 * median(steps) and b.style != lines[0].style and len(lines) - index <= 5 and not any(l.style == lines[0].style for l in lines[index:]):
            return index
    return None


def tail_start(section, menu):
    """Index where closing lines in a face no dish uses begin."""
    filled = [s for s in menu.sections if s.lines]
    lines = section.lines
    if section is not filled[-1] or len(filled) < 2:
        return None
    index = len(lines)
    used = Counter(l.style for s in filled for l in s.lines)
    while index > 1 and used[lines[index - 1].style] <= len(lines) - index + 1:
        index -= 1
        used[lines[index].style] -= 1
    # Only cut at a clear break: a wider step than any inside the dishes above.
    for cut in range(index, len(lines)):
        a, b = lines[cut - 1], lines[cut]
        steps = [(d.y - c.y) for s in filled for c, d in zip(s.lines, s.lines[1:]) if c.page == d.page and c.flow == d.flow and d.y > c.y and d is not b and c not in lines[cut:]]
        apart = a.page != b.page or a.flow != b.flow or steps and b.y - a.y > 1.15 * median(steps) and b.y - a.y > 1.4 * b.size
        if apart and all(l.style not in {x.style for s in filled for x in s.lines if x not in lines[cut:]} for l in lines[cut:]) and all(not 0.93 < l.size / lines[0].size < 1.07 or vocab.LEGEND.search(l.text) or vocab.legal(l.text) or vocab.DRINK.search(l.text) for l in lines[cut:]) and not any(take_supplement(l.text)[1] for l in lines[cut:]):
            return cut
    return None


def strip_start(section, menu):
    """Index where a band of small slogans under the whole menu begins."""
    filled = [s for s in menu.sections if s.lines]
    if section is not filled[-1] or len(filled) < 2:
        return None
    lines = section.lines
    used = {l.style for s in filled[:-1] for l in s.lines}
    index = len(lines)
    while index > 1 and lines[index - 1].style not in used and lines[index - 1].size < 0.8 * lines[0].size:
        index -= 1
    if index in (len(lines), 1):
        return None
    last = lines[index - 1]
    step = min(l.y for l in lines[index:]) - last.y
    return index if last.page == lines[index].page and lines[index].flow != last.flow and step > 2 * last.size else None


def order_problems(menus):
    """Check each dish against the headings printed above it on the page."""
    headings = [s.line for m in menus for s in m.sections if s.line is not None]
    issues = []
    for menu in menus:
        for section in menu.sections:
            own = section.line
            if own is None:
                continue
            for line in section.lines:
                for other in headings:
                    if other is own or other.page != line.page or other.y >= line.y - 0.3 * line.size:
                        continue
                    if own.page == line.page and other.y <= own.y + 0.3 * own.size:
                        continue
                    same_axis = own.page == line.page and (abs(other.x0 - own.x0) < own.size or abs((other.x0 + other.x1) - (own.x0 + own.x1)) < 2 * own.size)
                    above = min(other.x1, line.x1) - max(other.x0, line.x0) > 0.3 * min(other.x1 - other.x0, line.x1 - line.x0)
                    if same_axis or above and own.page == line.page or own.page != line.page and above:
                        issues.append(f"{section.title}: printed under {other.text[:30]}: {line.text[:40]}")
                        break
        loose = getattr(menu, "loose", [])
        dishes = {s.lines[0].style for s in menu.sections if s.lines}
        first = next((s.line for s in menu.sections if s.line is not None), None)
        if first is not None and not getattr(menu, "headless", False) and any(l.style in dishes and l.page == first.page and abs(first.y - l.y) < 1.2 * first.size and l.x0 > first.x1 for l in loose):
            issues.append("a dish is printed beside the first heading")
        if not getattr(menu, "headless", False) and sum(l.style in dishes for l in loose) >= 2:
            issues.append("dishes above the first heading: " + loose[0].text[:50])
    return issues


def follow_columns(items):
    """Give a description line to the dish printed directly above it."""
    problems = []
    for item in items:
        for line in item["lines"][1:]:
            name = item["lines"][0]
            if only_tags(line.text) or name.page == line.page and abs(name.y - line.y) < 0.3 * line.size:
                continue
            above = []
            owner = [(one, dish) for dish in items for one in dish["lines"]]
            for other, holder in owner:
                shared = min(line.x1, other.x1) - max(line.x0, other.x0)
                if other.page == line.page and 0.3 * line.size < line.y - other.y and shared > 0.5 * min(line.x1 - line.x0, other.x1 - other.x0):
                    above.append((line.y - other.y, other, holder))
            if not above:
                continue
            step = min(a[0] for a in above)
            nearest = [a for a in above if a[0] < step + 0.3 * line.size]
            away = lambda other: abs(line.x0 + line.x1 - other.x0 - other.x1) / 2
            own = min((away(o) for _, o, holder in nearest if holder is item), default=None)
            if any(o.page == line.page and o.flow == line.flow and 0 < line.y - o.y < step - 0.3 * line.size and min(line.x1, o.x1) > max(line.x0, o.x0) for o in item["lines"]):
                continue  # its own dish is printed closer above, just less centred
            level = min((away(o) for o in item["lines"] if o is not line and o.page == line.page and 0 < line.y - o.y < step + 0.3 * line.size), default=None)
            if level is not None and all(level <= away(o) for _, o, holder in nearest if holder is not item):
                continue
            if own is not None and all(holder is item or own < 0.4 * away(o) for _, o, holder in nearest):
                continue
            if step > 3.5 * line.size:
                continue
            text = line.text
            if len(nearest) == 1 and text in item["description"] and nearest[0][1] is nearest[0][2]["lines"][-1]:
                item["description"].remove(text)
                item["lines"].remove(line)
                item["last"] = item["lines"][-1]
                target = nearest[0][2]
                target["description"].append(text)
                target["lines"].append(line)
                target["last"] = line
            else:
                problems.append(f"a line sits under two dishes: {text[:40]}")
    return problems


def styled_apart(line, menu):
    """True unless every earlier heading is larger and in another style."""
    earlier = [s.line for s in menu.sections if s.line is not None]
    return not earlier or any(l.style == line.style or l.size < 1.1 * line.size for l in earlier)


def misplaced(items, where):
    """Signs that a dish and a description changed places."""
    problems = []
    if any(re.match(r"\W*\((?!\d)(?!\w{1,3}\))", i["lines"][0].text) for i in items):
        problems.append(f"{where}: a dish starts with a bracket")
    joins, breaks = [], []
    for item in items:
        joins += [(b.y - a.y) / b.size for a, b in zip(item["lines"][:1], item["lines"][1:2]) if a.page == b.page and a.style != b.style]
    for a, b in zip(items, items[1:]):
        last, first = a["lines"][-1], b["lines"][0]
        if last.page == first.page and last.flow == first.flow and first.y > last.y:
            breaks.append(((first.y - last.y) / first.size, len(a["lines"]) == 1 and a["lines"][0].style == first.style, b))
    if joins and len(breaks) >= 2:
        usual = median(joins)
        for step, bare, item in breaks:
            others = [s for s, _, i in breaks if i is not item]
            if bare and abs(step - usual) < 0.12 * usual and min(others) > 1.25 * step:
                problems.append(f"{where}: this may be a description, not a dish: {item['name'][:40]}")
    if len(items) == 1 and len(items[0]["lines"]) == 2:
        a, b = items[0]["lines"]
        if a.style == b.style and a.page == b.page and re.match(r"[A-Z]", b.text) and "," not in b.text and len(b.text.split()) <= 4 and b.y - a.y > 1.4 * b.size:
            problems.append(f"{where}: two dishes may be joined: {b.text[:40]}")
    return problems


def scanned_columns(items, where):
    """OCR sometimes reads two neighbouring columns as one line."""
    for item in items:
        for line in item["lines"]:
            words = line.segment.words
            if not line.scanned or len(words) < 4:
                continue
            gaps = [b.x0 - a.x1 for a, b in zip(words, words[1:]) if re.search(r"\w", a.text) and re.search(r"\w", b.text)]
            if gaps and max(gaps) > 1.3 * line.size and max(gaps) > 3 * max(median(gaps), 0.1 * line.size):
                return [f"{where}: two scanned columns may be joined: {line.text[:40]}"]
    return []


SERVED = re.compile(r"^\W*(?:all )?(?:entr[ée]es?|mains?|main courses?|dishes) (?:are|is|come|comes) (?:served|accompanied)\b", re.I)


def name_like(items, where):
    """A line set like the names must not be hiding inside a description."""
    usual = Counter(l.style for i in items for l in i["lines"][1:])
    for item in items:
        first = item["lines"][0]
        face = first.segment.words[0].style
        for before, line in zip(item["lines"], item["lines"][1:]):
            other = line.segment.words[0].style
            if line.scanned or line.text in item["name"] or first.style == line.style or usual[line.style] > 0.3 * sum(usual.values()):
                continue
            if other[0] == face[0] and other[3] == face[3] and 0.93 < line.size / first.size < 1.07 and before.style != first.style and re.search(r"[^\W\d]{4}", line.text):
                return [f"{where}: a dish name inside a description: {line.text[:40]}"]
    return []


EXTRA_LINE = re.compile(r"^\W*\+\s?\$?\s?\d+(?:\.\d+)?\s+(?!supp|per|pp|extra|add|up|each|sup\b)[^\W\d]{3}|^(?:optional|add)\b.*\d", re.I)


def blurred_names(items, where):
    """The name runs on into the description when nothing marks its end."""
    for item in items:
        if len(item["lines"]) > 1 and "," in item["name"] and item["lines"][1].style == item["lines"][0].style and re.match(r"[a-z]", item["lines"][1].text) and not item["lines"][0].caps and not item["name"][:1].islower():
            return [f"{where}: name and description run together: {item['name'][:40]}"]
    return []


def keep_extras(lines):
    """Protect "+4 white meat" and "Smoked Bacon +$2": extras, not supplements."""
    kept = []
    for number, text in enumerate(lines):
        before = lines[number - 1] if number else ""
        trailing = re.match(r"^[^\d$+(),.;]*[^\W\d]{3}[^\d$+(),.;]*\+\s?\$?\s?\d+\W*$", text)
        extra = EXTRA_LINE.search(text) or trailing and number and not CONNECT_END.search(before) and not re.search(r"supp|extra charge|up ?charge", text, re.I)
        kept.append(text.replace("+", "\ue000").replace("$", "\ue001") if extra else text)
    return kept


def spacing_problems(items, where):
    """Space inside one dish should be tighter than space between dishes."""
    inner, between = [], []
    size = median([l.size for i in items for l in i["lines"]] or [10])
    for item in items:
        lines = item["lines"]
        inner += [((b.y - a.y) / size, item) for a, b in zip(lines, lines[1:]) if a.page == b.page and a.flow == b.flow and b.y > a.y]
    for a, b in zip(items, items[1:]):
        a, b = a["lines"][-1], b["lines"][0]
        if a.page == b.page and a.flow == b.flow and b.y > a.y:
            between.append((b.y - a.y) / size)
    if not inner:
        return []
    usual = median(between) if between else 1.9
    # The step from name to description is often wider than between two lines
    # of a description; when it is the same for every dish it is no warning.
    firsts, rests = [], []
    for item in items:
        lines = item["lines"]
        for number, (a, b) in enumerate(zip(lines, lines[1:])):
            if a.page == b.page and a.flow == b.flow and b.y > a.y:
                (rests if number else firsts).append(((b.y - a.y) / size, item, a.style != b.style or a.caps and not b.caps))
    steady = set()
    if len(firsts) >= 3 and all(changed for _, _, changed in firsts) and max(g for g, _, _ in firsts) < 1.2 * median(g for g, _, _ in firsts) and max(g for g, _, _ in firsts) < 1.05 * usual:
        steady = {(g, id(i)) for g, i, _ in firsts}
    inner = [(g, i) for g, i in inner if (g, id(i)) not in steady]
    if not inner:
        return []
    return [f"{where}: loose lines under {item['name'][:40]}" for gap, item in inner if gap > (max(1.15 * usual, 1.5) if len(between) < 2 or max(between) > 1.15 * min(between) else max(0.9 * usual, 1.5)) and gap > 1.35 * min(g for g, _ in inner)][:1]


def hidden_heading(items, where):
    """A bare line after an extra wide space may be an unknown heading."""
    steps = [b["lines"][0].y - a["lines"][-1].y for a, b in zip(items, items[1:]) if a["lines"][-1].page == b["lines"][0].page and a["lines"][-1].flow == b["lines"][0].flow]
    if len(steps) < 3 or sum(not i["description"] for i in items) > 0.4 * len(items):
        return []
    for step, item in zip(steps, items[1:-1]):
        if not item["description"] and step > 1.5 * median(steps) and len(item["name"].split()) <= 4:
            return [f"{where}: may be a heading: {item['name'][:40]}"]
    return []


def doubtful_joins(items, section):
    """A few closely set lines among single-line dishes prove nothing."""
    lines = section.lines
    full = max((l.x1 - l.x0 for l in lines), default=0)
    steps = [b["lines"][0].y - a["lines"][-1].y for a, b in zip(items, items[1:]) if a["lines"][-1].page == b["lines"][0].page and b["lines"][0].y > a["lines"][-1].y]
    if steps:
        for item in items:
            for a, b in zip(item["lines"], item["lines"][1:]):
                if b.scanned and not (a.caps and not b.caps and b.y - a.y < 1.9 * a.size) and b.y - a.y > 0.93 * median(steps) and a.x1 - a.x0 < 0.8 * full and not re.match(r"[a-z(&+]", b.text) and not a.text.rstrip().endswith((",", "&", "-")):
                    return [f"{section.title}: scanned lines may be separate dishes: {b.text[:40]}"]
    loose = [i for i in items if i["description"] and len(i["lines"]) > 1 and i["lines"][0].x1 - i["lines"][0].x0 < 0.8 * full and len({l.style for l in i["lines"]}) == 1 and not i["lines"][0].text.rstrip().endswith((",", "&", ":", "-")) and not re.match(r"[a-z(&+]", i["lines"][1].text) and not (i["lines"][0].caps and not i["lines"][1].caps)]
    if 0 < len(loose) < 0.5 * len(items):
        return [f"{section.title}: lines may belong to two dishes: {loose[0]['name'][:40]}"]
    return []


def rejoin_names(items, known):
    """"GRILLED WAGYU" / "HANGER STEAK": one name when printed whole elsewhere."""
    for item in items:
        if len(item["lines"]) > 1 and len(item["description"]) == 1 and len({l.style for l in item["lines"]}) == 1 and vocab.squash(item["name"] + item["description"][0]) in known:
            item["name"] += " " + item["description"].pop()
            item["whole"] = True


def assemble(menu, codes, known=frozenset()):
    """Return (public menu dict, problems)."""
    problems = list(menu.problems)
    sections, everything = [], []
    drink_notes = []
    usable = []
    for section in menu.sections:
        if not section.lines:
            continue
        if re.fullmatch(r"\W*(?:(?:restaurant week )?add[- ]?ons?|enhancements?(?: for .*)?|extras|supplements?|additions|(?:add|elevate|enhance|complete) (?:a|an|your|the) .*)\W*", vocab.heading_core(section.title), re.I):
            parts = [soften_caps(clean_piece(l.text)) for l in section.lines]
            drink_notes.append(f"{soften_caps(section.title)}: " + "; ".join(p for p in parts if p))
            continue
        if vocab.DRINK.search(section.title) and not vocab.rank(re.sub(vocab.DRINK, "", section.title)):
            kinds = {l.style for l in section.lines[:2]}
            names = "; ".join(clean_piece(l.text) for l in section.lines[:14] if l.style in kinds)
            price = f" {section.instruction}" if section.instruction else ""
            drink_notes.append(tidy(f"{soften_caps(section.title)}{price}: {names}"))
            continue
        # Trailing upsell and footnote lines after the last dish.
        while section.lines:
            line = section.lines[-1]
            size = median(l.size for l in section.lines)
            footnote = re.match(r"\s*(?:\*+|†)\s*\S", line.text)
            upsell = UPSELL.search(line.text) and re.search(r"\$\s?\d|\d(?!\s?(?:oz|pc|lb|g\b|days?\b|%))\W*$|\bfree\b|complimentary", line.text, re.I)
            if len(section.lines) > 1 and (footnote and line.style != section.lines[0].style and re.search(r"supp|\$|charge", line.text, re.I) or upsell or re.match(r"\W*(?:add|enhance|upgrade|make it)\b.*\d", line.text, re.I) and line.y - section.lines[-2].y > 1.9 * size):
                menu.notes.append(line.text)
                section.lines.pop()
            else:
                break
        cut = min(filter(None, (footer_start(section, menu), strip_start(section, menu), tail_start(section, menu))), default=None)
        if cut:
            tail = [l.text for l in section.lines[cut:]]
            if len(tail) > 1 and re.search(r"(?:\bor|\band|&|,)\s*$", tail[-2], re.I):
                tail[-2:] = [" ".join(tail[-2:])]
            menu.notes += [t for t in tail if re.search(r"\d", t)]
            section.lines = section.lines[:cut]
        desc = Counter(l.style for l in section.lines)
        keep, breaks, noted = [], set(), False
        for number, line in enumerate(section.lines):
            explicit = re.match(r"\W*(?:supplement\w*|add[- ]?ons?)\s*:\s*\S*[^\W\d]{3}", line.text, re.I)
            small = keep and line.style != keep[0].style and line.size < 0.85 * keep[0].size and desc[line.style] < 0.3 * len(section.lines)
            offer = len(find_prices(line.text)) >= 2 and re.match(r"\W*(?:add|side|extra|optional|enhance)", line.text, re.I)
            following = section.lines[number + 1] if number + 1 < len(section.lines) else None
            # "brussels sprouts +13 / pommes frites +12" set apart under the dishes.
            pair = keep and (line.style != keep[0].style or keep[0].caps and not line.caps) and ADD_ON_LINE.match(line.text) and following and following.style == line.style and ADD_ON_LINE.match(following.text) and line.y - section.lines[number - 1].y > 1.5 * (following.y - line.y)
            small = small or pair
            follows = noted and line.style == section.lines[number - 1].style
            if number and (explicit or offer or (small or follows) and ADD_ON_LINE.match(line.text) and re.search(r"[^\W\d]{3}", take_supplement("x " + line.text)[0])):
                menu.notes.append(f"{soften_caps(section.title)}: {soften_caps(clean_piece(line.text.strip('* ')))}")
                noted = True
                continue
            noted = False
            if number in section.breaks:
                breaks.add(len(keep))
            keep.append(line)
        # Priced drinks listed after the dishes belong with the notes.
        for number, line in enumerate(keep):
            if number and (vocab.DRINK.search(line.text) or COCKTAIL.search(line.text)) and re.search(r"\$\s?\d", " ".join(l.text for l in keep[number: number + 2])) and "+" not in line.text and all(vocab.DRINK.search(l.text) or COCKTAIL.search(l.text) or l.style != keep[0].style for l in keep[number:]):
                menu.notes += [l.text for l in keep[number:]]
                keep = keep[:number]
                breaks = {b for b in breaks if b < number}
                break
        section.lines, section.breaks = keep, breaks
        if section.late_choice:
            problems.append(f"{section.title}: a second choice starts inside the section")
        usable.append(section)
    if not usable:
        return None, ["no food sections"]
    # Chinese or Japanese names with missing characters are worse than none.
    second = [l for s in usable for l in s.lines if CJK.search(l.text) and not re.search(r"[a-zA-Z]{2}", l.text)]
    broken = any(re.search(r"[^\s]\s+[^\s]|\ufffd", l.text.strip()) for l in second)
    learned = Learned(usable)
    if learned.styled and learned.agreement < 0.6:
        problems.append("sections start with different styles")
    prices = 0
    for section in usable:
        raw = build_items(section, learned, codes, problems)
        if broken:
            for item in raw:
                if re.search(r"[a-zA-Z]{3}", item["name"]):
                    item["description"] = [d for d in item["description"] if not CJK.search(d) or re.search(r"[a-zA-Z]{2}", d)]
        rejoin_names(raw, known)
        problems += [f"{section.title}: {p}" for p in follow_columns(raw)]
        problems += name_like(raw, section.title) + misplaced(raw, section.title) + scanned_columns(raw, section.title) + blurred_names(raw, section.title)
        problems += doubtful_joins(raw, section)
        problems += spacing_problems(raw, section.title)
        problems += hidden_heading(raw, section.title)
        items = []
        for item in raw:
            marker = re.search(r"(\*{1,3}|†)\s*$", item["name"].strip()) or re.match(r"\s*(\*{1,3}|†)", item["name"])
            clean = finish_item(item, codes, problems, section.title)
            clean["name"] = re.sub(r"\s*(?:\*+|†)+$", "", clean["name"])
            clean["marker"] = marker.group(1) if marker else None
            prices += item["price"] is not None
            check_item(clean, item, section, problems)
            shouted = [l for l in item["lines"][1:] if l.caps and len(re.findall(r"[^\W\d]{3,}", l.text)) >= 2 and l.text not in clean["name"] and not re.search(r"\bor\b|^\W*\+", l.text, re.I)]
            if shouted and learned.caps_mode and item["lines"][0].caps and any(not l.caps for l in item["lines"]) and vocab.squash(shouted[0].text) in vocab.squash(clean["description"] or ""):
                problems.append(f"{section.title}: capitals inside a description: {shouted[0].text[:40]}")
            items.append(clean)
        everything += items
        tail = re.search(r"[\s:–—-]*\b((?:please )?(?:choice|choose|select|pick)\b.*)$", section.title, re.I)
        if tail and tail.start() > 2 and (vocab.heading(section.title[: tail.start()]) or section.instruction and len(section.title[: tail.start()].split()) <= 3):
            section.instruction = section.instruction or tail.group(1)
            section.title = section.title[: tail.start()]
        section.title = re.sub(r"^[IlL]st\b(?= course)", "1st", section.title, flags=re.I)
        title = re.sub(r"\b([1-4]) ?(st|nd|rd|th)\b", lambda m: m.group(1) + m.group(2).lower(), soften_caps(section.title), flags=re.I)
        sections.append({"title": title[:1].upper() + title[1:], "instruction": tidy_instruction(section.instruction), "items": items})
    loose_footnote(menu, everything)
    if prices >= 0.35 * len(everything) and prices >= 3:
        problems.append("a la carte: dishes have their own prices")
    elif prices:
        problems.append(f"{prices} dishes end in a price that is not marked as a supplement")
    if len(sections) < 2 and not getattr(menu, "headless", False):
        problems.append("only one section found")
    if any("\ufffd" in i["name"] + (i["description"] or "") for i in everything):
        problems.append("unreadable characters")
    if len(everything) < 4:
        problems.append("fewer than four dishes")
    if len(everything) > 45:
        problems.append("too long to be a Restaurant Week menu")
    keys = Counter(vocab.squash(i["name"]) for i in everything)
    for section in sections:
        names = Counter(vocab.squash(i["name"]) for i in section["items"])
        if any(count > 1 for count in names.values()):
            problems.append(f"{section['title']}: a dish appears twice")
        if len(section["items"]) > 16:
            problems.append(f"{section['title']}: too many dishes")
        if not section["items"]:
            problems.append(f"{section['title']}: empty")
    for item in everything:
        item.pop("marker")
    notes = []
    extras = []
    if not getattr(menu, "headless", False):
        # Bread or a welcome bite served to everybody, above the first course.
        extras = [l.text for l in getattr(menu, "loose", []) if re.search(r",|\bbread\b|amuse|complimentary", l.text, re.I) and len(l.text) < 90 and re.search(r"[^\W\d]{4}", l.text) and not re.search(r"\bcourse|\bmenu\b|\bny\b|\bweek|choice|choose|select", l.text, re.I) and (l.style in {x.style for s in menu.sections for x in s.lines} or re.search("complimentary", l.text, re.I))]
    for note in extras + menu.notes + drink_notes:
        note = clean_piece(note) if not note.lstrip().startswith("*") else tidy(note)
        note = soften_caps(note)
        if vocab.WEEK.search(note) and not re.search(r"\d", note):
            continue
        if note and note not in notes and re.search(r"[^\W\d]{3}", note):
            notes.append(note)
    return {"sections": sections, "notes": notes}, problems


def tidy_instruction(text):
    if not text:
        return None
    text = re.sub(r"^\W*of (?=\w)", "choice of ", text)
    text = clean_piece(text.strip("()[]| "))
    text = re.sub(r"^\((.*)\)$", r"\1", text)
    if text.count("(") != text.count(")"):
        text = text.replace("(", "").replace(")", "")
    text = soften_caps(text) if not is_caps(text) else text.lower()
    return (text[:1].upper() + text[1:]) or None


def check_item(item, raw, section, problems):
    name = item["name"]
    words = name.split()
    where = section.title
    if not re.search(r"[^\W\d_]{2}", name):
        problems.append(f"{where}: dish without a name: {name!r}")
        return
    if len(words) > 14 or len(name) > 100:
        problems.append(f"{where}: name too long: {name[:60]}")
    if re.search(r"(?:,|\b(?:and|with|or|of|the|&))$", name, re.I):
        problems.append(f"{where}: name looks cut off: {name[:60]}")
    if re.match(r"(?:and|with|or|served|&|,|\))\b", name, re.I):
        problems.append(f"{where}: name starts mid-sentence: {name[:60]}")
    if name.count("(") != name.count(")"):
        problems.append(f"{where}: unbalanced brackets: {name[:60]}")
    if len(item["description"] or "") > 330:
        problems.append(f"{where}: description too long: {name[:50]}")
    if vocab.legal(name) or vocab.CONTACT.search(name):
        problems.append(f"{where}: fine print as a dish: {name[:50]}")
    if re.search(r"\badd\b.*[+$]\s?\d", name, re.I):
        problems.append(f"{where}: an extra inside a name: {name[:60]}")
    if re.search(r"(?<!\+)(?<!\+ )\$\s?(?:30|45|60)\b(?! supp)", f"{name} {item['description'] or ''}"):
        problems.append(f"{where}: menu price inside a dish: {name[:50]}")
    if vocab.WEEK.search(name):
        problems.append(f"{where}: title as a dish: {name[:50]}")
    if vocab.heading(name) == "strong":
        problems.append(f"{where}: heading as a dish: {name[:50]}")
    if re.search(r"(?:^|\s)\S(?:\s\S){3,}(?:\s|$)", name):
        problems.append(f"{where}: letter-spaced name: {name[:50]}")
    if re.search(r"[^\W\d_]*[\ufffd\x00-\x1f]", name):
        problems.append(f"{where}: unreadable characters")
    if re.search(r"\$\s?\d|\+\s?\d", item["description"] or "") and len(re.findall(r"\$\s?\d|\+\s?\d", item["description"])) > 3:
        problems.append(f"{where}: several prices in one description")


# ------------------------------------------------------------------- top level

def menu_title(meals):
    if len(meals) == 1:
        return meals[0].capitalize()
    if meals:
        return " & ".join(m.capitalize() for m in meals)
    return "Restaurant Week menu"


def fill_meta(menu, public, listed):
    """Set title, meal and price; use the site's listing only for gaps."""
    meals = [m for m in ("brunch", "lunch", "dinner") if m in menu.meals]
    printed = []
    for price in menu.prices:
        if price in RW_PRICES and price not in printed:
            printed.append(price)
    meal = meals[0] if len(meals) == 1 else None
    price = printed[0] if len(printed) == 1 else None
    if not printed and len(set(menu.prices)) == 1 and 20 <= menu.prices[0] <= 125:
        price = menu.prices[0]
        printed = [price]
    note = None
    if len(printed) > 1:
        note = clean_piece(next((soften_caps(h) for h in menu.header if len(header_prices(h)) > 1), "")) or " / ".join(f"${p}" for p in printed)
    table = {"lunch": listed.get("lunch") or listed.get("sunday_lunch_brunch"), "brunch": listed.get("sunday_lunch_brunch"), "dinner": listed.get("dinner") or listed.get("sunday_dinner")}
    if not meals and price:
        fits = [m for m in ("lunch", "dinner") if price in (table[m] or [])]
        if len(fits) == 1:
            meal, meals = fits[0], fits
    if not printed and meal and len(table[meal] or []) == 1:
        price, note = table[meal][0], "Price from the NYC Tourism listing"
    offered = {p for prices in listed.values() for p in prices}
    if not printed and not meals and len(offered) == 1:
        price, note = offered.pop(), "Price from the NYC Tourism listing"
        if set(listed) <= {"dinner", "sunday_dinner"}:
            meal, meals = "dinner", ["dinner"]
    if printed and price and meal and table[meal] and price not in table[meal]:
        note = f"NYC Tourism lists {meal} at ${table[meal][0]}"
    return {"title": menu_title(meals), "meal": meal, "price": price, "priceNote": note, **public}


def parse_pages(pages, listed=None, name=""):
    """pages: reading-order lists of Segment/Mark. Returns (menus, problems)."""
    own = vocab.squash(name)
    pages = [[s for s in page if isinstance(s, Mark) or not (own and vocab.squash(s.text) == own)] for page in pages]
    pages = mend_split_words([drop_icons(page) for page in pages])
    correct_scans(pages)
    segments = [s for page in pages for s in page if isinstance(s, Segment)]
    styles = Styles()
    styles.merge_small_caps(segments)
    stream, lines = [], []
    for page in pages:
        for item in page:
            if isinstance(item, Mark):
                stream.append(item)
            elif item.text:
                line = Line(item, styles)
                cut = line.label()
                parts = [line]
                if cut:
                    parts = [Line(Segment(words, item.page), styles) for words in (item.words[:cut], item.words[cut:])]
                    for part in parts:
                        part.flow = item.flow
                stream += parts
                lines += parts
    if not lines:
        return [], ["no readable text"]
    openers = Counter(l.style for l in lines)
    for line in lines:
        # "petit" in a script face before a name in the usual dish style.
        if len(line.runs) > 1 and len(line.runs[0][1]) == 1 and openers[line.style] <= 2 and openers[line.runs[1][0]] >= 5 and not vocab.heading(line.runs[0][1][0]):
            line.absorb()
    codes = codes_for([l.text for l in lines])
    menus, _dropped = split_menus(stream, HeadingStyles(lines), styles)
    problems, result, seen = order_problems(menus), [], []
    known = {vocab.squash(l.text) for l in lines}
    covers = {}
    dishes_on = {l.page for m in menus for s in m.sections for l in s.lines}
    for line in lines:
        if line.page not in dishes_on and vocab.meals(line.text):
            covers.setdefault(line.page, (vocab.meals(line.text), header_prices(line.text)))
    homes = [{l.page for s in m.sections for l in s.lines} for m in menus]
    if menus and not any(m.meals for m in menus) and all(len(h) == 1 and max(h) + 1 in covers for h in homes):
        for menu, home in zip(menus, homes):  # each cover follows its menu
            menu.meals, menu.prices = list(covers[max(home) + 1][0]), menu.prices or list(covers[max(home) + 1][1])
    for menu in menus:
        public, issues = assemble(menu, codes, known)
        if public is None:
            continue
        key = (tuple(menu.meals), tuple(vocab.squash(i["name"]) for s in public["sections"] for i in s["items"]))
        if any(key[0] == other[0] and (key[1] == other[1] or SequenceMatcher(None, " ".join(key[1]), " ".join(other[1]), False).ratio() > 0.94) for other in seen):
            continue
        seen.append(key)
        problems += issues
        result.append(fill_meta(menu, public, listed or {}))
    if not result:
        problems.append("no menu sections found")
    return result, problems


def near_word(word, options):
    """The one option that differs from `word` by a single letter, if any."""
    found = [o for o in options if len(o) == len(word) and sum(a != b for a, b in zip(o, word)) == 1]
    return found[0] if len(found) == 1 else None


def correct_scans(pages):
    """Fix one-letter OCR slips that the page itself contradicts:
    "BRANZING / seared branzino" and the heading "DOLGI"."""
    for page in pages:
        lines = [s for s in page if isinstance(s, Segment)]
        for number, line in enumerate(lines):
            if line.words[0].style[0] != "ocr":
                continue
            if len(line.words) == 1 and not vocab.heading(line.text):
                fixed = near_word(vocab.fold(line.text), HEADINGS)
                if fixed:
                    line.words[0].text = fixed.upper() if line.text.isupper() else fixed.capitalize()
                    continue
            around = [w for other in lines[number + 1: number + 2] for w in re.findall(r"[a-z]{7,}", vocab.fold(other.text))]
            for word in line.words:
                plain = vocab.fold(word.text)
                if len(plain) >= 7 and plain.isalpha() and plain not in around:
                    fixed = near_word(plain, around)
                    if fixed:
                        word.text = fixed.upper() if word.text.isupper() else fixed.capitalize()


HEADINGS = {"dolci", "antipasti", "secondi", "dessert", "desserts", "appetizer", "appetizers", "entree", "entrees", "starters", "mains", "piatti", "contorni"}


def drop_icons(page):
    """Remove a symbol-font bullet that reads as one letter ("u BACON")."""
    leads = Counter(s.words[0].text for s in page if isinstance(s, Segment) and len(s.words) > 1)
    singles = {t for t, n in leads.items() if n >= 3 and re.fullmatch(r"[b-hj-zB-HJ-Z]", t)}
    if singles:
        fonts = {t: {s.words[0].style for s in page if isinstance(s, Segment) and s.words and s.words[0].text == t} for t in singles}
        others = Counter(w.style for s in page if isinstance(s, Segment) for w in s.words if len(w.text) > 2)
        for segment in page:
            if isinstance(segment, Segment) and len(segment.words) > 1 and segment.words[0].text in singles and not any(others[f] for f in fonts[segment.words[0].text]):
                segment.words = segment.words[1:]
    return page


def plain_text(pages):
    """Readable fallback: one line per printed line, blank lines at gaps."""
    out, previous = [], None
    for page in pages:
        for item in page:
            if isinstance(item, Mark):
                if out and out[-1]:
                    out.append("")
                previous = None
                continue
            text = item.text
            if not text or vocab.separator(text) and not re.search(r"\w", text):
                continue
            if previous is not None and (item.page != previous.page or item.y - previous.y > 1.9 * max(item.size, previous.size) or vocab.heading(text) == "strong") and out and out[-1]:
                out.append("")
            out.append(soften_caps(text))
            previous = item
    lines, last = [], None
    for text in out:
        if text != last or not text:
            lines.append(text)
        last = text
    return "\n".join(lines).strip()
