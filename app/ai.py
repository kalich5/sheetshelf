"""AI rozpoznání a zařazení not (podívá se na stránku jako člověk).

Dva režimy (AI_PROVIDER):
  * "ollama"  – lokální model na vlastním serveru (např. qwen2.5vl:7b), zdarma, soukromé, pomalejší
  * "claude"  – Claude API (Anthropic), přesnější čtení názvů, textů a ručně psaných poznámek, placené

Pro každou stránku zjistí: zda začíná nová skladba, název, skladatele, druh skladby,
obsazení, tóninu, takt, přepíše text písně a navrhne štítky z existujícího seznamu.
"""
import base64
import io
import json
import logging
import threading

import httpx
from PIL import Image

from . import config
from .db import clean_field, add_piece_tag, dehyphen, db, log_changes, piece_snapshot, reindex_piece
from .tagging import auto_tags, tag_name

log = logging.getLogger("notovnik.ai")
_wake = threading.Event()

DRUHY = ["koleda", "duchovní / liturgická", "lidová píseň", "píseň (pop, muzikál, film)",
         "klasická skladba", "etuda / cvičení", "jazz", "jiné"]
DRUH_TAG = {"koleda": "Koledy", "duchovní / liturgická": "Liturgie", "lidová píseň": "Lidové",
            "píseň (pop, muzikál, film)": "Pop", "klasická skladba": "Klasika", "etuda / cvičení": "Etuda",
            "jazz": "Jazz"}

FIELDS = {
    "zacatek_skladby": {"type": "boolean"},
    "nazev": {"type": "string"},
    "skladatel": {"type": "string"},
    "upravil": {"type": "string"},
    "druh": {"type": "string", "enum": DRUHY},
    "obsazeni": {"type": "string"},
    "tonina": {"type": "string"},
    "takt": {"type": "string"},
    "jazyk_textu": {"type": "string"},
    "text_pisne": {"type": "string"},
    "stitky": {"type": "array", "items": {"type": "string"}},
    "popis": {"type": "string"},
}
SCHEMA = {"type": "object", "properties": FIELDS, "required": list(FIELDS), "additionalProperties": False}

PROMPT = """Jsi asistent klavíristky a třídíš její noty. Na obrázku je jedna stránka not
(může to být sken, fotka nebo stažené PDF; tištěné i ručně psané).

Vyplň:
- zacatek_skladby: true, pokud na stránce začíná skladba (nahoře je její název / první takty), jinak false
- nazev: název skladby, pokud je na stránce vidět, jinak ""
- skladatel: skladatel (u lidových písní "lidová"), jinak ""
- upravil: autor úpravy / aranžmá, jinak ""
- druh: nejbližší kategorie ze seznamu
- obsazeni: pro jaké nástroje/hlasy to je (např. "klavír", "zpěv a klavír", "sbor SATB", "varhany")
- tonina: tónina podle předznamenání a závěru (např. "G dur", "d moll"), nejsi-li si jistá, ""
- takt: taktové označení (např. "3/4", "6/8"), jinak ""
- jazyk_textu: jazyk zpívaného textu (např. "čeština", "latina"), bez textu ""
- text_pisne: zpívaný text z této stránky přepsaný jako běžný text – slabiky spoj do slov
  ("Ti-chá noc" → "Tichá noc"), každá sloka na nový řádek; bez textu ""
- stitky: vyber VÝHRADNĚ z tohoto seznamu ty, které sedí: {tags}
- popis: jedna krátká věta česky, co na stránce je

Text přečtený OCR (může obsahovat chyby, ber ho jen jako nápovědu):
{ocr}"""

