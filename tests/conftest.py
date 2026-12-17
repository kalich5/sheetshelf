"""Společné nastavení testů: dočasný DATA_DIR, napodobená AI, jeden TestClient pro celé sezení.

Spouštět z kořene repozitáře:  python -m pytest -q tests
"""
import os
import re
import tempfile
import time
from pathlib import Path

# Konfigurace se čte při importu app.config – proto musí být nastavená dřív než import aplikace.
os.environ.update({
    "DATA_DIR": tempfile.mkdtemp(prefix="notovnik-test-"),
    "AI_PROVIDER": "ollama",          # AI je zapnutá, ale analyze_page je napodobená níže
    "OLLAMA_URL": "http://ollama-neexistuje",
    "OMR_ENABLED": "0",
    "APP_TOKEN": "",
    "CF_ACCESS_TEAM_DOMAIN": "",
    "CF_ACCESS_AUD": "",
})

import pymupdf as fitz  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ai  # noqa: E402
from app.main import app  # noqa: E402


def fake_analyze(page_id, ocr_text, tag_names):
    """Napodobená AI: značka [[AI:Název]] v textu stránky = tady začíná skladba „Název“."""
    if "[[AI:CHYBA]]" in ocr_text:
        raise RuntimeError("simulovaná chyba AI")
    m = re.search(r"\[\[AI:(.+?)\]\]", ocr_text)
    return {
        "zacatek_skladby": bool(m), "nazev": m.group(1) if m else "", "skladatel": "Test Skladatel" if m else "",
        "upravil": "", "druh": "koleda", "obsazeni": "klavír" if m else "", "tonina": "G-dur" if m else "",
        "takt": "", "jazyk_textu": "",
        "text_pisne": "", "stitky": ["Koledy", "Štítek co neexistuje"], "popis": "",
    }


ai.analyze_page = fake_analyze  # worker si funkci hledá v modulu při každém volání

FONT = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf",
                         "C:/Windows/Fonts/arial.ttf") if Path(f).exists()), None)


def make_pdf(pages):
    """pages = [(nadpis nebo None, text)] → PDF s textovou vrstvou (OCR se pak obejde bez Tesseractu)."""
    doc = fitz.open()
    kw = {"fontname": "f0", "fontfile": FONT} if FONT else {}
    for title, body in pages:
        page = doc.new_page()  # A4 na výšku: 595 × 842
        if title:
            page.insert_text((60, 90), title, fontsize=24, **kw)
        y = 340  # tělo až pod horní třetinou, aby se nepletlo do odhadu nadpisu
        for line in body.splitlines():
            page.insert_text((60, y), line, fontsize=11, **kw)
            y += 16
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # with = proběhne startup (DB + vlákna zpracování)
        yield c


def upload(client, name, data, **form):
    r = client.post("/api/upload", files=[("files", (name, data, "application/octet-stream"))], data=form)
    assert r.status_code == 200, r.text
    return r.json()["uploads"][0]


def wait_done(client, uid, timeout=90):
    """Počká, až nahrání doběhne včetně (napodobené) AI."""
    end = time.time() + timeout
    while time.time() < end:
        u = next((u for u in client.get("/api/uploads?limit=500").json() if u["id"] == uid), None)
        if u and u["status"] in ("done", "error") and u["ai_pending"] == 0:
            return u
        time.sleep(0.2)
    raise AssertionError(f"Nahrání {uid} nedoběhlo do {timeout} s")
