"""Zpracování nahraných souborů: rozsekání na stránky, náhledy, OCR, štítky."""
import io
import json
import logging
import re
import statistics
import subprocess
import threading
import time
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageOps

from . import ai, config, omr, photo
from .db import add_piece_tag, cleanup_empty_pieces, db, now, reindex_piece
from .tagging import auto_tags, clean_filename_title, meaningful_filename, plausible_title

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:  # pragma: no cover
    pass

log = logging.getLogger("notovnik")
A4_W = 595.0
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff", ".bmp"}


def page_pdf(pid):
    return config.PAGES / f"{pid}.pdf"


def page_jpg(pid):
    return config.PAGES / f"{pid}.jpg"


def page_thumb(pid):
    return config.PAGES / f"{pid}_t.jpg"


# ---------------------------------------------------------------- načtení souboru
def _image_frames(path: Path):
    img = Image.open(path)
    frames = []
    try:
        for i in range(getattr(img, "n_frames", 1)):
            img.seek(i)
            frames.append(ImageOps.exif_transpose(img.copy()).convert("RGB"))
    except EOFError:
        pass
    return frames


def open_as_pdf(paths: list[Path]) -> fitz.Document:
    """Spojí PDF i obrázky (fotky) do jednoho PDF dokumentu. Fotky se vyčistí jako sken."""
    doc = fitz.open()
    for path in paths:
        if path.suffix.lower() in IMAGE_EXT:
            for fr in _image_frames(path):
                if config.PHOTO_CLEANUP and photo.looks_like_photo(fr):
                    try:
                        fr, info = photo.clean(fr)
                        log.info("Fotka %s vyčištěna: %s", path.name, info)
                    except Exception:
                        log.exception("Čištění fotky selhalo, použiji originál")
                buf = io.BytesIO()
                fr.save(buf, "JPEG", quality=88)
                w, h = fr.size
                page = doc.new_page(width=A4_W, height=A4_W * h / w)
                page.insert_image(page.rect, stream=buf.getvalue())
        else:
            with fitz.open(path) as src:
                doc.insert_pdf(src)
    return doc


def render_page(pid):
    """Vyrenderuje náhled a obrázek pro prohlížení z PDF stránky."""
    with fitz.open(page_pdf(pid)) as d:
        pix = d[0].get_pixmap(dpi=config.VIEW_DPI)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    img.save(page_jpg(pid), "JPEG", quality=85, optimize=True)
    with db() as con:
        con.execute("UPDATE pages SET phash = ? WHERE id = ?", (page_hash(img), pid))
    img.thumbnail((360, 520))
    img.save(page_thumb(pid), "JPEG", quality=80, optimize=True)


# ---------------------------------------------------------------- stejná stránka jinde (F-09)
SAME_PAGE_BITS = 20  # z 256: stejná stránka (jiné DPI / JPEG) ≤ 6, různé stránky not ≥ 68 (pokus na umělých notách)


def page_hash(img):
    """dHash 16×16 (256 bitů) jako hex; '' u skoro prázdné stránky, ta by se shodovala se všemi prázdnými."""
    g = img.convert("L").resize((17, 16), Image.LANCZOS)
    px = g.tobytes()
    bits = 0
    for r in range(16):
        for c in range(16):
            bits = bits << 1 | (px[r * 17 + c] > px[r * 17 + c + 1])
    return f"{bits:064x}" if bits.bit_count() >= 24 else ""