# CONTENT_LANG=en: stejná pole (klíče a hodnoty `druh` zůstávají česky – jsou to vnitřní kódy), odpovědi anglicky
PROMPT_EN = """You help a pianist sort her sheet music. The image shows one page of music
(a scan, a photo or a downloaded PDF; printed or handwritten). Write all free text in English.

Fill in:
- zacatek_skladby: true if a piece starts on this page (its title / first bars are at the top), otherwise false
- nazev: the title of the piece if visible on the page, otherwise ""
- skladatel: the composer ("traditional" for folk songs), otherwise ""
- upravil: the arranger, otherwise ""
- druh: the closest category from the list (Czech codes: koleda = carol, duchovní / liturgická = sacred / liturgical,
  lidová píseň = folk song, píseň (pop, muzikál, film) = song (pop, musical, film), klasická skladba = classical piece,
  etuda / cvičení = étude / exercise, jazz, jiné = other)
- obsazeni: instruments/voices (e.g. "piano", "voice and piano", "SATB choir", "organ")
- tonina: the key from the key signature and ending (e.g. "G major", "D minor"); if unsure, ""
- takt: the time signature (e.g. "3/4", "6/8"), otherwise ""
- jazyk_textu: the language of the sung text (e.g. "English", "Latin"), no text ""
- text_pisne: the sung text on this page as plain text – join syllables into words
  ("Si-lent night" → "Silent night"), each verse on a new line; no text ""
- stitky: choose ONLY from this list the ones that fit: {tags}
- popis: one short sentence in English about what is on the page

Text read by OCR (may contain errors, use it only as a hint):
{ocr}"""
DRUH_EN = {"koleda": "carol", "duchovní / liturgická": "sacred / liturgical", "lidová píseň": "folk song",
           "píseň (pop, muzikál, film)": "song (pop, musical, film)", "klasická skladba": "classical piece",
           "etuda / cvičení": "étude / exercise", "jazz": "jazz", "jiné": "other"}


def prompt_template():
    return PROMPT_EN if config.CONTENT_LANG == "en" else PROMPT


_warned = False


def provider() -> str:
    global _warned
    p = config.AI_PROVIDER
    if p == "claude" and not config.ANTHROPIC_API_KEY:
        if not _warned:
            log.warning("AI_PROVIDER=claude, ale chybí ANTHROPIC_API_KEY – AI rozpoznávání je vypnuté")
            _warned = True
        return ""
    if p in ("claude", "ollama"):
        return p
    if p == "off":
        return ""
    if config.ANTHROPIC_API_KEY:
        return "claude"
    if config.OLLAMA_URL:
        return "ollama"
    return ""


def wake():
    _wake.set()


def _image(page_id, max_side):
    return encode_image(Image.open(config.PAGES / f"{page_id}.jpg"), max_side)


def encode_image(img, max_side):
    """Zmenší obrázek a vrátí ho jako base64 JPEG pro AI."""
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=88)
    return base64.standard_b64encode(buf.getvalue()).decode()


# ------------------------------------------------------------------ poskytovatelé
def _ollama(prompt, image_b64):
    r = httpx.post(
        f"{config.OLLAMA_URL}/api/chat",
        json={
            "model": config.OLLAMA_MODEL,
            "stream": False,
            "format": SCHEMA,
            "options": {"temperature": 0},
            "messages": [{"role": "user", "content": prompt, "images": [image_b64]}],
        },
        timeout=900,
    )
    r.raise_for_status()
    return json.loads(r.json()["message"]["content"])


_claude_client = None
last_call = None  # tokeny a cena posledního volání Claude (pro kontrolu `python -m app.ai_check`)
# USD za 1M tokenů (vstup, výstup) – orientačně, ceník: platform.claude.com/docs (Pricing)
PRICES = {"claude-opus-5-5": (4, 20), "claude-opus-5": (5, 25), "claude-opus-4-8": (5, 25),
          "claude-sonnet-5-5": (2, 10), "claude-haiku-5-5": (0.1, 0.5)}


def cost_usd(model, input_tokens, output_tokens):
    """Orientační cena volání v USD (výstup zahrnuje i přemýšlení modelu); neznámý model → None."""
    p = PRICES.get(model)
    return (input_tokens * p[0] + output_tokens * p[1]) / 1e6 if p else None


