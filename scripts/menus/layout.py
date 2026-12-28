"""Turn positioned glyphs (or OCR words) into lines in reading order.

Works from geometry only, so columns are read one at a time instead of being
interleaved. Standard library only: the tests run on any Python 3.9+.
"""
import re
import unicodedata
from statistics import median

from . import words as vocab


class Word:
    __slots__ = ("text", "x0", "x1", "y", "size", "style")

    def __init__(self, text, x0, x1, y, size, style):
        self.text, self.x0, self.x1, self.y, self.size, self.style = text, x0, x1, y, size, style


class Segment:
    """Words on one baseline with no column-sized gap between them."""

    def __init__(self, words, page=0):
        self.words = words
        self.page = page
        self.flow = None  # id of the column this line was read from
        self.detached = False  # a wide gap was closed to make this line

    x0 = property(lambda self: min(w.x0 for w in self.words))
    x1 = property(lambda self: max(w.x1 for w in self.words))
    main = property(lambda self: max(self.words, key=lambda w: len(w.text)))
    size = property(lambda self: self.main.size)
    y = property(lambda self: self.main.y)
    centre = property(lambda self: (self.x0 + self.x1) / 2)
    text = property(lambda self: tidy(" ".join(w.text for w in self.words)))

    def __repr__(self):
        return f"<{self.text!r} x={self.x0:.0f}-{self.x1:.0f} y={self.y:.0f}>"


class Mark:
    """Start of a column (index) or end of a column group (index None)."""

    def __init__(self, group, index):
        self.group, self.index = group, index


LIGATURES = {"\u24cb": "(V)", "\u24bc": "(G)", "\u24c3": "(N)", "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl", "\u00ad": "", "\u200b": "", "\ufeff": "", "\u2019": "’", "\ufffe": "-", "\x02": "-"}


def tidy(text):
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r" ([,;.!?)\]])(?=\s|$|[,)])", r"\1", text)
    text = re.sub(r"([(\[]) ", r"\1", text)
    text = re.sub(r"(?<=[^\W\d_]{3})& (?=\w)", " & ", text)
    return text


def clean_char(character):
    character = LIGATURES.get(character, character)
    if len(character) == 1 and ("\u0530" <= character <= "\u058f" or character not in "\t\n\r" and unicodedata.category(character) in ("Cc", "Co", "Cn")):
        return "\ufffd"  # a drawn glyph with no usable letter; OCR may supply it
    if len(character) == 1 and (unicodedata.category(character) in ("Cc", "Cf", "Co", "Cn")):
        return " "
    return character


def drop_duplicate_glyphs(chars):
    """Remove second copies of text drawn twice for a shadow or bold effect."""
    grid, kept = {}, []
    for index, char in enumerate(chars):
        before = chars[index - 1] if index else None
        # A "ff" or "tt" ligature is reported as two letters in one box.
        if before and before[0] == char[0] and char[0] in "ftsS" and before[1] == char[1] and before[3] == char[3] and before[14] == char[14] and not (index > 2 and chars[index - 2][0] == chars[index - 3][0]):
            kept.append(char)
            continue
        letter, x0, x1, size = char[0], char[1], char[3], char[4] - char[2]
        if not letter.strip():
            kept.append(char)
            continue
        cell = (round(x0 / 3), round(char[14] / 3))
        tolerance = max(0.6, 0.16 * size)
        double = False
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-1, 0, 1):
                for other in grid.get((cell[0] + dx, cell[1] + dy, letter), ()):
                    if abs(other[1] - x0) < min(tolerance, 0.55 * max(x1 - x0, 1)) and abs(other[14] - char[14]) < tolerance and abs((other[4] - other[2]) - size) < 0.15 * size:
                        double = True
        if not double:
            grid.setdefault((*cell, letter), []).append(char)
            kept.append(char)
    return kept


