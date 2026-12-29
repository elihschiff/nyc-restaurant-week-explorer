"""Download menu PDFs, read their glyphs with PDFium, render pages and OCR them.

Everything here is cached under data/menu-cache/ and safe to interrupt.
The PDFs are untrusted: they are only ever parsed by PDFium and Vision.
"""
import ctypes
import hashlib
import json
import os
import subprocess
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from email.utils import parsedate_to_datetime
from pathlib import Path

GLYPH_VERSION = 5
USER_AGENT = "Mozilla/5.0 (compatible; menu-reader/1.0)"
MAX_PAGES = 12
MAX_BYTES = 60 * 1024 * 1024


def key_for(url):
    return hashlib.sha256(url.encode()).hexdigest()[:20]


def file_facts(url, cache):
    """When the current file was put online (YYYY-MM-DD), and a tag that changes with its contents."""
    path = cache / "pdf" / (key_for(url) + ".meta.json")
    meta = json.loads(path.read_text()) if path.exists() else {}
    modified = meta.get("modified")
    return {
        "uploaded": parsedate_to_datetime(modified).date().isoformat() if modified else None,
        "file": (meta.get("etag") or "").strip('W/"')[:12] or None,
    }


def write_atomic(path, data):
    temporary = path.with_name(path.name + ".part")
    temporary.write_bytes(data if isinstance(data, bytes) else data.encode())
    os.replace(temporary, path)


def download(url, cache, refresh=False):
    """Fetch one PDF. With refresh, revalidate with If-None-Match."""
    path = cache / "pdf" / (key_for(url) + ".pdf")
    meta_path = path.with_suffix(".meta.json")
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    if path.exists() and not refresh:
        return path
    headers = {"User-Agent": USER_AGENT, "Accept": "application/pdf"}
    if path.exists() and meta.get("etag"):
        headers["If-None-Match"] = meta["etag"]
    error = None
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=60) as response:
                body = response.read(MAX_BYTES + 1)
                etag = response.headers.get("ETag")
                modified = response.headers.get("Last-Modified")
            if len(body) > MAX_BYTES:
                raise ValueError("file is too large")
            if b"%PDF" not in body[:1024]:
                raise ValueError("response is not a PDF")
            write_atomic(path, body)
            write_atomic(meta_path, json.dumps({"url": url, "etag": etag, "modified": modified}))
            return path
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                if exc.headers.get("Last-Modified"):
                    meta["modified"] = exc.headers["Last-Modified"]
                    write_atomic(meta_path, json.dumps(meta))
                return path
            error = exc
            if exc.code in (403, 404, 410):
                break
        except Exception as exc:  # network errors are retried, then reported
            error = exc
        time.sleep(1.5 * 2 ** attempt)
    if path.exists():
        return path
    raise RuntimeError(f"download failed: {error}")