def _claude(prompt, image_b64):
    global _claude_client
    import anthropic

    if _claude_client is None:
        _claude_client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY or None)
    response = _claude_client.beta.messages.create(
        model=config.CLAUDE_MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",                       # při odmítnutí to zkusí jiný model
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{
            "role": "user",
            "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64}},
                {"type": "text", "text": prompt},
            ],
        }],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Model odmítl stránku zpracovat")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Odpověď byla useknutá (max_tokens)")
    u = response.usage
    global last_call
    last_call = {"model": response.model, "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                 "usd": cost_usd(response.model, u.input_tokens, u.output_tokens)}
    cena = f", cca {last_call['usd']:.4f} USD" if last_call["usd"] is not None else ""
    log.info("Claude (%s): vstup %s, výstup %s tokenů%s", response.model, u.input_tokens, u.output_tokens, cena)
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


def analyze_page(page_id, ocr_text, tag_names):
    prompt = prompt_template().format(tags=", ".join(tag_names), ocr=(ocr_text or "")[:3000])
    if provider() == "claude":
        return _claude(prompt, _image(page_id, 1568))
    return _ollama(prompt, _image(page_id, 1280))


# ------------------------------------------------------------------ použití výsledků
def apply_upload(con, upload_id):
    """Použije výsledky AI na skladby z jednoho nahrání (jen pokud je uživatel ještě neupravil)."""
    pieces = con.execute("SELECT * FROM pieces WHERE upload_id = ? AND deleted_at IS NULL", (upload_id,)).fetchall()
    edited = any(p["user_edited"] for p in pieces)
    known = {r["name"].lower(): r["name"] for r in con.execute("SELECT name FROM tags")}
    up = con.execute("SELECT split_mode FROM uploads WHERE id = ?", (upload_id,)).fetchone()

    # 1) rozdělení jedné skladby podle stránek, kde podle AI začíná nová skladba
    if up and up["split_mode"] != "each" and len(pieces) == 1 and not edited:
        piece = pieces[0]
        pages = con.execute("SELECT * FROM pages WHERE piece_id = ? ORDER BY position", (piece["id"],)).fetchall()
        current = piece["id"]
        pos = 0
        for i, pg in enumerate(pages):
            data = json.loads(pg["ai_json"] or "{}")
            if i > 0 and data.get("zacatek_skladby") and data.get("nazev", "").strip():
                current = con.execute(
                    "INSERT INTO pieces(title, created_at, upload_id) VALUES(?, ?, ?)",
                    ("", piece["created_at"], upload_id)).lastrowid
                for t in con.execute("SELECT tag_id, source FROM piece_tags WHERE piece_id = ? AND source = 'user'",
                                     (piece["id"],)).fetchall():
                    con.execute("INSERT OR IGNORE INTO piece_tags VALUES(?, ?, ?)", (current, t[0], t[1]))
                pos = 0
            con.execute("UPDATE pages SET piece_id = ?, position = ? WHERE id = ?", (current, pos, pg["id"]))
            pos += 1
        pieces = con.execute("SELECT * FROM pieces WHERE upload_id = ? AND deleted_at IS NULL", (upload_id,)).fetchall()

    # 2) název, skladatel, poznámky, text písně, štítky
    for piece in pieces:
        if piece["user_edited"]:  # co uživatel upravil ručně, AI nepřepisuje
            continue
        before = piece_snapshot(con, piece["id"])
        pages = con.execute("SELECT * FROM pages WHERE piece_id = ? ORDER BY position", (piece["id"],)).fetchall()
        datas = [json.loads(p["ai_json"] or "{}") for p in pages]
        first = datas[0] if datas else {}
        if first.get("nazev", "").strip():
            con.execute("UPDATE pieces SET title = ? WHERE id = ?", (first["nazev"].strip()[:120], piece["id"]))
        if first.get("skladatel", "").strip():
            con.execute("UPDATE pieces SET composer = ? WHERE id = ?", (first["skladatel"].strip()[:120], piece["id"]))
        con.execute("UPDATE pieces SET music_key = ?, instrumentation = ? WHERE id = ?",
                    (clean_field(first.get("tonina")), clean_field(first.get("obsazeni")), piece["id"]))
        labels = {"druh": "Druh", "obsazeni": "Obsazení", "tonina": "Tónina", "takt": "Takt",
                  "upravil": "Úprava", "jazyk_textu": "Jazyk textu"}
        if config.CONTENT_LANG == "en":
            labels = {"druh": "Genre", "obsazeni": "Instrumentation", "tonina": "Key", "takt": "Time",
                      "upravil": "Arranged by", "jazyk_textu": "Language"}
            first = {**first, "druh": DRUH_EN.get(first.get("druh"), first.get("druh", ""))}
        extra = [f"{v}: {str(first[k]).strip()}" for k, v in labels.items() if str(first.get(k, "")).strip()]
        if extra and not piece["notes"]:
            con.execute("UPDATE pieces SET notes = ? WHERE id = ?", ("\n".join(extra), piece["id"]))
        lyrics = "\n\n".join(d.get("text_pisne", "").strip() for d in datas if d.get("text_pisne", "").strip())
        if lyrics and not piece["lyrics"]:
            con.execute("UPDATE pieces SET lyrics = ? WHERE id = ?", (lyrics, piece["id"]))
        # automatické štítky přepočítat jen z textu této skladby
        con.execute("DELETE FROM piece_tags WHERE piece_id = ? AND source = 'auto'", (piece["id"],))
        rule_tags, _ = auto_tags("\n".join(p["ocr_text"] or "" for p in pages) + "\n" + lyrics)
        for t in rule_tags:
            add_piece_tag(con, piece["id"], t, "auto")
        for d in datas:
            names = list(d.get("stitky", []))
            if d.get("druh") in DRUH_TAG:
                names.append(tag_name(DRUH_TAG[d["druh"]]))
            for t in names:
                if isinstance(t, str) and t.lower() in known:
                    add_piece_tag(con, piece["id"], known[t.lower()], "ai")
        con.execute("UPDATE pieces SET omr_status = CASE WHEN omr_status = 'off' THEN 'off' ELSE 'pending' END "
                    "WHERE id = ?", (piece["id"],))
        log_changes(con, piece["id"], before, "ai")
        reindex_piece(con, piece["id"])


def worker():
    log.info("AI rozpoznávání zapnuto: %s", provider())
    while True:
        with db() as con:
            row = con.execute(
                "SELECT p.* FROM pages p JOIN uploads u ON u.id = p.upload_id "
                "WHERE p.ai_status = 'pending' AND u.status = 'done' ORDER BY p.id LIMIT 1").fetchone()
            tag_names = [r["name"] for r in con.execute("SELECT name FROM tags ORDER BY name")]
        if not row:
            _wake.wait(30)
            _wake.clear()
            continue
        try:
            data = analyze_page(row["id"], row["ocr_text"], tag_names)
            status = "done"
        except Exception as e:
            log.warning("AI selhalo pro stránku %s: %s", row["id"], e)
            data, status = None, "error"
        with db() as con:
            con.execute("UPDATE pages SET ai_status = ?, ai_json = ? WHERE id = ?",
                        (status, json.dumps(data, ensure_ascii=False) if data else None, row["id"]))
            left = con.execute("SELECT COUNT(*) FROM pages WHERE upload_id = ? AND ai_status = 'pending'",
                               (row["upload_id"],)).fetchone()[0]
            if left == 0:
                apply_upload(con, row["upload_id"])
        from . import omr
        omr.wake()


__all__ = ["provider", "wake", "worker", "apply_upload", "analyze_page", "dehyphen"]
