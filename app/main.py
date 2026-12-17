import hashlib
import hmac
import json
import logging
import re
import shutil
import threading
import unicodedata
from datetime import datetime, timedelta, timezone
import zipfile
from datetime import date
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ai, cfaccess, config, omr, processing
from .tagging import norm
from .db import (add_piece_tag, cleanup_empty_pieces, clean_field, db, file_sha256, get_or_create_tag, init_db, now,
                 log_changes, piece_snapshot, piece_tag_names, reindex_piece)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
STATIC = Path(__file__).parent / "static"
ALLOWED = {".pdf"} | processing.IMAGE_EXT

app = FastAPI(title="Notovník")


@app.on_event("startup")
def startup():
    if not config.APP_TOKEN and not cfaccess.enabled():
        logging.warning("Aplikace NENÍ chráněná (není nastaveno CF_ACCESS_* ani APP_TOKEN) – jen pro vývoj!")
    init_db()
    with db() as con:
        purge_trash(con)
    processing.start_workers()
    threading.Thread(target=processing.backfill_hashes, daemon=True).start()


# ------------------------------------------------------------------ přihlášení
COOKIE = "notovnik"


def _cookie_value():
    return hmac.new(config.SECRET_KEY.encode(), b"notovnik-ok", hashlib.sha256).hexdigest()


def is_authed(request: Request) -> bool:
    # 1) Cloudflare Access (doporučeno) – platný podepsaný JWT od Cloudflaru
    if cfaccess.enabled() and cfaccess.from_request(request):
        return True
    # 2) vlastní heslo / token (záložní cesta, např. přímo v domácí síti)
    if config.APP_TOKEN:
        if hmac.compare_digest(request.cookies.get(COOKIE, ""), _cookie_value()):
            return True
        auth = request.headers.get("authorization", "")
        tok = auth[7:] if auth.lower().startswith("bearer ") else request.query_params.get("token", "")
        return bool(tok) and hmac.compare_digest(tok, config.APP_TOKEN)
    # 3) nic nenastaveno = vývojový režim bez ochrany
    return not cfaccess.enabled()


def auth(request: Request):
    if not is_authed(request):
        raise HTTPException(401, "Nepřihlášeno")


class Login(BaseModel):
    token: str


@app.post("/api/login")
def login(body: Login):
    if not config.APP_TOKEN or not hmac.compare_digest(body.token.strip(), config.APP_TOKEN):
        raise HTTPException(403, "Špatné heslo")
    r = JSONResponse({"ok": True})
    r.set_cookie(COOKIE, _cookie_value(), max_age=10 * 365 * 86400, httponly=True, samesite="lax")
    return r


@app.get("/api/me")
def me(request: Request):
    return {"authed": is_authed(request), "password_login": bool(config.APP_TOKEN),
            "cloudflare": cfaccess.enabled()}


# ------------------------------------------------------------------ nahrávání
def _safe_name(name: str) -> str:
    n = unicodedata.normalize("NFKD", name)
    n = "".join(c for c in n if not unicodedata.combining(c))
    return re.sub(r"[^A-Za-z0-9._-]+", "_", n)[-120:] or "soubor"


@app.post("/api/upload", dependencies=[Depends(auth)])
async def upload(files: list[UploadFile] = File(...), tags: str = Form(""), split: str = Form("auto"),
                 merge: str = Form("auto"), source: str = Form("web")):
    """Nahrání souborů. Víc fotek najednou se (při merge=auto) spojí do jedné skladby."""
    tag_list = [t.strip() for t in re.split(r"[,;\n]", tags) if t.strip()]
    good = [f for f in files if Path(f.filename or "x.pdf").suffix.lower() in ALLOWED]
    skipped = [f.filename for f in files if f not in good]
    # F-09: stejný soubor podruhé nenahrávat (pokud z něj v knihovně ještě něco je nebo se zpracovává)
    with db() as con:
        known = {h: r["filename"] for r in con.execute(
            "SELECT filename, hashes FROM uploads u WHERE status IN ('receiving', 'queued', 'processing') "
            "OR EXISTS (SELECT 1 FROM pieces WHERE upload_id = u.id AND deleted_at IS NULL)") for h in json.loads(r["hashes"] or "[]")}
    hashes, duplicates, kept = {}, [], []
    for f in good:
        h = file_sha256(f.file)
        f.file.seek(0)
        if h in known:
            duplicates.append({"file": f.filename, "existing": known[h]})
        else:
            known[h] = f.filename
            hashes[f.filename, id(f)] = h
            kept.append(f)
    good = kept
    all_images = all(Path(f.filename or "").suffix.lower() in processing.IMAGE_EXT for f in good)
    do_merge = len(good) > 1 and (merge == "1" or (merge == "auto" and all_images))
    groups = [good] if do_merge else [[f] for f in good]
    split = split if split in ("auto", "one", "each") else "auto"
    ids = []
    for group in groups:
        first = group[0].filename or "soubor.pdf"
        name = first if len(group) == 1 else f"{Path(first).stem} (+{len(group) - 1}){Path(first).suffix}"
        with db() as con:
            uid = con.execute(
                "INSERT INTO uploads(filename, stored_name, uploaded_at, source, status, initial_tags, split_mode) "
                "VALUES(?, '', ?, ?, 'receiving', ?, ?)",
                (name, now(), source, json.dumps(tag_list, ensure_ascii=False), split),
            ).lastrowid
        stored = []
        for n, f in enumerate(group, 1):
            sn = f"{uid}_{n}_{_safe_name(f.filename or 'soubor')}"
            with open(config.ORIGINALS / sn, "wb") as out:
                shutil.copyfileobj(f.file, out, 1024 * 1024)
            stored.append(sn)
        with db() as con:
            con.execute("UPDATE uploads SET stored_name = ?, files = ?, hashes = ?, status = 'queued' WHERE id = ?",
                        (stored[0], json.dumps(stored), json.dumps([hashes[f.filename, id(f)] for f in group]), uid))
        ids.append(uid)
    processing.wake()
    n = sum(len(g) for g in groups)
    fotek = "fotky" if 2 <= n <= 4 else "fotek"
    msg = (f"Nahráno: {n} {fotek} jako jedna skladba." if do_merge else f"Nahráno souborů: {n}.")
    if skipped:
        msg += f" Přeskočeno (nepodporovaný formát): {', '.join(skipped)}"
    if duplicates:
        msg += f" Už je v knihovně, nenahráno: {', '.join(d['file'] for d in duplicates)}"
    return {"uploads": ids, "skipped": skipped, "duplicates": duplicates, "zprava": msg}