def respace(tokens):
    """Rebuild words from single letters: [(text, x0, x1)] -> [[indexes]].

    "N YC R E S TA U R A N T" is one letter-spaced heading. Letter gaps are
    even, word gaps are clearly wider, so split at the largest jump.
    """
    gaps = [b[1] - a[2] for a, b in zip(tokens, tokens[1:])]
    if not gaps:
        return [list(range(len(tokens)))]
    ordered = sorted(gaps)
    typical = ordered[len(ordered) // 3]
    size = median([t[2] - t[1] for t in tokens]) or 1
    limit = typical + max(0.35 * size, 0.6 * abs(typical))
    # Prefer a clean valley between letter gaps and word gaps when there is one.
    jumps = [(b - a, (a + b) / 2) for a, b in zip(ordered, ordered[1:]) if a >= typical]
    if jumps:
        jump, middle = max(jumps)
        if jump > 0.2 * size:
            limit = middle
    groups = [[0]]
    for index, gap in enumerate(gaps, 1):
        if gap > limit:
            groups.append([])
        groups[-1].append(index)
    return groups


def looks_letter_spaced(texts):
    letters = [t for t in texts if re.search(r"\w", t)]
    short = [t for t in letters if len(re.sub(r"\W", "", t)) == 1 and not t.isdigit()]
    if len(letters) >= 4 and len(short) >= 0.5 * len(letters):
        return True
    run = best = 0
    for text in letters:
        run = run + 1 if len(text) <= 2 else 0
        best = max(best, run)
    return best >= 5 and len(short) >= 3


def words_from_glyphs(page):
    fonts = page["fonts"]
    width, height = page["width"], page["height"]
    chars = []
    everything = page["chars"]

    def level(index):
        """A slanted letter whose neighbour stands on the same baseline is
        artificial italics, not rotated text."""
        near = [everything[i] for i in (index - 1, index + 1) if 0 <= i < len(everything)]
        return any(o[11] == everything[index][11] and abs(o[14] - everything[index][14]) < 0.05 and 0 < abs(o[1] - everything[index][1]) < 40 for o in near)

    for index, char in enumerate(everything):
        if char[9] == 0 or char[10] == 3 or char[15] <= 10:
            continue
        if char[3] < 0 or char[1] > width or char[14] < 0 or char[2] > height:
            continue
        slant = min(char[11] % 6.283, 6.283 - char[11] % 6.283)
        if slant > 0.15 and not (slant < 0.4 and level(index)):
            continue
        chars.append(char)
    chars = drop_duplicate_glyphs(chars)
    order = {id(char): index for index, char in enumerate(chars)}
    lines = []
    for char in sorted(chars, key=lambda c: c[14]):
        size = max(char[4] - char[2], 1) / 1.2
        for line in reversed(lines[-6:]):
            if abs(line["y"] - char[14]) < min(0.12 * size, 1.2):
                line["chars"].append(char)
                break
        else:
            lines.append({"y": char[14], "chars": [char]})
    result = []
    for line in lines:
        glyphs = sorted(line["chars"], key=lambda c: (c[1], c[3]))
        for i in range(len(glyphs) - 1):
            # Swash and kerned letters overlap: trust the file's own order there.
            a, b = glyphs[i], glyphs[i + 1]
            if 0 < order[id(a)] - order[id(b)] <= 2 and b[1] - a[1] < 0.3 * (a[4] - a[2]):
                glyphs[i], glyphs[i + 1] = b, a
        groups, spaced = [], False
        previous = None
        # Letter-spacing in use on this line; a word space must exceed it.
        solid = [g for g in glyphs if g[0].strip()]
        steps = sorted(b[1] - a[3] for a, b in zip(solid, solid[1:]) if abs(b[1] - a[3]) < 0.8 * (a[4] - a[2]) and a[7] == b[7])
        tracking = max(0, steps[len(steps) // 2]) if steps else 0
        for glyph in glyphs:
            letter = clean_char(glyph[0])
            if not letter.strip():
                if letter:
                    spaced = True
                continue
            size = max(glyph[4] - glyph[2], 1) / 1.2
            if previous is None:
                groups.append([glyph])
            else:
                gap = glyph[1] - previous[3]
                if gap > 1.6 * size or gap < -3 * size:
                    groups.append([glyph])
                elif spaced and glyph[12] - previous[13] > -0.1 * size or gap - tracking > 0.14 * size and glyph[12] - previous[13] - tracking > 0.14 * size:
                    groups.append([glyph])
                else:
                    groups[-1].append(glyph)
            spaced, previous = False, glyph
        # Repair letter-spacing inside each stretch without a column gap.
        stretches = []
        for group in groups:
            size = (group[0][4] - group[0][2]) / 1.2
            if stretches and group[0][1] - stretches[-1][-1][-1][3] <= 2.2 * size:
                stretches[-1].append(group)
            else:
                stretches.append([group])
        for stretch in stretches:
            texts = ["".join(clean_char(g[0]) for g in group) for group in stretch]
            if looks_letter_spaced(texts):
                flat = [g for group in stretch for g in group]
                boxes = [(g[0], g[12] if g[13] > g[12] else g[1], g[13] if g[13] > g[12] else g[3]) for g in flat]
                stretch = [[flat[i] for i in indexes] for indexes in respace(boxes)]
            for group in stretch:
                result.append(make_word(group, fonts))
    return result


def make_word(group, fonts):
    letters = "".join(clean_char(g[0]) for g in group)
    sizes = [(g[4] - g[2]) / 1.2 for g in group]
    lead = max(group, key=lambda g: (g[0].isalnum(), g[4] - g[2]))
    name, weight, _flags = fonts[lead[7]]
    name = re.sub(r"^[A-Z]{6}\+", "", name)
    if re.search(r"dingbat|wingding|webding|symbol|ornament", name, re.I) and len(letters) == 1 and letters.isalpha():
        letters = "•"
    points = max(g[16] for g in group) if len(lead) > 16 else 0
    style = (name or f"w{weight}", points if points > 2 else max(sizes), lead[8], lead[10] in (1, 2))
    return Word(letters, min(g[1] for g in group), max(g[3] for g in group), lead[14], max(sizes), style)


def advance(text):
    """Rough width of a text in ems, for a plain typeface."""
    total = 0
    for c in vocab.fold(text) if not text.isupper() else text:
        total += 0.25 if c in "ijlI.,:;'|!()[] -" else 0.31 if c in "ftr" else 0.8 if c in "mwMW" else 0.68 if c.isupper() else 0.95 if ord(c) > 0x2E80 else 0.52
    return total or 1


def ocr_scales(page, ocr):
    """Font scale and smoothed size per OCR line.

    OCR box heights jump about with the letters in a line; the width of a line
    against the width its letters should have is a far steadier measure.
    """
    width, height = page["width"], page["height"]
    raw = []
    for line in ocr["lines"]:
        box = line["box"]
        ink = next((w[5] for w in line["words"] if len(w) > 5), 0)
        raw.append(((box[2] - box[0]) * width / advance(line["text"]), (box[3] - box[1]) * height / 1.25, line["text"].isupper(), ink))
    near = lambda a, b: all(abs(((a >> s) & 255) - ((b >> s) & 255)) < 70 for s in (0, 8, 16))
    return [(scale, median([h for s, h, u, i in raw if u == upper and abs(s - scale) < 0.08 * scale and near(i, ink)] or [size])) for scale, size, upper, ink in raw]


def words_from_ocr(page, ocr):
    width, height = page["width"], page["height"]
    result = []
    scales = {id(line): found for line, found in zip(ocr["lines"], ocr_scales(page, ocr))}
    for line in ocr["lines"]:
        if line["confidence"] < 0.3 and len(line["text"]) < 3:
            continue
        box = line["box"]
        base = box[3] * height - 0.22 * (box[3] - box[1]) * height
        scale, size = scales[id(line)]
        inks = [w[5] for w in line["words"] if len(w) > 5]
        for word in line["words"]:
            ink = word[5] if len(word) > 5 else (inks or [0])[0]
            result.append(Word(clean_ocr(word[0]), word[1] * width, word[3] * width, base, size, ("ocr", scale, ink, False)))
    return [w for w in result if w.text]


def clean_ocr(text):
    return re.sub(r"^[•·◆♦*]+$", "•", text).replace("''", '"')


def fix_spacing_with_ocr(segments, ocr, page):
    """Use OCR only to decide where spaces go when letters agree exactly."""
    if not ocr:
        return
    spoken = [vocab.squash(w) for line in ocr["lines"] for w in line["text"].split()]
    known = set(spoken)
    for segment in segments:
        texts = [w.text for w in segment.words]
        if any(len(t) >= 8 and vocab.squash(t) not in known for t in texts):
            segment.words = [part for word in segment.words for part in split_joined(word, spoken, known, ocr)]
            texts = [w.text for w in segment.words]
        for line in ocr["lines"]:
            if abs(line["box"][3] * page["height"] - segment.y) > 1.2 * segment.size:
                continue
            model = matching_words(line["text"].split(), vocab.squash("".join(texts)))
            respaced = split_like("".join(texts), model) if model else None
            if respaced and [vocab.squash(t) for t in respaced if vocab.squash(t)] != [vocab.squash(t) for t in texts if vocab.squash(t)] and max(map(len, respaced)) < 17:
                first = max(segment.words, key=lambda w: len(w.text))
                step = (segment.x1 - segment.x0) / max(1, sum(map(len, respaced)))
                at, new = segment.x0, []
                for text in respaced:
                    new.append(Word(text, at, at + step * len(text), first.y, first.size, first.style))
                    at += step * len(text)
                segment.words = new
                break


def repair_meal_words(segments, ocr, page):
    """"UNCH MENU" where the L is a drawing: take the meal word from OCR."""
    seen = [(w[0], w[1] * page["width"], w[4] * page["height"]) for l in (ocr or {"lines": []})["lines"] for w in l["words"] if vocab.meals(w[0])]
    for segment in segments:
        for word in segment.words:
            for text, x0, y1 in seen:
                want, got = vocab.squash(text), vocab.squash(word.text)
                if len(got) >= 3 and got != want and len(want) - len(got) in (1, 2) and want.endswith(got) and abs(word.y - y1) < 1.5 * word.size:
                    word.text = text


def repair_unknown(segments, ocr, page):
    """Fill glyphs that have no letter code from OCR of the same word."""
    for segment in segments:
        for word in segment.words:
            if "\ufffd" not in word.text:
                continue
            if not re.sub(r"[\ufffd\W]", "", word.text):
                word.text = "•"
                continue
            pattern = re.compile(r"(\S{1,3})\s?".join(re.escape(p) for p in word.text.split("\ufffd")), re.I)
            lines = sorted((ocr or {"lines": []})["lines"], key=lambda l: abs(l["box"][3] * page["height"] - segment.y))
            for line in lines[:4]:
                match = pattern.search(line["text"])
                if match:
                    word.text = "".join(a + b for a, b in zip(word.text.split("\ufffd"), list(match.groups()) + [""]))
                    word.text = re.sub(r"(\d)(?=supp)", r"\1 ", word.text, flags=re.I)
                    break


def restore_amounts(segments, ocr, page):
    """Add "+5" drawn as a shape after a dish name that is real text."""
    names = {}
    for segment in segments:
        names.setdefault(vocab.squash(segment.text), []).append(segment)
    for line in (ocr or {"lines": []})["lines"]:
        match = re.match(r"(.*[^\W\d].*?)\s*(\+\s?\$?[1-9]\d?)\)?$", line["text"])
        if not match or line["confidence"] < 0.4 or len(line["text"]) > 60:
            continue
        rows = [s for s in names.get(vocab.squash(match.group(1)), []) if abs(s.y - line["box"][3] * page["height"]) < 1.2 * s.size]
        if len(rows) == 1 and not re.search(r"\+\s?\$?\d", rows[0].text):
            last = rows[0].words[-1]
            right = line["box"][2] * page["width"]
            nearby = [s for s in segments if s is not rows[0] and abs(s.y - last.y) < 0.5 * last.size and s.x0 < right + last.size and s.x1 > last.x1]
            if not nearby:
                rows[0].words = rows[0].words + [Word(match.group(2).replace(" ", ""), last.x1 + 0.3 * last.size, max(right, last.x1 + last.size), last.y, last.size, last.style)]


def split_joined(word, spoken, known, ocr):
    """"choiceofone" -> three words, when OCR read exactly those letters."""
    want = vocab.squash(word.text)
    if len(want) < 8 or want in known:
        return [word]
    for start in range(len(spoken)):
        if not spoken[start] or not want.startswith(spoken[start]):
            continue
        end, got = start, ""
        while end < len(spoken) and len(got) < len(want):
            got += spoken[end]
            end += 1
        if got == want and end - start > 1:
            words = [w for line in ocr["lines"] for w in line["text"].split()]
            pieces = split_like(word.text, " ".join(words[start:end]))
            if pieces:
                step = (word.x1 - word.x0) / len(word.text)
                out, at = [], word.x0
                for piece in pieces:
                    out.append(Word(piece, at, at + step * len(piece), word.y, word.size, word.style))
                    at += step * len(piece)
                return out
    return [word]


def add_drawn_text(segments, ocr, page, number):
    """Add OCR lines for text drawn as shapes, where the PDF has no letters."""
    if not ocr:
        return segments
    height, width = page["height"], page["width"]
    extra, unnamed = {"lines": []}, []
    if segments:
        starts, stops = sorted(s.x0 for s in segments), sorted(s.x1 for s in segments)
        left, right = starts[len(starts) // 20], stops[-1 - len(stops) // 20]
        usual = median(s.size for s in segments)
    for line in ocr["lines"]:
        x0, y0, x1, y1 = line["box"]
        if line["confidence"] < 0.5 or len(re.findall(r"[^\W_]", line["text"])) < 3:
            continue
        x0, x1, y0, y1 = x0 * width, x1 * width, y0 * height, y1 * height
        covered = sum(max(0, min(w.x1, x1) - max(w.x0, x0)) for s in segments for w in s.words if y0 - 0.1 * (y1 - y0) < w.y - 0.3 * w.size < y1 + 0.1 * (y1 - y0))
        if segments:
            middle, tall = (x0 + x1) / 2, (y1 - y0) / 1.25
            named = vocab.heading(line["text"]) == "strong" or vocab.meals(line["text"])
            if not named:
                unnamed.append(line)
            if not named and (not left < middle < right or not 0.6 * usual < tall < 2.5 * usual):
                continue
        if not vocab.meals(line["text"]) and vocab.WEEK.search(line["text"]) or not vocab.meals(line["text"]) and vocab.DATES.search(line["text"]) or re.match(r"\W*nyc\b", line["text"], re.I) or not vocab.meals(line["text"]) and re.fullmatch(r"\W*(?:nyc|week|restaurant|summer|winter|\d+)\W*", line["text"], re.I):
            continue  # a printed badge
        if covered < 0.12 * (x1 - x0) and (y1 - y0) < 0.2 * height:
            extra["lines"].append(line)
    if segments and sum(line in unnamed for line in extra["lines"]) < 3:
        # One or two stray words are a logo or watermark, not lost dishes.
        extra["lines"] = [line for line in extra["lines"] if line not in unnamed]
    return segments + build_segments(words_from_ocr(page, extra), number)


def garbled_lines(segments, ocr):
    """Count lines whose letters are not what the page shows."""
    if not ocr:
        return 0
    seen = vocab.squash(" ".join(l["text"] for l in ocr["lines"]))
    count = 0
    for segment in segments:
        tokens = re.findall(r"[^\W\d_]{4,}", vocab.latin_only(segment.text))
        if len(tokens) >= 4 and sum(vocab.squash(t) in seen for t in tokens) < 0.4 * len(tokens):
            count += 1
    return count


def matching_words(tokens, want):
    """The run of OCR words that spells exactly `want`, or None."""
    solid = [vocab.squash(t) for t in tokens]
    for start in range(len(tokens)):
        got, end = "", start
        while end < len(tokens) and len(got) < len(want):
            got += solid[end]
            end += 1
        if got == want and want:
            return " ".join(tokens[start:end])
    return None


def split_like(solid, model):
    """Split `solid` where `model` has spaces; None when the letters differ."""
    pieces, at = [], 0
    for token in model.split():
        while at < len(solid) and solid[at] in "&|/–—+" and vocab.squash(token):
            pieces.append(solid[at])  # keep free-standing signs apart
            at += 1
        want, start, got = vocab.squash(token), at, ""
        while at < len(solid) and (len(got) < len(want) or not vocab.squash(solid[at])):
            got += vocab.squash(solid[at])
            at += 1
        if got != want:
            return None
        if solid[start:at]:
            pieces.append(solid[start:at])
    if at < len(solid):
        return None
    return pieces


def rows_of(segments):
    rows = []
    for segment in sorted(segments, key=lambda s: (s.y, s.x0)):
        for row in reversed(rows[-4:]):
            anchor = row[0]
            near = 0.38 * min(anchor.size, segment.size) if min(anchor.size, segment.size) > 0.6 * max(anchor.size, segment.size) else 0.45 * max(anchor.size, segment.size)
            if abs(anchor.y - segment.y) <= near and all(segment.x0 >= s.x1 - 0.3 * segment.size or segment.x1 <= s.x0 + 0.3 * segment.size for s in row):
                row.append(segment)
                break
        else:
            rows.append([segment])
    for row in rows:
        row.sort(key=lambda s: s.x0)
    return sorted(rows, key=lambda r: min(s.y for s in r))


def build_segments(words, page_number=0, gap_limit=1.45):
    """Join words into segments, splitting at column-sized gaps."""
    lines = rows_of([Segment([w], page_number) for w in words])
    segments = []
    wide = [(a.x1, b.x0) for row in lines for a, b in zip(row, row[1:]) if b.x0 - a.x1 > gap_limit * max(a.size, b.size)]
    spaces = sorted(b.x0 - a.x1 for row in lines for a, b in zip(row, row[1:]) if 0 < b.x0 - a.x1 < 0.8 * a.size)
    space = spaces[len(spaces) // 2] if spaces else 0
    for row in lines:
        current = None
        for piece in row:
            word = piece.words[0]
            if current:
                last = current[-1]
                gap = word.x0 - last.x1
                size = max(word.size, last.size)
                same = word.style[0] == last.style[0]
                shared = gap > max(0.7 * size, 2.4 * space) and sum(1 for a, b in wide if min(b, word.x0) - max(a, last.x1) > 0.5 * gap) >= 3
                if gap <= size * (gap_limit if same else 1.1) and not shared:
                    current.append(word)
                    continue
                segments.append(Segment(current, page_number))
            current = [word]
        segments.append(Segment(current, page_number))
    return [s for s in segments if s.text]


def free_gaps(row, low, high):
    gaps, at = [], low
    for segment in row:
        if segment.x0 > at:
            gaps.append((at, segment.x0))
        at = max(at, segment.x1)
    if high > at:
        gaps.append((at, high))
    return gaps


def overlap(first, second, minimum):
    result = []
    for a in first:
        for b in second:
            low, high = max(a[0], b[0]), min(a[1], b[1])
            if high - low >= minimum:
                result.append((low, high))
    return result


class Reader:
    def __init__(self):
        self.groups = 0

    def read(self, segments, depth=0):
        """Return Segments and Marks in reading order."""
        rows = rows_of(segments)
        out, index = [], 0
        while index < len(rows):
            row = rows[index]
            if len(row) == 1 and depth <= 5:
                found = self.staggered(rows, index)
                if found:
                    columns, end = found
                    out.extend(self.arrange(columns, end - index, depth))
                    index = end
                    continue
            if len(row) < 2 or depth > 5:
                out.append(self.join(row))
                index += 1
                continue
            size = median(s.size for s in row)
            low, high = min(s.x0 for s in segments), max(s.x1 for s in segments)
            gutters = [(a.x1, b.x0) for a, b in zip(row, row[1:])]
            end = index + 1
            while end < len(rows):
                other = rows[end]
                band_low = min(s.x0 for r in rows[index:end] for s in r)
                band_high = max(s.x1 for r in rows[index:end] for s in r)
                if len(other) == 1 and self.centred(other[0], band_low, band_high) and not self.continues(rows[index:end], other[0]):
                    break
                left = overlap(gutters, free_gaps(other, low, high), 0.7 * size)
                if not left and self.spills(rows, index, end, gutters):
                    end += 1
                    continue
                if not left:
                    break
                gutters, end = left, end + 1
            columns, end = self.trim(rows, index, end, gutters)
            before = []
            while out and isinstance(out[-1], Segment) and len(columns) > 1:
                last = out[-1]
                slot = self.slot(last, gutters)
                aligned = slot is not None and sum(abs(s.x0 - last.x0) < 0.3 * last.size for s in columns[slot]) >= 2
                middling = self.centred(last, low, high) or self.centred(last, min(s.x0 for c in columns for s in c), max(s.x1 for c in columns for s in c))
                if slot in (None, 0) or middling and not aligned or not self.touches(last, columns[slot] + before):
                    break
                before.append(out.pop())
            for segment in before:
                columns[self.slot(segment, gutters)].append(segment)
            out.extend(self.arrange(columns, end - index, depth))
            index = end
        return out

    @staticmethod
    def staggered(rows, start):
        """Two columns whose lines never share a baseline."""
        first = rows[start][0]
        other = next((r[0] for r in rows[start + 1:start + 4] if len(r) == 1 and (r[0].x0 > first.x1 + 2 * first.size or r[0].x1 < first.x0 - 2 * first.size)), None)
        if other is None:
            return None
        low, high = min(first.x1, other.x1), max(first.x0, other.x0)
        sides, switches, end, previous = ([], []), 0, start, None
        while end < len(rows):
            for segment in rows[end]:
                if segment.x1 < high and (segment.x0 < low):
                    low, side = max(low, segment.x1), 0
                elif segment.x0 > low:
                    high, side = min(high, segment.x0), 1
                else:
                    side = None
                if side is None or high - low < 1.2 * segment.size:
                    side = None
                    break
                sides[side].append(segment)
                switches += previous is not None and side != previous
                previous = side
            if side is None:
                break
            end += 1
        sides = tuple([s for s in column if any(s in r for r in rows[start:end])] for column in sides)
        if min(map(len, sides)) < 5 or switches < 6:
            return None
        return list(sides), end

    @staticmethod
    def spills(rows, start, number, gutters):
        """A long line of the left column that runs under the right column."""
        row = rows[number]
        if len(row) != 1 or vocab.heading(row[0].text):
            return False
        line, first = row[0], min(gutters)
        aligned = sum(1 for r in rows[start:number] for s in r if abs(s.x0 - line.x0) < 0.3 * line.size and s.x1 <= first[1])
        resumes = any(len(r) > 1 and overlap(gutters, free_gaps(r, 0, 1e6), 0.5 * line.size) for r in rows[number + 1:number + 5])
        return aligned >= 3 and resumes and line.x0 < first[0] and line.y - rows[number - 1][0].y < 1.7 * line.size

    @staticmethod
    def touches(segment, column):
        below = [s.y for s in column if s.y > segment.y]
        return bool(below) and min(below) - segment.y < 4 * segment.size

    @staticmethod
    def centred(segment, low, high):
        width = high - low
        return abs(segment.centre - (low + high) / 2) < 0.035 * width

    @staticmethod
    def continues(rows, segment):
        """True for a wrapped line right under a cell that sits mid-band."""
        for row in reversed(rows[-3:]):
            for cell in row:
                if cell.x0 < segment.x1 and cell.x1 > segment.x0:
                    return len(row) > 2 and abs(cell.centre - segment.centre) < 0.5 * segment.size and segment.y - cell.y < 1.5 * segment.size and not vocab.heading(segment.text)
        return False

    @staticmethod
    def slot(segment, gutters):
        ordered = sorted(gutters)
        for index, (a, b) in enumerate(ordered):
            if segment.x1 <= b + 0.1 and segment.x0 < a + 0.1 or segment.x1 <= (a + b) / 2:
                return index
            if segment.x0 < a:
                return None
        return len(ordered)

    def trim(self, rows, start, end, gutters):
        """Drop trailing one-sided rows unless they belong to a column."""
        count = len(gutters) + 1
        columns = [[] for _ in range(count)]

        def place(row):
            for segment in row:
                slot = self.slot(segment, gutters)
                columns[slot if slot is not None else 0].append(segment)

        last = start
        for number in range(start, end):
            if len({self.slot(s, gutters) for s in rows[number]}) > 1:
                last = number
        for number in range(start, last + 1):
            place(rows[number])
        headed = [any(vocab.heading(s.text) for s in column) for column in columns]
        stop = last + 1
        for number in range(last + 1, end):
            segment = rows[number][0]
            slot = self.slot(segment, gutters)
            above = [s for s in columns[slot or 0] if s.y < segment.y]
            gap = segment.y - max((s.y for s in above), default=-1e9)
            wrapped = gap <= 1.75 * segment.size and not vocab.heading(segment.text)
            newspaper = any(headed[1:]) and gap < 5 * segment.size
            if not (wrapped or newspaper):
                break
            place(rows[number])
            stop = number + 1
        return columns, stop

    def join(self, row):
        words = [w for s in row for w in s.words]
        segment = Segment(words, row[0].page)
        segment.detached = len(row) > 1
        return segment

    def merge_rows(self, columns):
        out = []
        for row in rows_of([s for c in columns for s in c]):
            out.append(self.join(row))
        return out

    def arrange(self, columns, height, depth):
        columns = [c for c in columns if c and not (len(columns) > 2 and all(vocab.separator(s.text) for s in c))]
        if len(columns) < 2:
            return self.read(columns[0], depth + 1) if columns else []
        # A column of prices belongs to the dishes on its left.
        price_like = [all(vocab.is_price_only(s.text) for s in c) for c in columns]
        for index in range(len(columns) - 1, 0, -1):
            if price_like[index] and not price_like[index - 1]:
                columns[index - 1:index + 1] = [self.attach_prices(columns[index - 1], columns[index])]
                price_like[index - 1:index + 1] = [False]
        if len(columns) == 1:
            return self.read(columns[0], depth + 1)
        if price_like[0] and len(columns) == 2 and all(vocab.is_marker(s.text) for s in columns[0]):
            return self.merge_rows(columns)
        first = columns[0]
        label = lambda s: vocab.heading(s.text) or vocab.instruction(s.text) or vocab.is_marker(s.text) or vocab.separator(s.text)
        if len(columns) == 2:
            for side, other in ((0, 1), (1, 0)):
                if all(label(s) for s in columns[side]):
                    has_heading = any(vocab.heading(s.text) for s in columns[other])
                    marker = all(vocab.is_marker(s.text) for s in columns[side])
                    if marker and side == 0:
                        return self.merge_rows(columns)
                    if side == 0 and not has_heading or side == 0 and all(vocab.instruction(s.text) for s in first):
                        return self.beside(columns[side], columns[other], depth)
                    if side == 1 and all(vocab.instruction(s.text) for s in columns[1]):
                        return self.merge_rows(columns)
            if self.is_table(*columns):
                return self.table(*columns)
            if height == 1 and len(first) == 1 and len(columns[1]) == 1:
                a, b = first[0], columns[1][0]
                if vocab.meals(a.text) or vocab.meals(b.text):
                    if not (vocab.meals(a.text) and vocab.meals(b.text)):
                        return [self.join([a, b])]
        self.groups += 1
        group, out = self.groups, []
        for index, column in enumerate(columns):
            out.append(Mark(group, index))
            inner = self.read(column, depth + 1)
            for piece in inner:
                if isinstance(piece, Segment) and piece.flow is None:
                    piece.flow = (group, index)
            out.extend(inner)
        out.append(Mark(group, None))
        return out

    @staticmethod
    def attach_prices(dishes, prices):
        for price in prices:
            target = min(dishes, key=lambda s: (abs(s.y - price.y), s.x0 * -1))
            if abs(target.y - price.y) < 0.6 * max(target.size, price.size):
                target.words = target.words + price.words
                target.detached = True
            else:
                dishes = dishes + [price]
        return dishes

    def beside(self, labels, body, depth):
        """Headings in the margin: each one opens at its own height."""
        out = []
        marks = sorted(labels, key=lambda s: s.y)
        previous = -1e9
        cuts = []
        for label in marks:
            if vocab.heading(label.text) or not cuts:
                tops = [s.y for s in body if s.y >= label.y - 0.75 * max(label.size, s.size)]
                cuts.append((min(tops) if tops else label.y, [label]))
            else:
                cuts[-1][1].append(label)
        for number, (top, group) in enumerate(cuts):
            if number == 0:
                out.extend(self.read([s for s in body if s.y < top - 0.01], depth + 1))
            bottom = cuts[number + 1][0] if number + 1 < len(cuts) else 1e9
            chunk = [s for s in body if top - 0.01 <= s.y < bottom - 0.01]
            if not vocab.heading(group[0].text) and chunk:
                out.extend([chunk[0]] + group)
                chunk = chunk[1:]
            else:
                out.extend(group)
            out.extend(self.read(chunk, depth + 1))
        return out

    @staticmethod
    def is_table(left, right):
        """Name in one column, its description beside it in another style."""
        if len(right) < 2 or any(vocab.heading(s.text) for s in left + right):
            return False
        shared = sum(1 for r in right if any(abs(r.y - l.y) < 0.5 * max(l.size, r.size) for l in left))
        if shared < 0.7 * len(right):
            return False
        styles = lambda column: {(s.words[0].style[0], round(s.words[0].size), s.words[0].style[2]) for s in column}
        return not styles(left) & styles(right) and shared >= 0.7 * len(left)

    def table(self, left, right):
        out = []
        for name in sorted(left, key=lambda s: s.y):
            near = [r for r in right if abs(r.y - name.y) < 0.5 * max(name.size, r.size)]
            out.append(self.join([name] + near))
        rest = [r for r in right if not any(abs(r.y - l.y) < 0.5 * max(l.size, r.size) for l in left)]
        for extra in rest:
            position = max((i for i, s in enumerate(out) if s.y < extra.y), default=-1)
            out.insert(position + 1, extra)
        return out


def visible_text(page):
    return "".join(c[0] for c in page["chars"] if c[9] and c[10] != 3 and c[15] > 10)


def use_ocr(page, ocr):
    """True when the PDF's own text is missing or does not match the picture."""
    if not ocr:
        return False
    seen = [w for w in re.findall(r"\w{3,}", vocab.fold(" ".join(l["text"] for l in ocr["lines"])))]
    if len(seen) < 5:
        return False
    solid = vocab.squash(visible_text(page))
    hits = sum(vocab.squash(w) in solid for w in seen) / len(seen)
    return hits < 0.72 or len(solid) < 0.7 * len(vocab.squash("".join(l["text"] for l in ocr["lines"])))


def upright(page, ocr):
    """Turn a page that was printed sideways, using the OCR line boxes."""
    lines = [l for l in ocr["lines"] if len(l["text"]) > 8]
    shape = lambda l: (l["box"][3] - l["box"][1]) * page["height"] - 1.3 * (l["box"][2] - l["box"][0]) * page["width"]
    if len(lines) < 5 or sum(shape(l) > 0 for l in lines) < 0.6 * len(lines):
        return page, ocr
    votes = sum(1 if l["words"][0][2] > l["words"][-1][2] else -1 for l in lines if len(l["words"]) > 1)
    turn = (lambda x0, y0, x1, y1: (1 - y1, x0, 1 - y0, x1)) if votes >= 0 else (lambda x0, y0, x1, y1: (y0, 1 - x1, y1, 1 - x0))
    turned = [{**l, "box": turn(*l["box"]), "words": [[w[0], *turn(*w[1:5]), *w[5:]] for w in l["words"]]} for l in ocr["lines"] if shape(l) > 0]
    return {**page, "width": page["height"], "height": page["width"]}, {**ocr, "lines": turned}


def attach_choices(segments):
    """"APPETIZER            (CHOOSE ONE)" on one baseline is one heading."""
    for choice in [s for s in segments if vocab.instruction(s.text) and len(s.words) <= 5]:
        left = [s for s in segments if s.words and s is not choice and s.x1 < choice.x0 and abs(s.y - choice.y) < 0.4 * choice.size]
        if not left:
            continue
        near = max(left, key=lambda s: s.x1)
        if vocab.heading(near.text) == "strong" and not vocab.instruction(near.text) and choice.x0 - near.x1 < 16 * choice.size:
            near.words = near.words + choice.words
            choice.words = []
    return [s for s in segments if s.words]


FOOD_WORDS = set("""chocolate parmesan vegetable vegetables vinaigrette mushroom mushrooms asparagus cauliflower caramelized strawberry
raspberry blueberry mozzarella pistachio butternut horseradish branzino prosciutto parmigiano reggiano""".split())


def mend_split_words(pages):
    """"CHOCOL ATE" → "CHOCOLATE" for long words no two real words spell."""
    for page in pages:
        for segment in page:
            if not isinstance(segment, Segment):
                continue
            words, index = segment.words, 0
            while index + 1 < len(words):
                a, b = words[index], words[index + 1]
                parts = [re.sub(r"\W", "", vocab.fold(w.text)) for w in (a, b)]
                whole = "".join(parts)
                alone = a.text.isalpha() and re.fullmatch(r"[^\W\d]+\W?", b.text)
                if alone and len(whole) >= 8 and a.style == b.style and a.text.isupper() == b.text.rstrip(",.;:").isupper() and whole in FOOD_WORDS and b.x0 - a.x1 < 0.6 * a.size:
                    words[index: index + 2] = [Word(a.text + b.text, a.x0, b.x1, a.y, a.size, a.style)]
                else:
                    index += 1
    return pages


def read_page(page, ocr, number=0):
    """Return (lines and marks, came_from_ocr)."""
    from_ocr = use_ocr(page, ocr)
    if from_ocr:
        page, ocr = upright(page, ocr)
    if ocr:  # text running up the margin is never part of a dish
        sideways = lambda l: (l["box"][3] - l["box"][1]) * page["height"] > 1.5 * (l["box"][2] - l["box"][0]) * page["width"] and len(l["text"]) > 4
        ocr = {**ocr, "lines": [l for l in ocr["lines"] if not sideways(l)]}
    words = words_from_ocr(page, ocr) if from_ocr else words_from_glyphs(page)
    segments = build_segments(words, number)
    if not from_ocr and garbled_lines(segments, ocr) >= 2:
        from_ocr, segments = True, build_segments(words_from_ocr(page, ocr), number)
    if not from_ocr:
        repair_unknown(segments, ocr, page)
        restore_amounts(segments, ocr, page)
        repair_meal_words(segments, ocr, page)
        fix_spacing_with_ocr(segments, ocr, page)
        segments = add_drawn_text(segments, ocr, page, number)
    return Reader().read(attach_choices(segments)), from_ocr