def same_pages(con, piece_id):
    """Stránky skladby, které vypadají stejně jako stránka jiné skladby v knihovně."""
    mine = con.execute("SELECT id, position, phash FROM pages WHERE piece_id = ? AND phash != '' ORDER BY position",
                       (piece_id,)).fetchall()
    if not mine:
        return []
    # shortcut: porovnává se se všemi stránkami v Pythonu – na domácí knihovnu (tisíce stran) stačí
    others = con.execute(
        "SELECT pg.id, pg.position, pg.phash, pc.id AS piece_id, pc.title FROM pages pg JOIN pieces pc ON pc.id = pg.piece_id "
        "WHERE pg.piece_id != ? AND pc.deleted_at IS NULL AND pg.phash != ''", (piece_id,)).fetchall()
    out = []
    for m in mine:
        h = int(m["phash"], 16)
        hit = min(others, key=lambda o: (int(o["phash"], 16) ^ h).bit_count(), default=None)
        if hit and (int(hit["phash"], 16) ^ h).bit_count() <= SAME_PAGE_BITS:
            out.append({"page_id": m["id"], "position": m["position"] + 1, "other_piece": hit["piece_id"],
                        "other_title": hit["title"], "other_position": hit["position"] + 1})
    return out


def backfill_hashes():
    """Otisky stránek nahraných před F-09 (běží jednou na pozadí po startu)."""
    with db() as con:
        ids = [r[0] for r in con.execute("SELECT id FROM pages WHERE phash IS NULL")]
    for pid in ids:
        try:
            with Image.open(page_jpg(pid)) as img:
                h = page_hash(img)
        except OSError:
            h = ""
        with db() as con:
            con.execute("UPDATE pages SET phash = ? WHERE id = ?", (h, pid))


# ---------------------------------------------------------------- OCR
def text_layer(page: fitz.Page):
    """Text z textové vrstvy PDF + odhad nadpisu podle velikosti písma."""
    d = page.get_text("dict")
    spans = []
    for b in d.get("blocks", []):
        for line in b.get("lines", []):
            for s in line.get("spans", []):
                if s["text"].strip():
                    spans.append(s)
    text = page.get_text("text")
    guess = ""
    if spans:
        sizes = [s["size"] for s in spans]
        med = statistics.median(sizes)
        top = [s for s in spans if s["bbox"][1] < page.rect.height * 0.35]
        if top:
            mx = max(s["size"] for s in top)
            if mx >= med * 1.3:
                guess = " ".join(s["text"].strip() for s in top if abs(s["size"] - mx) < 0.6)
    return text, guess


def tesseract(page: fitz.Page):
    pix = page.get_pixmap(dpi=config.OCR_DPI, colorspace=fitz.csGRAY)
    png = pix.tobytes("png")
    res = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", config.OCR_LANGS, "--psm", "3", "tsv"],
        input=png, capture_output=True, timeout=300,
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.decode(errors="ignore")[:300])
    lines, words = {}, []
    rows = res.stdout.decode("utf-8", errors="ignore").splitlines()[1:]
    for r in rows:
        f = r.split("\t")
        if len(f) < 12 or not f[11].strip():
            continue
        try:
            conf = float(f[10])
        except ValueError:
            continue
        if conf < 45:
            continue
        key = (int(f[2]), int(f[3]), int(f[4]))
        lines.setdefault(key, []).append((int(f[6]), int(f[7]), int(f[9]), f[11]))  # left, top, height, text
        k = 72.0 / config.OCR_DPI
        words.append((int(f[6]) * k, int(f[7]) * k, (int(f[6]) + int(f[8])) * k, (int(f[7]) + int(f[9])) * k, f[11]))
    text_lines, cands = [], []
    heights = [w[2] for ws in lines.values() for w in ws]
    med = statistics.median(heights) if heights else 0
    for ws in lines.values():
        ws.sort()
        t = " ".join(w[3] for w in ws)
        if not _is_text_line(t):  # zbytky not, čar a značek
            continue
        top = min(w[1] for w in ws)
        text_lines.append((top, t))
        h = statistics.median(w[2] for w in ws)
        if top < pix.height * 0.25 and med and h >= med * 1.4 and plausible_title(t) and t.count("-") < 2:
            cands.append((h, -top, t))
    text_lines.sort()
    guess = max(cands)[2] if cands else ""
    kept = {t for _, t in text_lines}
    words = [w for w in words if sum(c.isalnum() for c in w[4]) >= 2 and any(w[4] in t for t in kept)]
    return "\n".join(t for _, t in text_lines), guess, words