@app.get("/api/uploads", dependencies=[Depends(auth)])
def uploads(limit: int = 30):
    with db() as con:
        rows = con.execute("SELECT * FROM uploads ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for u in rows:
            done = con.execute("SELECT COUNT(*) FROM pages WHERE upload_id = ? AND ocr_status != 'pending'",
                               (u["id"],)).fetchone()[0]
            ai_pending = con.execute("SELECT COUNT(*) FROM pages WHERE upload_id = ? AND ai_status = 'pending'",
                                     (u["id"],)).fetchone()[0]
            pieces = [dict(r) for r in con.execute(
                "SELECT id, title FROM pieces WHERE upload_id = ? AND deleted_at IS NULL ORDER BY id", (u["id"],))]
            out.append({**{k: u[k] for k in ("id", "filename", "uploaded_at", "status", "error", "page_count", "source")},
                        "pages_done": done, "ai_pending": ai_pending if ai.provider() else 0, "pieces": pieces})
    return out


@app.get("/api/uploads/{uid}/original", dependencies=[Depends(auth)])
def original(uid: int, i: int = 0):
    """Původní nahraný soubor (u spojených fotek i = pořadí fotky)."""
    with db() as con:
        u = con.execute("SELECT * FROM uploads WHERE id = ?", (uid,)).fetchone()
    if not u:
        raise HTTPException(404)
    names = json.loads(u["files"] or "[]") or [u["stored_name"]]
    if not 0 <= i < len(names):
        raise HTTPException(404)
    return FileResponse(config.ORIGINALS / names[i], filename=names[i].split("_", 2)[-1])


@app.get("/api/stats", dependencies=[Depends(auth)])
def stats():
    with db() as con:
        purge_trash(con)
        q = lambda sql: con.execute(sql).fetchone()[0]
        return {
            "review": q("SELECT COUNT(*) FROM pieces WHERE needs_review = 1 AND deleted_at IS NULL"),
            "processing": q("SELECT COUNT(*) FROM uploads WHERE status IN ('queued','processing','receiving')"),
            "ai_pending": q("SELECT COUNT(*) FROM pages WHERE ai_status = 'pending'") if ai.provider() else 0,
            "omr_pending": q("SELECT COUNT(*) FROM pieces WHERE omr_status IN ('pending','running')")
            if config.OMR_ENABLED else 0,
            "pieces": q("SELECT COUNT(*) FROM pieces WHERE deleted_at IS NULL"),
            "trash": q("SELECT COUNT(*) FROM pieces WHERE deleted_at IS NOT NULL"),
            "pages": q("SELECT COUNT(*) FROM pages"),
            "ai": ai.provider(),
            "omr": config.OMR_ENABLED,
        }


# ------------------------------------------------------------------ skladby
def _fts_query(q: str) -> str:
    words = re.findall(r"\w+", q, flags=re.UNICODE)
    return " ".join(f'"{w}"*' for w in words)


def _summary(con, row, snippet=None):
    pages = con.execute("SELECT id FROM pages WHERE piece_id = ? ORDER BY position", (row["id"],)).fetchall()
    return {
        "id": row["id"], "title": row["title"], "composer": row["composer"], "created_at": row["created_at"],
        "needs_review": bool(row["needs_review"]), "upload_id": row["upload_id"],
        "page_count": len(pages), "first_page": pages[0]["id"] if pages else None,
        "tags": piece_tag_names(con, row["id"]), "snippet": snippet, "deleted_at": row["deleted_at"],
        "favorite": bool(row["favorite"]), "played_at": row["played_at"],
    }


@app.get("/api/pieces", dependencies=[Depends(auth)])
def list_pieces(q: str = "", tags: str = "", review: int = 0, limit: int = 60, offset: int = 0, sort: str = "new",
                trash: int = 0, key: str = "", instr: str = "", fav: int = 0):
    """sort: new (naposledy nahrané), played (naposledy hrané), title, composer; fav=1: jen oblíbené; při hledání se řadí podle shody. trash=1: obsah koše."""
    tag_ids = [int(t) for t in tags.split(",") if t.strip().isdigit()]
    with db() as con:
        where, args = ["deleted_at IS NOT NULL" if trash else "deleted_at IS NULL"], []
        # shortcut: lower() v SQLite mění jen ASCII – u tónin/obsazení od AI to stačí
        for col, val in (("music_key", key), ("instrumentation", instr)):
            if val.strip():
                where.append(f"lower({col}) = lower(?)")
                args.append(clean_field(val))
        if tag_ids:
            where.append(f"id IN (SELECT piece_id FROM piece_tags WHERE tag_id IN ({','.join('?' * len(tag_ids))}) "
                         f"GROUP BY piece_id HAVING COUNT(*) = ?)")
            args += tag_ids + [len(tag_ids)]
        if review:
            where.append("needs_review = 1")
        if fav:
            where.append("favorite = 1")
        wsql = (" WHERE " + " AND ".join(where)) if where else ""
        fq = _fts_query(q)
        if fq:
            order, snippets = [], {}
            for h in con.execute(
                    "SELECT piece_id, snippet(search_fts, 2, '«', '»', '…', 12) AS s FROM search_fts "
                    "WHERE search_fts MATCH ? ORDER BY rank LIMIT 2000", (fq,)):
                if h["piece_id"] not in snippets:
                    snippets[h["piece_id"]] = h["s"]
                    order.append(h["piece_id"])
            rows = {r["id"]: r for r in con.execute(f"SELECT * FROM pieces{wsql}", args)}
            ids = [i for i in order if i in rows]
            total = len(ids)
            items = [_summary(con, rows[i], snippets[i]) for i in ids[offset:offset + limit]]
        else:
            if sort in ("title", "composer"):
                # řazení v Pythonu bez diakritiky (SQLite neumí české řazení);
                # shortcut: „ch“ se řadí pod c, ne za h – stačí, dokud to nebude vadit
                rows = con.execute(f"SELECT * FROM pieces{wsql}", args).fetchall()
                by_title = lambda r: (not r["title"].strip(), norm(r["title"]))  # bez názvu na konec
                key = by_title if sort == "title" else lambda r: (not r["composer"].strip(), norm(r["composer"]), *by_title(r))
                rows = sorted(rows, key=key)
                total = len(rows)
                rows = rows[offset:offset + limit]
            else:
                total = con.execute(f"SELECT COUNT(*) FROM pieces{wsql}", args).fetchone()[0]
                played = "played_at IS NULL, played_at DESC, " if sort == "played" else ""  # nehrané na konec
                rows = con.execute(f"SELECT * FROM pieces{wsql} ORDER BY {played}created_at DESC, id DESC LIMIT ? OFFSET ?",
                                   args + [limit, offset]).fetchall()
            items = [_summary(con, r) for r in rows]
    return {"total": total, "items": items}


def _piece_or_404(con, pid):
    p = con.execute("SELECT * FROM pieces WHERE id = ?", (pid,)).fetchone()
    if not p:
        raise HTTPException(404, "Skladba neexistuje")
    return p


@app.get("/api/pieces/{pid}", dependencies=[Depends(auth)])
def get_piece(pid: int):
    with db() as con:
        p = _piece_or_404(con, pid)
        pages = [dict(r) for r in con.execute(
            "SELECT id, source_page, position, created_at, ocr_text, ocr_status, title_guess, ai_status, ai_json "
            "FROM pages WHERE piece_id = ? ORDER BY position", (pid,))]
        tags = [dict(r) for r in con.execute(
            "SELECT t.id, t.name, t.category, pt.source FROM tags t JOIN piece_tags pt ON pt.tag_id = t.id "
            "WHERE pt.piece_id = ? ORDER BY t.category, t.name", (pid,))]
        up = con.execute("SELECT id, filename, uploaded_at, source, files FROM uploads WHERE id = ?",
                         (p["upload_id"],)).fetchone()
        siblings = [dict(r) for r in con.execute(
            "SELECT id, title FROM pieces WHERE upload_id = ? AND deleted_at IS NULL ORDER BY "
            "(SELECT MIN(source_page) FROM pages WHERE piece_id = pieces.id)", (p["upload_id"],))]
        same = processing.same_pages(con, pid)
    return {**dict(p), "pages": pages, "tags": tags, "upload": dict(up) if up else None, "siblings": siblings,
            "same_pages": same,
            "musicxml": omr.files(pid), "omr_enabled": config.OMR_ENABLED, "ai": ai.provider()}


class PiecePatch(BaseModel):
    title: str | None = None
    composer: str | None = None
    notes: str | None = None
    lyrics: str | None = None
    music_key: str | None = None
    instrumentation: str | None = None
    tags: list[str] | None = None
    needs_review: bool | None = None
    favorite: bool | None = None


@app.patch("/api/pieces/{pid}", dependencies=[Depends(auth)])
def patch_piece(pid: int, body: PiecePatch):
    with db() as con:
        _piece_or_404(con, pid)
        before = piece_snapshot(con, pid)
        edited = False
        for field in ("title", "composer", "notes", "lyrics", "music_key", "instrumentation"):
            v = getattr(body, field)
            if v is not None:
                v = clean_field(v) if field in ("music_key", "instrumentation") else v.strip()
                con.execute(f"UPDATE pieces SET {field} = ? WHERE id = ?", (v, pid))
                edited = True
        if body.tags is not None:
            want = {t.strip().lower(): t.strip() for t in body.tags if t.strip()}
            for r in con.execute("SELECT t.id, t.name FROM tags t JOIN piece_tags pt ON pt.tag_id = t.id "
                                 "WHERE pt.piece_id = ?", (pid,)).fetchall():
                if r["name"].lower() not in want:
                    con.execute("DELETE FROM piece_tags WHERE piece_id = ? AND tag_id = ?", (pid, r["id"]))
            for name in want.values():
                add_piece_tag(con, pid, name, "user")
            edited = True
        if body.needs_review is not None:
            con.execute("UPDATE pieces SET needs_review = ? WHERE id = ?", (int(body.needs_review), pid))
        if body.favorite is not None:  # oblíbenost není úprava metadat, user_edited nemění
            con.execute("UPDATE pieces SET favorite = ? WHERE id = ?", (int(body.favorite), pid))
        if edited:
            con.execute("UPDATE pieces SET user_edited = 1 WHERE id = ?", (pid,))
        log_changes(con, pid, before, "user")
        reindex_piece(con, pid)
    return get_piece(pid)


@app.get("/api/pieces/{pid}/history", dependencies=[Depends(auth)])
def piece_history(pid: int):
    """Historie úprav skladby, nejnovější první (D-08)."""
    with db() as con:
        _piece_or_404(con, pid)
        return [dict(r) for r in con.execute(
            "SELECT id, field, old_value, new_value, source, changed_at FROM piece_history "
            "WHERE piece_id = ? ORDER BY id DESC", (pid,))]


@app.post("/api/pieces/{pid}/played", dependencies=[Depends(auth)])
def mark_played(pid: int):
    """Zapsat, že se skladba právě hraje (K-08: naposledy hrané)."""
    with db() as con:
        _piece_or_404(con, pid)
        con.execute("UPDATE pieces SET played_at = ? WHERE id = ?", (now(), pid))
    return {"ok": True}


def _delete_page_files(pid):
    for f in (processing.page_pdf(pid), processing.page_jpg(pid), processing.page_thumb(pid)):
        f.unlink(missing_ok=True)


TRASH_DAYS = 30


def _delete_forever(con, pid):
    for r in con.execute("SELECT id FROM pages WHERE piece_id = ?", (pid,)).fetchall():
        _delete_page_files(r["id"])
    con.execute("DELETE FROM pages WHERE piece_id = ?", (pid,))
    shutil.rmtree(omr.piece_dir(pid), ignore_errors=True)
    cleanup_empty_pieces(con)


def purge_trash(con):
    """Skladby v koši déle než TRASH_DAYS smaže natrvalo (původní nahraný soubor zůstává)."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=TRASH_DAYS)).isoformat(timespec="seconds")
    for (pid,) in con.execute("SELECT id FROM pieces WHERE deleted_at < ?", (cutoff,)).fetchall():
        _delete_forever(con, pid)


@app.delete("/api/pieces/{pid}", dependencies=[Depends(auth)])
def delete_piece(pid: int, forever: int = 0):
    """Přesune skladbu do koše (D-08); forever=1 smaže natrvalo."""
    with db() as con:
        _piece_or_404(con, pid)
        if forever:
            _delete_forever(con, pid)
        else:
            con.execute("UPDATE pieces SET deleted_at = ? WHERE id = ?", (now(), pid))
            # v koši AI nic nepočítá (stojí peníze); po obnovení se pokračuje
            con.execute("UPDATE pages SET ai_status = 'trash' WHERE piece_id = ? AND ai_status = 'pending'", (pid,))
    return {"ok": True}


@app.post("/api/pieces/{pid}/restore", dependencies=[Depends(auth)])
def restore_piece(pid: int):
    with db() as con:
        _piece_or_404(con, pid)
        con.execute("UPDATE pieces SET deleted_at = NULL WHERE id = ?", (pid,))
        con.execute("UPDATE pages SET ai_status = 'pending' WHERE piece_id = ? AND ai_status = 'trash'", (pid,))
    ai.wake()
    return {"ok": True}


@app.delete("/api/trash", dependencies=[Depends(auth)])
def empty_trash():
    with db() as con:
        for (pid,) in con.execute("SELECT id FROM pieces WHERE deleted_at IS NOT NULL").fetchall():
            _delete_forever(con, pid)
    return {"ok": True}


class SplitBody(BaseModel):
    page_id: int


@app.post("/api/pieces/{pid}/split", dependencies=[Depends(auth)])
def split_piece(pid: int, body: SplitBody):
    """Od zadané stránky (včetně) vytvoří novou skladbu."""
    with db() as con:
        p = _piece_or_404(con, pid)
        pg = con.execute("SELECT * FROM pages WHERE id = ? AND piece_id = ?", (body.page_id, pid)).fetchone()
        if not pg or pg["position"] == 0:
            raise HTTPException(400, "Nelze rozdělit na první stránce")
        new_id = con.execute(
            "INSERT INTO pieces(title, composer, created_at, upload_id, user_edited) VALUES(?, ?, ?, ?, 1)",
            (pg["title_guess"] or f"{p['title']} – část 2", p["composer"], p["created_at"], p["upload_id"]),
        ).lastrowid
        con.execute("INSERT INTO piece_tags(piece_id, tag_id, source) "
                    "SELECT ?, tag_id, source FROM piece_tags WHERE piece_id = ?", (new_id, pid))
        con.execute("UPDATE pages SET piece_id = ?, position = position - ? WHERE piece_id = ? AND position >= ?",
                    (new_id, pg["position"], pid, pg["position"]))
        con.execute("UPDATE pieces SET user_edited = 1 WHERE id = ?", (pid,))
        reindex_piece(con, pid)
        reindex_piece(con, new_id)
        omr.invalidate(con, pid)
        omr.invalidate(con, new_id)
    return {"new_piece": new_id}


class MergeBody(BaseModel):
    other_id: int


@app.post("/api/pieces/{pid}/merge", dependencies=[Depends(auth)])
def merge_piece(pid: int, body: MergeBody):
    """Připojí stránky jiné skladby na konec této skladby."""
    if pid == body.other_id:
        raise HTTPException(400)
    with db() as con:
        _piece_or_404(con, pid)
        _piece_or_404(con, body.other_id)
        last = con.execute("SELECT COALESCE(MAX(position), -1) FROM pages WHERE piece_id = ?", (pid,)).fetchone()[0]
        con.execute("UPDATE pages SET piece_id = ?, position = position + ? WHERE piece_id = ?",
                    (pid, last + 1, body.other_id))
        con.execute("INSERT OR IGNORE INTO piece_tags(piece_id, tag_id, source) "
                    "SELECT ?, tag_id, source FROM piece_tags WHERE piece_id = ?", (pid, body.other_id))
        con.execute("UPDATE pieces SET user_edited = 1 WHERE id = ?", (pid,))
        cleanup_empty_pieces(con)
        reindex_piece(con, pid)
        omr.invalidate(con, pid)
    return get_piece(pid)


# ------------------------------------------------------------------ stránky
class MoveBody(BaseModel):
    piece_id: int
    position: int | None = None           # pořadí v cílové skladbě (od 0); None = na konec


@app.post("/api/pages/{page_id}/move", dependencies=[Depends(auth)])
def move_page(page_id: int, body: MoveBody):
    """D-07: změna pořadí stránky ve skladbě nebo přesun do jiné skladby."""
    with db() as con:
        pg = con.execute("SELECT id, piece_id FROM pages WHERE id = ?", (page_id,)).fetchone()
        if not pg:
            raise HTTPException(404, "Stránka neexistuje")
        if _piece_or_404(con, body.piece_id)["deleted_at"]:
            raise HTTPException(400, "Skladba je v koši")
        src, dst = pg["piece_id"], body.piece_id
        order = [r[0] for r in con.execute(
            "SELECT id FROM pages WHERE piece_id = ? AND id != ? ORDER BY position, id", (dst, page_id))]
        pos = len(order) if body.position is None else max(0, min(body.position, len(order)))
        order.insert(pos, page_id)
        con.executemany("UPDATE pages SET piece_id = ?, position = ? WHERE id = ?",
                        [(dst, i, p) for i, p in enumerate(order)])
        if src != dst:
            rest = [r[0] for r in con.execute("SELECT id FROM pages WHERE piece_id = ? ORDER BY position, id", (src,))]
            con.executemany("UPDATE pages SET position = ? WHERE id = ?", [(i, p) for i, p in enumerate(rest)])
        con.execute("UPDATE pieces SET user_edited = 1 WHERE id IN (?, ?)", (src, dst))
        cleanup_empty_pieces(con)
        exists = {pid for pid in (src, dst) if con.execute("SELECT 1 FROM pieces WHERE id = ?", (pid,)).fetchone()}
        for pid in exists:
            reindex_piece(con, pid)
            omr.invalidate(con, pid)
    return {"ok": True, "source_exists": src in exists}


class RotateBody(BaseModel):
    deg: int = 90


@app.post("/api/pages/{page_id}/rotate", dependencies=[Depends(auth)])
def rotate(page_id: int, body: RotateBody):
    with db() as con:
        pg = con.execute("SELECT piece_id FROM pages WHERE id = ?", (page_id,)).fetchone()
        if not pg:
            raise HTTPException(404)
    processing.rotate_page(page_id, body.deg)
    with db() as con:
        omr.invalidate(con, pg["piece_id"])
        r = con.execute("SELECT strokes FROM annotations WHERE page_id = ?", (page_id,)).fetchone()
        if r:  # poznámky se otočí se stránkou
            con.execute("UPDATE annotations SET strokes = ? WHERE page_id = ?",
                        (json.dumps(_rotate_strokes(json.loads(r["strokes"]), body.deg)), page_id))
    return {"ok": True}


def _rotate_strokes(strokes, deg):
    """Otočení o deg po směru hodinových ručiček: (x, y) → (1 − y, x) za každých 90°."""
    # shortcut: šířka čáry je podíl šířky stránky, po otočení na šířku je o poměr stran silnější – zatím nevadí
    for _ in range((deg // 90) % 4):
        for s in strokes:
            s["p"] = [[round(1 - y, 4), x] for x, y in s["p"]]
    return strokes


# ------------------------------------------------------------------ poznámky přes noty (H-08)
class Stroke(BaseModel):
    c: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    w: float = Field(gt=0, le=0.05)
    p: list[tuple[float, float]] = Field(min_length=1, max_length=5000)


class AnnotationBody(BaseModel):
    strokes: list[Stroke] = Field(max_length=2000)


@app.get("/api/pages/{page_id}/annotations", dependencies=[Depends(auth)])
def get_annotations(page_id: int):
    with db() as con:
        r = con.execute("SELECT strokes FROM annotations WHERE page_id = ?", (page_id,)).fetchone()
    return {"strokes": json.loads(r["strokes"]) if r else []}


@app.put("/api/pages/{page_id}/annotations", dependencies=[Depends(auth)])
def put_annotations(page_id: int, body: AnnotationBody):
    with db() as con:
        if not con.execute("SELECT 1 FROM pages WHERE id = ?", (page_id,)).fetchone():
            raise HTTPException(404, "Stránka neexistuje")
        if body.strokes:
            con.execute("INSERT INTO annotations(page_id, strokes, updated_at) VALUES(?, ?, ?) "
                        "ON CONFLICT(page_id) DO UPDATE SET strokes = excluded.strokes, updated_at = excluded.updated_at",
                        (page_id, json.dumps([s.model_dump() for s in body.strokes]), now()))
        else:
            con.execute("DELETE FROM annotations WHERE page_id = ?", (page_id,))
    return {"ok": True}


@app.post("/api/pieces/{pid}/omr", dependencies=[Depends(auth)])
def rerun_omr(pid: int):
    """Znovu převést noty do MusicXML."""
    with db() as con:
        _piece_or_404(con, pid)
        con.execute("UPDATE pieces SET omr_status = 'pending' WHERE id = ?", (pid,))
        omr.invalidate(con, pid)
    return {"ok": True}


@app.post("/api/pieces/{pid}/ai", dependencies=[Depends(auth)])
def rerun_ai(pid: int):
    """Nechat AI skladbu rozpoznat znovu (přepíše název, skladatele a navržené štítky)."""
    if not ai.provider():
        raise HTTPException(400, "AI rozpoznávání není zapnuté")
    with db() as con:
        _piece_or_404(con, pid)
        before = piece_snapshot(con, pid)
        con.execute("UPDATE pieces SET user_edited = 0 WHERE id = ?", (pid,))
        con.execute("DELETE FROM piece_tags WHERE piece_id = ? AND source = 'ai'", (pid,))
        log_changes(con, pid, before, "ai")  # štítky odebrané před novým rozpoznáním jdou vrátit
        con.execute("UPDATE pages SET ai_status = 'pending' WHERE piece_id = ?", (pid,))
    ai.wake()
    return {"ok": True}


@app.get("/files/omr/{pid}/{name}", dependencies=[Depends(auth)])
def musicxml_file(pid: int, name: str):
    if name not in omr.files(pid):
        raise HTTPException(404)
    return FileResponse(omr.piece_dir(pid) / name, media_type="application/vnd.recordare.musicxml",
                        filename=name)


@app.delete("/api/pages/{page_id}", dependencies=[Depends(auth)])
def delete_page(page_id: int):
    with db() as con:
        pg = con.execute("SELECT * FROM pages WHERE id = ?", (page_id,)).fetchone()
        if not pg:
            raise HTTPException(404)
        con.execute("DELETE FROM pages WHERE id = ?", (page_id,))
        con.execute("UPDATE pages SET position = position - 1 WHERE piece_id = ? AND position > ?",
                    (pg["piece_id"], pg["position"]))
        cleanup_empty_pieces(con)
        reindex_piece(con, pg["piece_id"])
        omr.invalidate(con, pg["piece_id"])
    _delete_page_files(page_id)
    return {"ok": True}


def _page_file(path: Path):
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "private, max-age=31536000"})


@app.get("/files/page/{page_id}.jpg", dependencies=[Depends(auth)])
def page_image(page_id: int, v: int = 0):
    return _page_file(processing.page_jpg(page_id))


@app.get("/files/thumb/{page_id}.jpg", dependencies=[Depends(auth)])
def page_thumb(page_id: int, v: int = 0):
    return _page_file(processing.page_thumb(page_id))


@app.get("/files/page/{page_id}.pdf", dependencies=[Depends(auth)])
def page_pdf(page_id: int):
    return _page_file(processing.page_pdf(page_id))


@app.get("/api/facets", dependencies=[Depends(auth)])
def facets():
    """K-09: hodnoty pro filtry tóniny a obsazení (jen skladby v knihovně, nejčastější první)."""
    with db() as con:
        return {col: [{"value": r[0], "count": r[1]} for r in con.execute(
            f"SELECT MAX({col}), COUNT(*) FROM pieces WHERE deleted_at IS NULL AND {col} != '' "
            f"GROUP BY lower({col}) ORDER BY COUNT(*) DESC, lower({col})")]
            for col in ("music_key", "instrumentation")}


# ------------------------------------------------------------------ uložené sestavy (E-04)
class SetItem(BaseModel):
    k: str = Field(pattern=r"^[sp]\d+$")
    label: str = Field("", max_length=300)
    sub: str = Field("", max_length=300)
    thumb: int | None = None


class SetlistBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    items: list[SetItem] = Field(max_length=1000)


def _setlist_out(r):
    return {"id": r["id"], "name": r["name"], "items": json.loads(r["items"]), "updated_at": r["updated_at"]}


@app.get("/api/setlists", dependencies=[Depends(auth)])
def list_setlists():
    with db() as con:
        return [_setlist_out(r) for r in con.execute("SELECT * FROM setlists ORDER BY updated_at DESC, id DESC")]


@app.post("/api/setlists", dependencies=[Depends(auth)])
def create_setlist(body: SetlistBody):
    with db() as con:
        cur = con.execute("INSERT INTO setlists(name, items, updated_at) VALUES(?, ?, ?)",
                          (body.name.strip(), json.dumps([i.model_dump() for i in body.items]), now()))
        return _setlist_out(con.execute("SELECT * FROM setlists WHERE id = ?", (cur.lastrowid,)).fetchone())


@app.put("/api/setlists/{sid}", dependencies=[Depends(auth)])
def update_setlist(sid: int, body: SetlistBody):
    with db() as con:
        if not con.execute("UPDATE setlists SET name = ?, items = ?, updated_at = ? WHERE id = ?",
                           (body.name.strip(), json.dumps([i.model_dump() for i in body.items]), now(), sid)).rowcount:
            raise HTTPException(404)
        return _setlist_out(con.execute("SELECT * FROM setlists WHERE id = ?", (sid,)).fetchone())


@app.delete("/api/setlists/{sid}", dependencies=[Depends(auth)])
def delete_setlist(sid: int):
    with db() as con:
        con.execute("DELETE FROM setlists WHERE id = ?", (sid,))
    return {"ok": True}


# ------------------------------------------------------------------ export / tisk
@app.get("/api/export.pdf", dependencies=[Depends(auth)])
def export(items: str, name: str = "noty"):
    """items = čárkami oddělené 's<id skladby>' nebo 'p<id stránky>' v požadovaném pořadí."""
    page_ids = []
    with db() as con:
        for it in items.split(","):
            it = it.strip()
            if it.startswith("s") and it[1:].isdigit():
                page_ids += [r[0] for r in con.execute(
                    "SELECT id FROM pages WHERE piece_id = ? ORDER BY position", (int(it[1:]),))]
            elif it.startswith("p") and it[1:].isdigit():
                page_ids.append(int(it[1:]))
    if not page_ids:
        raise HTTPException(400, "Nic k exportu")
    with db() as con:  # poznámky přes noty patří do tisku
        notes = {r[0]: json.loads(r[1]) for r in con.execute(
            f"SELECT page_id, strokes FROM annotations WHERE page_id IN ({','.join('?' * len(page_ids))})", page_ids)}
    data = processing.build_export(page_ids, notes)
    fname = (name.strip() or "noty") + ".pdf"
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(fname)}"})


class _Pipe:
    """Nepřetáčitelný výstup pro zipfile – ZIP se posílá průběžně, ne až celý hotový."""
    def __init__(self):
        self.buf = bytearray()

    def write(self, b):
        self.buf += b
        return len(b)

    def flush(self):
        pass

    def take(self):
        b = bytes(self.buf)
        self.buf.clear()
        return b


def _zip_name(pid, title):
    return f"{pid:04d} " + (re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", title).strip(" .") or "bez_nazvu")[:80]


@app.get("/api/backup.zip", dependencies=[Depends(auth)])
def backup():
    """Záloha celé knihovny: PDF každé skladby, MusicXML a knihovna.json s metadaty (E-05)."""
    with db() as con:
        pieces = [dict(r) for r in con.execute(
            "SELECT id, title, composer, music_key, instrumentation, favorite, notes, lyrics, created_at, upload_id FROM pieces "
            "WHERE deleted_at IS NULL ORDER BY id")]
        for p in pieces:
            p["tags"] = [r[0] for r in con.execute(
                "SELECT t.name FROM tags t JOIN piece_tags pt ON pt.tag_id = t.id WHERE pt.piece_id = ? ORDER BY t.name",
                (p["id"],))]
            p["page_ids"] = [r[0] for r in con.execute(
                "SELECT id FROM pages WHERE piece_id = ? ORDER BY position", (p["id"],))]
            notes = {str(i + 1): json.loads(r[0]) for i, pid in enumerate(p["page_ids"]) for r in con.execute(
                "SELECT strokes FROM annotations WHERE page_id = ?", (pid,))}
            if notes:
                p["annotations"] = notes  # číslo stránky ve skladbě → tahy
            up = con.execute("SELECT filename, uploaded_at FROM uploads WHERE id = ?", (p.pop("upload_id"),)).fetchone()
            p["source_file"], p["uploaded_at"] = (up["filename"], up["uploaded_at"]) if up else ("", "")
            name = _zip_name(p["id"], p["title"])
            p["pdf"] = f"skladby/{name}.pdf" if p["page_ids"] else ""
            p["musicxml"] = [f"musicxml/{name}/{f}" for f in omr.files(p["id"])]
        tags = [dict(r) for r in con.execute("SELECT name, category FROM tags ORDER BY category, name")]
        setlists = [_setlist_out(r) for r in con.execute("SELECT * FROM setlists ORDER BY id")]

    def stream():
        pipe = _Pipe()
        with zipfile.ZipFile(pipe, "w", zipfile.ZIP_STORED) as z:  # PDF i .mxl už jsou komprimované
            meta = {"exported_at": now(), "pieces": [{k: v for k, v in p.items() if k != "page_ids"} for p in pieces],
                    "tags": tags, "setlists": setlists}
            z.writestr("knihovna.json", json.dumps(meta, ensure_ascii=False, indent=1), zipfile.ZIP_DEFLATED)
            yield pipe.take()
            for p in pieces:
                if p["pdf"]:
                    z.writestr(p["pdf"], processing.build_export(p["page_ids"]))
                for arc in p["musicxml"]:
                    z.write(omr.piece_dir(p["id"]) / arc.rsplit("/", 1)[1], arc)
                yield pipe.take()
        yield pipe.take()

    fname = f"notovnik-zaloha-{date.today().isoformat()}.zip"
    return StreamingResponse(stream(), media_type="application/zip",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"})


# ------------------------------------------------------------------ štítky
@app.get("/api/tags", dependencies=[Depends(auth)])
def tags():
    with db() as con:
        return [dict(r) for r in con.execute(
            "SELECT t.id, t.name, t.category, COUNT(pt.piece_id) AS count FROM tags t "
            "LEFT JOIN piece_tags pt ON pt.tag_id = t.id GROUP BY t.id ORDER BY t.category, t.name")]


class TagBody(BaseModel):
    name: str | None = None
    category: str | None = None


@app.post("/api/tags", dependencies=[Depends(auth)])
def create_tag(body: TagBody):
    with db() as con:
        return {"id": get_or_create_tag(con, body.name or "", body.category or "")}


@app.patch("/api/tags/{tid}", dependencies=[Depends(auth)])
def patch_tag(tid: int, body: TagBody):
    with db() as con:
        if body.name and body.name.strip():
            other = con.execute("SELECT id FROM tags WHERE name = ? COLLATE NOCASE AND id != ?",
                                (body.name.strip(), tid)).fetchone()
            if other:  # přejmenování na existující štítek = sloučení
                con.execute("INSERT OR IGNORE INTO piece_tags(piece_id, tag_id, source) "
                            "SELECT piece_id, ?, source FROM piece_tags WHERE tag_id = ?", (other["id"], tid))
                con.execute("DELETE FROM piece_tags WHERE tag_id = ?", (tid,))
                con.execute("DELETE FROM tags WHERE id = ?", (tid,))
                tid = other["id"]
            else:
                con.execute("UPDATE tags SET name = ? WHERE id = ?", (body.name.strip(), tid))
        if body.category is not None:
            con.execute("UPDATE tags SET category = ? WHERE id = ?", (body.category.strip(), tid))
        for r in con.execute("SELECT piece_id FROM piece_tags WHERE tag_id = ?", (tid,)).fetchall():
            reindex_piece(con, r[0])
    return {"ok": True}


@app.delete("/api/tags/{tid}", dependencies=[Depends(auth)])
def delete_tag(tid: int):
    with db() as con:
        pieces = [r[0] for r in con.execute("SELECT piece_id FROM piece_tags WHERE tag_id = ?", (tid,))]
        con.execute("DELETE FROM piece_tags WHERE tag_id = ?", (tid,))
        con.execute("DELETE FROM tags WHERE id = ?", (tid,))
        for p in pieces:
            reindex_piece(con, p)
    return {"ok": True}


# ------------------------------------------------------------------ frontend (PWA)
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/sw.js")
def sw():
    return FileResponse(STATIC / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
def manifest(request: Request):
    m = json.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))
    if not request.headers.get("accept-language", "").lower().startswith("cs"):  # stejně jako LANG v i18n.js
        m.update(name="SheetShelf", short_name="SheetShelf", description="Home sheet music library", lang="en")
    return JSONResponse(m, media_type="application/manifest+json")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
