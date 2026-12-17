"""Převod not do digitální podoby (MusicXML) pomocí Audiverisu.

MusicXML jde otevřít v MuseScore, Sibeliu, Finale, Dorico… – noty se dají přehrát,
transponovat nebo upravit. Aplikace je umí i zobrazit (OpenSheetMusicDisplay).
Funguje dobře na tištěné noty (i z fotky), na ručně psané spíš ne.
"""
import logging
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from . import ai, config
from .db import db

log = logging.getLogger("notovnik.omr")
_wake = threading.Event()


def wake():
    _wake.set()


def piece_dir(piece_id) -> Path:
    return config.OMR_DIR / str(piece_id)


def files(piece_id):
    d = piece_dir(piece_id)
    return sorted(p.name for p in d.glob("*.mxl")) if d.exists() else []


def invalidate(con, piece_id):
    """Po změně stránek skladby je potřeba převod udělat znovu."""
    shutil.rmtree(piece_dir(piece_id), ignore_errors=True)
    con.execute("UPDATE pieces SET omr_status = 'pending', omr_error = NULL WHERE id = ? AND omr_status != 'off'",
                (piece_id,))
    wake()


def run(piece_id):
    from .processing import build_export  # pozdní import kvůli cyklu

    with db() as con:
        page_ids = [r[0] for r in con.execute("SELECT id FROM pages WHERE piece_id = ? ORDER BY position", (piece_id,))]
        con.execute("UPDATE pieces SET omr_status = 'running' WHERE id = ?", (piece_id,))
    if not page_ids:
        return
    with tempfile.TemporaryDirectory(prefix="omr-") as tmp:
        src = Path(tmp) / f"skladba-{piece_id}.pdf"
        src.write_bytes(build_export(page_ids))
        out = Path(tmp) / "out"
        res = subprocess.run([config.AUDIVERIS_BIN, "-batch", "-export", "-output", str(out), str(src)],
                             capture_output=True, timeout=config.OMR_TIMEOUT)
        found = sorted(out.rglob("*.mxl"))
        if not found:
            tail = (res.stdout + res.stderr).decode(errors="ignore").strip().splitlines()[-3:]
            raise RuntimeError(("Audiveris found no music. " if config.CONTENT_LANG == "en" else "Audiveris nenašel žádné noty. ")
                               + " ".join(tail)[:300])
        d = piece_dir(piece_id)
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        for i, f in enumerate(found, 1):
            shutil.copy(f, d / (f"cast-{i}.mxl" if len(found) > 1 else "noty.mxl"))


def worker():
    log.info("Převod not do MusicXML zapnut (%s)", config.AUDIVERIS_BIN)
    with db() as con:  # po restartu
        con.execute("UPDATE pieces SET omr_status = 'pending' WHERE omr_status = 'running'")
    while True:
        # skladba je připravená, když je nahrání zpracované a AI (pokud běží) už stránky prošla
        ai_cond = "AND NOT EXISTS (SELECT 1 FROM pages WHERE piece_id = pc.id AND ai_status = 'pending')" \
            if ai.provider() else ""
        with db() as con:
            row = con.execute(
                "SELECT pc.id FROM pieces pc JOIN uploads u ON u.id = pc.upload_id "
                f"WHERE pc.omr_status = 'pending' AND pc.deleted_at IS NULL AND u.status = 'done' {ai_cond} ORDER BY pc.id LIMIT 1").fetchone()
        if not row:
            _wake.wait(30)
            _wake.clear()
            continue
        try:
            run(row[0])
            status, err = "done", None
        except Exception as e:
            log.warning("Převod skladby %s selhal: %s", row[0], e)
            status, err = "error", str(e)[:500]
        with db() as con:
            # mezitím se mohla skladba změnit (invalidate) – pak nepřepisovat
            con.execute("UPDATE pieces SET omr_status = ?, omr_error = ? WHERE id = ? AND omr_status = 'running'",
                        (status, err, row[0]))