def _is_text_line(t: str) -> bool:
    letters = sum(c.isalpha() for c in t)
    longest = max((len(re.sub(r"[^\w]", "", w)) for w in t.split()), default=0)
    return letters >= 3 and letters / max(len(t.replace(" ", "")), 1) >= 0.6 and longest >= 3


def ocr_page(page: fitz.Page):
    """Vrátí (text, odhad názvu, slova pro textovou vrstvu nebo None, když PDF text už má)."""
    text, guess = text_layer(page)
    if len(text.strip()) >= 20:
        return text, guess, None
    return tesseract(page)


FONT_FILE = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                               "/usr/share/fonts/dejavu/DejaVuSans.ttf") if Path(f).exists()), None)


def add_text_layer(page: fitz.Page, words):
    """Neviditelný text přes obrázek – výsledné PDF jde prohledávat a kopírovat z něj text."""
    if not words or page.rotation:
        return
    kw = {"fontname": "dejavu", "fontfile": FONT_FILE} if FONT_FILE else {"fontname": "helv"}
    for x0, y0, x1, y1, t in words:
        size = max(4.0, (y1 - y0) * 0.9)
        try:
            page.insert_text((x0, y1 - (y1 - y0) * 0.15), t, fontsize=size, render_mode=3, **kw)
        except Exception:
            pass


# ---------------------------------------------------------------- hlavní zpracování
def process_upload(upload_id: int):
    with db() as con:
        up = con.execute("SELECT * FROM uploads WHERE id = ?", (upload_id,)).fetchone()
        con.execute("UPDATE uploads SET status = 'processing', error = NULL WHERE id = ?", (upload_id,))
    srcs = [config.ORIGINALS / n for n in json.loads(up["files"] or "[]")] or [config.ORIGINALS / up["stored_name"]]
    stem = Path(up["filename"]).stem
    initial_tags = json.loads(up["initial_tags"] or "[]")
    mode = up["split_mode"]  # auto | one | each

    doc = open_as_pdf(srcs)
    with db() as con:
        con.execute("UPDATE uploads SET page_count = ? WHERE id = ?", (len(doc), upload_id))

    piece_id = None
    piece_ids = []
    for i, page in enumerate(doc):
        try:
            text, guess, words = ocr_page(page)
            status = "done"
        except Exception:  # OCR chyba nesmí shodit celé nahrání
            log.exception("OCR selhalo")
            text, guess, words, status = "", "", None, "error"
        # nová skladba: první stránka / každá zvlášť / automaticky podle nalezeného nadpisu
        new_piece = piece_id is None or mode == "each" or (mode == "auto" and bool(guess))
        with db() as con:
            if new_piece:
                title = clean_filename_title(stem) + (f" ({i + 1})" if mode == "each" and len(doc) > 1 else "")
                piece_id = con.execute(
                    "INSERT INTO pieces(title, created_at, upload_id) VALUES(?, ?, ?)", (title, now(), upload_id),
                ).lastrowid
                piece_ids.append(piece_id)
                for t in initial_tags:
                    add_piece_tag(con, piece_id, t, "user")
                pos = 0
            pid = con.execute(
                "INSERT INTO pages(upload_id, piece_id, source_page, position, created_at, ocr_text, title_guess, "
                "ocr_status) VALUES(?,?,?,?,?,?,?,?)",
                (upload_id, piece_id, i + 1, pos, now(), text, guess, status),
            ).lastrowid
            pos += 1
        single = fitz.open()
        single.insert_pdf(doc, from_page=i, to_page=i)
        add_text_layer(single[0], words)
        single.save(page_pdf(pid), garbage=3, deflate=True)
        single.close()
        render_page(pid)
        with db() as con:
            reindex_piece(con, piece_id)
    doc.close()

    # Název, skladatel a automatické štítky pro každou skladbu
    with db() as con:
        for piece_id in piece_ids:
            pages = con.execute("SELECT * FROM pages WHERE piece_id = ? ORDER BY position", (piece_id,)).fetchall()
            alltext = stem + "\n" + "\n".join(p["ocr_text"] for p in pages)
            tags, composer = auto_tags(alltext)
            guess = pages[0]["title_guess"] if pages else ""
            if guess and (len(piece_ids) > 1 or not meaningful_filename(stem)):
                con.execute("UPDATE pieces SET title = ? WHERE id = ?", (guess.strip()[:120], piece_id))
            if composer:
                con.execute("UPDATE pieces SET composer = ? WHERE id = ? AND composer = ''", (composer, piece_id))
            for t in tags:
                add_piece_tag(con, piece_id, t, "auto")
            reindex_piece(con, piece_id)
        con.execute("UPDATE uploads SET status = 'done' WHERE id = ?", (upload_id,))