def read_glyphs(pdf_path, out_path, image_prefix):
    """Write glyph boxes, fonts and page images for one PDF."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    document = pdfium.PdfDocument(str(pdf_path))
    pages = []
    for number in range(min(len(document), MAX_PAGES)):
        page = document[number]
        width, height = page.get_size()
        text = page.get_textpage()
        handle = text.raw
        count = raw.FPDFText_CountChars(handle)
        fonts, font_ids, chars = [], {}, []
        left, right, bottom, top = (ctypes.c_double() for _ in range(4))
        loose = raw.FS_RECTF()
        buffer = ctypes.create_string_buffer(256)
        flags = ctypes.c_int()
        r, g, b, a = (ctypes.c_uint() for _ in range(4))
        dx, dy = ctypes.c_int(), ctypes.c_int()
        matrix = raw.FS_MATRIX()
        scale = 100

        def to_view(x, y):
            raw.FPDF_PageToDevice(page.raw, 0, 0, round(width * scale), round(height * scale), 0, x, y, dx, dy)
            return dx.value / scale, dy.value / scale

        for index in range(count):
            code = raw.FPDFText_GetUnicode(handle, index)
            if not code or raw.FPDFText_IsGenerated(handle, index):
                continue
            if 0xD800 <= code < 0xE000 or code >= 0xF0000:  # emoji halves and private glyphs
                continue
            character = chr(code)
            if not raw.FPDFText_GetLooseCharBox(handle, index, loose):
                continue
            raw.FPDFText_GetCharBox(handle, index, left, right, bottom, top)
            x0, y0 = to_view(loose.left, loose.top)
            x1, y1 = to_view(loose.right, loose.bottom)
            tx0, ty0 = to_view(left.value, top.value)
            tx1, ty1 = to_view(right.value, bottom.value)
            length = raw.FPDFText_GetFontInfo(handle, index, buffer, 256, flags)
            name = buffer.raw[: max(0, min(length, 256) - 1)].decode("utf-8", "replace")
            weight = raw.FPDFText_GetFontWeight(handle, index)
            font = (name, weight, flags.value)
            if font not in font_ids:
                font_ids[font] = len(fonts)
                fonts.append(font)
            raw.FPDFText_GetFillColor(handle, index, r, g, b, a)
            obj = raw.FPDFText_GetTextObject(handle, index)
            mode = raw.FPDFTextObj_GetTextRenderMode(obj) if obj else 0
            raw.FPDFText_GetCharOrigin(handle, index, left, bottom)
            origin = to_view(left.value, bottom.value)[1]
            raw.FPDFText_GetMatrix(handle, index, matrix)
            points = raw.FPDFText_GetFontSize(handle, index) * (abs(matrix.a * matrix.d - matrix.b * matrix.c) ** 0.5)
            chars.append([
                character, round(min(x0, x1), 2), round(min(y0, y1), 2), round(max(x0, x1), 2), round(max(y0, y1), 2),
                round(min(ty0, ty1), 2), round(max(ty0, ty1), 2), font_ids[font],
                (r.value << 16) | (g.value << 8) | b.value, a.value, mode,
                round(raw.FPDFText_GetCharAngle(handle, index), 2),
                round(min(tx0, tx1), 2), round(max(tx0, tx1), 2), round(origin, 2), 255, round(points, 2),
            ])
        zoom = min(4.0, 2200 / max(width, height))
        image = page.render(scale=zoom).to_pil().convert("RGB")
        # Contrast behind each glyph: 0 means the text cannot be seen on the page.
        grey = image.convert("L")
        for char in chars:
            box = (int(char[12] * zoom) - 2, int(char[5] * zoom) - 2, int(char[13] * zoom) + 3, int(char[6] * zoom) + 3)
            if char[0].strip() and box[2] > box[0] and box[3] > box[1]:
                low, high = grey.crop(box).getextrema()
                char[15] = high - low
        image.save(f"{image_prefix}-{number + 1}.png")
        pages.append({"width": width, "height": height, "fonts": fonts, "chars": chars})
    write_atomic(Path(out_path), json.dumps({"version": GLYPH_VERSION, "pageCount": len(document), "pages": pages}, ensure_ascii=False, separators=(",", ":")))
    return len(pages)


def glyphs_ready(path):
    if not path.exists():
        return False
    with path.open() as handle:
        return handle.read(40).startswith('{"version":%d,' % GLYPH_VERSION)


def fetch_all(urls, cache, refresh=False, workers=6, log=print):
    """Return {url: error or None} after every cache layer is filled."""
    for name in ("pdf", "glyphs", "images", "ocr"):
        (cache / name).mkdir(parents=True, exist_ok=True)
    errors = {}
    with ThreadPoolExecutor(min(workers, 6)) as pool:
        futures = {pool.submit(download, url, cache, refresh): url for url in urls}
        for done, future in enumerate(as_completed(futures), 1):
            url = futures[future]
            try:
                future.result()
                errors[url] = None
            except Exception as exc:
                errors[url] = str(exc)
            if done % 50 == 0:
                log(f"downloaded {done}/{len(urls)}")
    jobs = []
    for url in urls:
        if errors[url]:
            continue
        key = key_for(url)
        pdf, out = cache / "pdf" / f"{key}.pdf", cache / "glyphs" / f"{key}.json"
        if glyphs_ready(out) and out.stat().st_mtime >= pdf.stat().st_mtime:
            continue
        for old in (cache / "ocr").glob(f"{key}-*.json"):
            if old.stat().st_mtime < pdf.stat().st_mtime:
                old.unlink()
        jobs.append((url, pdf, out, cache / "images" / key))
    if jobs:
        log(f"reading {len(jobs)} PDFs")
        with ProcessPoolExecutor(max(2, (os.cpu_count() or 4) - 2)) as pool:
            futures = {pool.submit(read_glyphs, *map(str, job[1:])): job[0] for job in jobs}
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as exc:
                    errors[futures[future]] = f"could not read PDF: {exc}"
    run_ocr(cache, log)
    with ProcessPoolExecutor(max(2, (os.cpu_count() or 4) - 2)) as pool:
        list(pool.map(style_ocr, *zip(*[
            (str(image), str(cache / "ocr" / (image.stem + ".json")))
            for image in sorted((cache / "images").glob("*.png")) if (cache / "ocr" / (image.stem + ".json")).exists()
        ])))
    return errors


def style_ocr(image_path, ocr_path):
    """Add ink colour and stroke weight to OCR words, so headings can be told apart."""
    from PIL import Image

    data = json.loads(Path(ocr_path).read_text())
    if data.get("styled"):
        return
    image = Image.open(image_path).convert("RGB")
    width, height = image.size
    for line in data["lines"]:
        for word in line["words"]:
            box = (max(0, int(word[1] * width)), max(0, int(word[2] * height)), min(width, int(word[3] * width) + 1), min(height, int(word[4] * height) + 1))
            if box[2] - box[0] < 2 or box[3] - box[1] < 2:
                word.extend([0, 0.0])
                continue
            crop = image.crop(box)
            crop.thumbnail((160, 80))
            pixels = list(crop.getdata())
            counts = {}
            for pixel in pixels:
                bucket = tuple(value // 24 for value in pixel)
                counts.setdefault(bucket, []).append(pixel)
            paper = max(counts.values(), key=len)[0]
            far = sorted(pixels, key=lambda p: -sum(abs(a - b) for a, b in zip(p, paper)))
            ink = far[: max(1, len(far) // 12)]
            colour = tuple(sorted(p[i] for p in ink)[len(ink) // 2] for i in range(3))
            reach = sum(abs(a - b) for a, b in zip(colour, paper)) or 1
            dark = sum(1 for p in pixels if sum(abs(a - b) for a, b in zip(p, paper)) > reach / 2)
            word.extend([(colour[0] << 16) | (colour[1] << 8) | colour[2], round(dark / len(pixels), 3)])
    data["styled"] = True
    write_atomic(Path(ocr_path), json.dumps(data, ensure_ascii=False))


def run_ocr(cache, log=print, workers=4):
    """OCR page images with macOS Vision. Skipped, with a warning, elsewhere."""
    todo = [(image, cache / "ocr" / (image.stem + ".json")) for image in sorted((cache / "images").glob("*.png"))]
    todo = [(image, out) for image, out in todo if not out.exists()]
    if not todo:
        return
    source = Path(__file__).with_name("ocr.swift")
    binary = cache / "ocr-tool"
    try:
        if not binary.exists() or binary.stat().st_mtime < source.stat().st_mtime:
            subprocess.run(["swiftc", "-O", str(source), "-o", str(binary)], check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        log(f"OCR is unavailable ({exc}); image-only menus will be marked rough")
        return
    log(f"OCR on {len(todo)} pages")
    processes = []
    for worker in range(workers):
        listing = cache / f"ocr-{worker}.txt"
        listing.write_text("".join(f"{image}\t{out}\n" for image, out in todo[worker::workers]))
        processes.append(subprocess.Popen([str(binary), str(listing)]))
    for process in processes:
        process.wait()
