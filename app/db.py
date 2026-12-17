import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import DB_PATH, ORIGINALS
from .tagging import category_name, tag_name

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS uploads(
  id INTEGER PRIMARY KEY,
  filename TEXT NOT NULL,
  stored_name TEXT NOT NULL,
  uploaded_at TEXT NOT NULL,
  source TEXT DEFAULT 'web',
  status TEXT DEFAULT 'queued',          -- queued | processing | done | error
  error TEXT,
  page_count INTEGER DEFAULT 0,
  initial_tags TEXT DEFAULT '[]',
  split_mode TEXT DEFAULT 'auto'         -- auto | one | each
);
CREATE TABLE IF NOT EXISTS pieces(
  id INTEGER PRIMARY KEY,
  title TEXT DEFAULT '',
  composer TEXT DEFAULT '',
  notes TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  upload_id INTEGER,
  user_edited INTEGER DEFAULT 0,
  needs_review INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS pages(
  id INTEGER PRIMARY KEY,
  upload_id INTEGER,
  piece_id INTEGER,
  source_page INTEGER,                   -- číslo stránky v původním souboru (od 1)
  position INTEGER,                      -- pořadí ve skladbě (od 0)
  created_at TEXT NOT NULL,
  ocr_text TEXT DEFAULT '',
  ocr_status TEXT DEFAULT 'pending',     -- pending | done | error
  title_guess TEXT DEFAULT '',
  ai_status TEXT DEFAULT 'pending',      -- pending | done | error
  ai_json TEXT
);
CREATE INDEX IF NOT EXISTS pages_piece ON pages(piece_id, position);
CREATE INDEX IF NOT EXISTS pages_upload ON pages(upload_id, source_page);
CREATE TABLE IF NOT EXISTS tags(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  category TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS piece_tags(
  piece_id INTEGER NOT NULL,
  tag_id INTEGER NOT NULL,
  source TEXT DEFAULT 'user',            -- user | auto | ai
  PRIMARY KEY(piece_id, tag_id)
);
CREATE TABLE IF NOT EXISTS piece_history(  -- historie úprav (D-08): co se změnilo a z čeho
  id INTEGER PRIMARY KEY,
  piece_id INTEGER NOT NULL,
  field TEXT NOT NULL,                   -- title | composer | music_key | instrumentation | notes | lyrics | tags
  old_value TEXT NOT NULL,               -- u tags JSON seznam názvů
  new_value TEXT NOT NULL,
  source TEXT NOT NULL,                  -- user | ai
  changed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS piece_history_piece ON piece_history(piece_id, id);
CREATE TABLE IF NOT EXISTS annotations(   -- poznámky přes noty (H-08), patří ke stránce
  page_id INTEGER PRIMARY KEY,
  strokes TEXT NOT NULL,                 -- JSON [{c: barva, w: šířka, p: [[x, y]]}], souřadnice 0–1
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS setlists(      -- uložené sestavy (E-04), sdílené mezi zařízeními
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  items TEXT NOT NULL DEFAULT '[]',      -- JSON [{k: 's12'|'p34', label, sub, thumb}]
  updated_at TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(
  piece_id UNINDEXED, page_id UNINDEXED, content,
  tokenize='unicode61 remove_diacritics 2'
);
"""

DEFAULT_TAGS = [
    ("Koledy", "Příležitost"), ("Velikonoce", "Příležitost"), ("Svatba", "Příležitost"),
    ("Pohřeb", "Příležitost"), ("Liturgie", "Příležitost"),
    ("Klavír sólo", "Obsazení"), ("Čtyřručně", "Obsazení"), ("Doprovod zpěvu", "Obsazení"),
    ("Sbor", "Obsazení"), ("Varhany", "Obsazení"), ("Housle a klavír", "Obsazení"),
    ("Klasika", "Žánr"), ("Pop", "Žánr"), ("Jazz", "Žánr"), ("Lidové", "Žánr"),
    ("Filmová hudba", "Žánr"), ("Muzikál", "Žánr"), ("Etuda", "Žánr"),
    ("Ke cvičení", "Stav"), ("Repertoár", "Stav"),
]


def default_tags():
    """Výchozí štítky v jazyce obsahu (CONTENT_LANG)."""
    return [(tag_name(n), category_name(c)) for n, c in DEFAULT_TAGS]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect():
    con = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


@contextmanager
def db():
    con = connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


MIGRATIONS = [
    ("uploads", "files", "TEXT DEFAULT '[]'"),
    ("pieces", "omr_status", "TEXT DEFAULT 'pending'"),   # pending | running | done | error | off
    ("pieces", "omr_error", "TEXT"),
    ("pieces", "lyrics", "TEXT DEFAULT ''"),
    ("uploads", "hashes", "TEXT DEFAULT '[]'"),           # SHA-256 nahraných souborů (detekce duplicit)
    ("pieces", "deleted_at", "TEXT"),                      # v koši od (D-08); NULL = v knihovně
    ("pieces", "music_key", "TEXT DEFAULT ''"),            # tónina (K-09), z AI nebo ručně
    ("pieces", "instrumentation", "TEXT DEFAULT ''"),      # obsazení (K-09)
    ("pieces", "favorite", "INTEGER DEFAULT 0"),           # oblíbená (K-08)
    ("pieces", "played_at", "TEXT"),                       # naposledy hraná (K-08)
    ("pages", "phash", "TEXT"),                            # otisk obrázku stránky (F-09), hex
]


def clean_field(s):
    """Tónina / obsazení pro filtry: „G-dur“ i „G  dur“ → „G dur“."""
    return " ".join(str(s or "").replace("-", " ").split())[:60]


def file_sha256(fileobj):
    h = hashlib.sha256()
    while chunk := fileobj.read(1024 * 1024):
        h.update(chunk)
    return h.hexdigest()


def init_db():
    with db() as con:
        con.executescript(SCHEMA)
        for table, col, decl in MIGRATIONS:
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
            if col not in cols:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        if con.execute("SELECT COUNT(*) FROM tags").fetchone()[0] == 0:
            con.executemany("INSERT INTO tags(name, category) VALUES(?, ?)", default_tags())
        # verze indexu 1: AI výsledek se indexuje jako text, ne syrový JSON
        if con.execute("PRAGMA user_version").fetchone()[0] < 1:
            for (pid,) in con.execute("SELECT id FROM pieces").fetchall():
                reindex_piece(con, pid)
            con.execute("PRAGMA user_version = 1")
        # verze 2: otisky souborů nahraných před detekcí duplicit
        if con.execute("PRAGMA user_version").fetchone()[0] < 2:
            for r in con.execute("SELECT id, files, stored_name FROM uploads").fetchall():
                names = json.loads(r["files"] or "[]") or [r["stored_name"]]
                hashes = []
                for n in names:
                    if n and (ORIGINALS / n).is_file():
                        with open(ORIGINALS / n, "rb") as fh:
                            hashes.append(file_sha256(fh))
                con.execute("UPDATE uploads SET hashes = ? WHERE id = ?", (json.dumps(hashes), r["id"]))
            con.execute("PRAGMA user_version = 2")
        # verze 3: tónina a obsazení z už uložených výsledků AI (první stránka skladby)
        if con.execute("PRAGMA user_version").fetchone()[0] < 3:
            for r in con.execute(
                    "SELECT pc.id, (SELECT ai_json FROM pages WHERE piece_id = pc.id AND ai_json IS NOT NULL "
                    "ORDER BY position LIMIT 1) AS j FROM pieces pc WHERE music_key = '' AND instrumentation = ''"
            ).fetchall():
                d = json.loads(r["j"] or "{}")
                con.execute("UPDATE pieces SET music_key = ?, instrumentation = ? WHERE id = ?",
                            (clean_field(d.get("tonina")), clean_field(d.get("obsazeni")), r["id"]))
            con.execute("PRAGMA user_version = 3")


def get_or_create_tag(con, name, category=""):
    name = name.strip()
    if not name:
        return None
    row = con.execute("SELECT id FROM tags WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
    if row:
        return row["id"]
    return con.execute("INSERT INTO tags(name, category) VALUES(?, ?)", (name, category)).lastrowid


def add_piece_tag(con, piece_id, name, source="user"):
    tid = get_or_create_tag(con, name)
    if tid:
        con.execute(
            "INSERT OR IGNORE INTO piece_tags(piece_id, tag_id, source) VALUES(?, ?, ?)",
            (piece_id, tid, source),
        )


def piece_tag_names(con, piece_id):
    return [r["name"] for r in con.execute(
        "SELECT t.name FROM tags t JOIN piece_tags pt ON pt.tag_id = t.id "
        "WHERE pt.piece_id = ? ORDER BY t.category, t.name", (piece_id,))]


def dehyphen(text):
    """Text písně: 'Ti - chá noc' -> 'Tichá noc', aby šel najít."""
    return re.sub(r"(\w)\s*[-–]\s*(?=\w)", r"\1", text or "")


def ai_text(ai_json):
    """Z JSON výsledku AI jen hodnoty (bez klíčů a uvozovek) – pro hledání i úryvky."""
    if not ai_json:
        return ""
    try:
        data = json.loads(ai_json)
    except ValueError:
        return ""
    out = []

    def walk(v):
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(data)
    return " · ".join(x for x in out if x.strip())


def reindex_piece(con, piece_id):
    """Přepočítá fulltextový index pro všechny stránky skladby."""
    con.execute("DELETE FROM search_fts WHERE piece_id = ?", (piece_id,))
    piece = con.execute("SELECT * FROM pieces WHERE id = ?", (piece_id,)).fetchone()
    if not piece:
        return
    head = " ".join([piece["title"], piece["composer"], piece["notes"], piece["lyrics"] or "",
                     " ".join(piece_tag_names(con, piece_id))])
    for p in con.execute("SELECT id, ocr_text, ai_json FROM pages WHERE piece_id = ?", (piece_id,)):
        con.execute(
            "INSERT INTO search_fts(piece_id, page_id, content) VALUES(?, ?, ?)",
            (piece_id, p["id"], f"{head}\n{p['ocr_text'] or ''}\n{dehyphen(p['ocr_text'])}\n{ai_text(p['ai_json'])}"),
        )


def cleanup_empty_pieces(con):
    ids = [r[0] for r in con.execute(
        "SELECT id FROM pieces WHERE NOT EXISTS (SELECT 1 FROM pages WHERE piece_id = pieces.id)")]
    for pid in ids:
        con.execute("DELETE FROM piece_tags WHERE piece_id = ?", (pid,))
        con.execute("DELETE FROM search_fts WHERE piece_id = ?", (pid,))
        con.execute("DELETE FROM pieces WHERE id = ?", (pid,))
    con.execute("DELETE FROM annotations WHERE page_id NOT IN (SELECT id FROM pages)")
    con.execute("DELETE FROM piece_history WHERE piece_id NOT IN (SELECT id FROM pieces)")


HISTORY_FIELDS = ("title", "composer", "music_key", "instrumentation", "notes", "lyrics")
HISTORY_KEEP = 200  # záznamů na skladbu


def piece_snapshot(con, pid):
    r = con.execute(f"SELECT {', '.join(HISTORY_FIELDS)} FROM pieces WHERE id = ?", (pid,)).fetchone()
    snap = {f: r[f] or "" for f in HISTORY_FIELDS} if r else {}
    snap["tags"] = json.dumps(sorted(piece_tag_names(con, pid)), ensure_ascii=False)
    return snap


def log_changes(con, pid, before, source):
    """Zapíše do historie pole, která se od snímku `before` změnila (prázdné původní hodnoty ne – není co vracet)."""
    after = piece_snapshot(con, pid)
    for field, old in before.items():
        if old != after.get(field) and old not in ("", "[]"):
            con.execute("INSERT INTO piece_history(piece_id, field, old_value, new_value, source, changed_at) "
                        "VALUES(?, ?, ?, ?, ?, ?)", (pid, field, old, after[field], source, now()))
    con.execute("DELETE FROM piece_history WHERE piece_id = ? AND id NOT IN "
                "(SELECT id FROM piece_history WHERE piece_id = ? ORDER BY id DESC LIMIT ?)", (pid, pid, HISTORY_KEEP))