def rotate_page(pid: int, deg: int):
    path = page_pdf(pid)
    d = fitz.open(path)
    d[0].set_rotation((d[0].rotation + deg) % 360)
    tmp = path.with_suffix(".tmp.pdf")
    d.save(tmp)
    d.close()
    tmp.replace(path)
    render_page(pid)


def build_export(page_ids, notes=None):
    """Spojí stránky do PDF; notes = {id stránky: tahy} vkreslí poznámky přes noty (H-08)."""
    out = fitz.open()
    for pid in page_ids:
        p = page_pdf(pid)
        if p.exists():
            with fitz.open(p) as d:
                out.insert_pdf(d)
            if notes and notes.get(pid):
                draw_strokes(out[-1], notes[pid])
    data = out.tobytes(garbage=3, deflate=True)
    out.close()
    return data


def draw_strokes(page, strokes):
    """Tahy mají souřadnice 0–1 vůči zobrazené (otočené) stránce; kreslí se v neotočených souřadnicích PDF."""
    r, m = page.rect, page.derotation_matrix
    for s in strokes:
        pts = [fitz.Point(r.x0 + x * r.width, r.y0 + y * r.height) * m for x, y in s["p"]]
        if len(pts) == 1:
            pts.append(pts[0])
        rgb = tuple(int(s["c"][i:i + 2], 16) / 255 for i in (1, 3, 5))
        page.draw_polyline(pts, color=rgb, width=s["w"] * r.width, lineCap=1, lineJoin=1)


# ---------------------------------------------------------------- vlákna na pozadí
_wake = threading.Event()


def wake():
    _wake.set()


def _ocr_worker():
    with db() as con:  # po restartu dokončit, co se nestihlo
        stuck = [r[0] for r in con.execute("SELECT id FROM uploads WHERE status = 'processing'")]
        for uid in stuck:
            for p in con.execute("SELECT id FROM pages WHERE upload_id = ?", (uid,)):
                for f in (page_pdf(p[0]), page_jpg(p[0]), page_thumb(p[0])):
                    f.unlink(missing_ok=True)
            con.execute("DELETE FROM pages WHERE upload_id = ?", (uid,))
            cleanup_empty_pieces(con)
            con.execute("UPDATE uploads SET status = 'queued' WHERE id = ?", (uid,))
    while True:
        with db() as con:
            row = con.execute("SELECT id FROM uploads WHERE status = 'queued' ORDER BY id LIMIT 1").fetchone()
        if not row:
            _wake.wait(10)
            _wake.clear()
            continue
        try:
            process_upload(row["id"])
        except Exception as e:
            log.exception("Zpracování selhalo")
            with db() as con:
                con.execute("UPDATE uploads SET status = 'error', error = ? WHERE id = ?", (str(e)[:500], row["id"]))
        ai.wake()
        omr.wake()


def start_workers():
    threading.Thread(target=_ocr_worker, daemon=True, name="ocr").start()
    if ai.provider():
        threading.Thread(target=ai.worker, daemon=True, name="ai").start()
    if config.OMR_ENABLED:
        threading.Thread(target=omr.worker, daemon=True, name="omr").start()
