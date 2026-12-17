"""Nahrání → stránky → OCR → skladby → hledání, úpravy, export a použití výsledků AI."""
import io
import shutil
import time

import pymupdf as fitz
import pytest
from PIL import Image, ImageDraw, ImageFont

from app import ai
from app.db import db

from conftest import FONT, make_pdf, upload, wait_done

KOLEDY = [
    ("Tichá noc", "Tichá noc, svatá noc,\njala bol, nebe stál.\nFranz Gruber"),
    (None, "Druhá sloka pokračuje,\nstále stejná skladba."),
    ("Rolničky", "Kdopak vám to zvoní,\nrolničky, rolničky,\nvánoční koleda."),
]
SBORNIK_PDF = make_pdf(KOLEDY)


def pieces_of(client, uid):
    items = client.get("/api/pieces?limit=500").json()["items"]
    # vložený font v testovacím PDF vrací mezery jako pevné mezery – pro porovnání je sjednotíme
    return [{**p, "title": p["title"].replace("\xa0", " ")} for p in items if p["upload_id"] == uid]


@pytest.fixture(scope="module")
def sbornik(client):
    uid = upload(client, "sbornik_koled.pdf", SBORNIK_PDF, tags="Na vystoupení")
    u = wait_done(client, uid)
    assert u["status"] == "done" and u["page_count"] == 3
    return uid


def test_rozdeleni_podle_nadpisu(client, sbornik):
    ps = sorted(pieces_of(client, sbornik), key=lambda p: p["id"])
    assert [p["title"] for p in ps] == ["Tichá noc", "Rolničky"]
    assert [p["page_count"] for p in ps] == [2, 1]
    for p in ps:
        assert "Na vystoupení" in p["tags"]  # štítek zadaný při nahrání
        assert "Koledy" in p["tags"]          # pravidlo / AI


def test_stranky_a_original(client, sbornik):
    p = pieces_of(client, sbornik)[0]
    for url in (f"/files/page/{p['first_page']}.jpg", f"/files/thumb/{p['first_page']}.jpg",
                f"/files/page/{p['first_page']}.pdf"):
        r = client.get(url)
        assert r.status_code == 200 and len(r.content) > 500, url
    r = client.get(f"/api/uploads/{sbornik}/original")
    assert r.status_code == 200 and r.content == SBORNIK_PDF  # originál beze změny (F-08)


@pytest.mark.parametrize("q", ["kdopak vam", "KDOPAK VÁM", "rolni", "zvoni"])
def test_hledani_bez_diakritiky(client, sbornik, q):
    hits = client.get("/api/pieces", params={"q": q}).json()["items"]
    assert any(h["title"] == "Rolničky" for h in hits), q
    assert any("«" in (h["snippet"] or "") for h in hits)  # zvýrazněná shoda (K-03)


def test_filtr_stitku(client, sbornik):
    tags = {t["name"]: t for t in client.get("/api/tags").json()}
    assert tags["Na vystoupení"]["count"] >= 2
    ids = f"{tags['Na vystoupení']['id']},{tags['Koledy']['id']}"
    items = client.get("/api/pieces", params={"tags": ids}).json()["items"]
    assert {i["title"].replace("\xa0", " ") for i in items} >= {"Tichá noc", "Rolničky"}


def test_rozdelit_spojit_upravit_export(client):
    uid = upload(client, "jedna.pdf", make_pdf([("Ave Maria", "Ave Maria, gratia plena,\nDominus tecum.")] +
                                              [(None, f"Pokračování strana {i}, text.") for i in (2, 3)]))
    wait_done(client, uid)
    [p] = pieces_of(client, uid)
    detail = client.get(f"/api/pieces/{p['id']}").json()
    pages = [pg["id"] for pg in detail["pages"]]
    assert len(pages) == 3

    assert client.post(f"/api/pieces/{p['id']}/split", json={"page_id": pages[0]}).status_code == 400
    new = client.post(f"/api/pieces/{p['id']}/split", json={"page_id": pages[2]}).json()["new_piece"]
    assert len(client.get(f"/api/pieces/{p['id']}").json()["pages"]) == 2
    assert len(client.get(f"/api/pieces/{new}").json()["pages"]) == 1

    merged = client.post(f"/api/pieces/{p['id']}/merge", json={"other_id": new}).json()
    assert [pg["id"] for pg in merged["pages"]] == pages
    assert client.get(f"/api/pieces/{new}").status_code == 404  # prázdná skladba zmizela

    r = client.patch(f"/api/pieces/{p['id']}", json={"title": "Ave Maria (Schubert)", "tags": ["Svatba"]})
    assert r.json()["user_edited"] == 1 and [t["name"] for t in r.json()["tags"]] == ["Svatba"]

    assert client.post(f"/api/pages/{pages[1]}/rotate", json={"deg": 90}).status_code == 200
    with fitz.open(stream=client.get(f"/files/page/{pages[1]}.pdf").content) as d:
        assert d[0].rotation == 90

    pdf = client.get("/api/export.pdf", params={"items": f"s{p['id']},p{pages[0]}", "name": "Svatba"})
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    with fitz.open(stream=pdf.content) as d:
        assert len(d) == 4  # skladba (3 strany) + jedna stránka navíc

    # D-08: smazání jde do koše, dá se obnovit; natrvalo až forever=1
    listed = lambda **kw: [i["id"] for i in client.get("/api/pieces", params={"limit": 500, **kw}).json()["items"]]
    assert client.delete(f"/api/pieces/{p['id']}").status_code == 200
    assert client.get(f"/api/pieces/{p['id']}").json()["deleted_at"]
    assert p["id"] not in listed() and p["id"] in listed(trash=1)
    assert client.get("/api/stats").json()["trash"] >= 1
    assert client.post(f"/api/pieces/{p['id']}/restore").status_code == 200
    assert p["id"] in listed() and p["id"] not in listed(trash=1)
    client.delete(f"/api/pieces/{p['id']}")
    assert client.delete(f"/api/pieces/{p['id']}", params={"forever": 1}).status_code == 200
    assert client.get(f"/api/pieces/{p['id']}").status_code == 404
    for pg in pages:
        assert client.get(f"/files/page/{pg}.jpg").status_code == 404


def test_ai_rozdeli_skladbu_a_doplni_udaje(client):
    """Bez nadpisů OCR vytvoří jednu skladbu; AI pozná začátek druhé skladby (Z-05, Z-06)."""
    pdf = make_pdf([(None, "[[AI:Narodil se Kristus Pán]] první stránka textu."),
                    (None, "pokračování první skladby, další text."),
                    (None, "[[AI:Pásli ovce Valaši]] začátek druhé skladby.")])
    uid = upload(client, "scan_0001.pdf", pdf)
    wait_done(client, uid)
    ps = sorted(pieces_of(client, uid), key=lambda p: p["id"])
    assert [(p["title"], p["page_count"]) for p in ps] == [("Narodil se Kristus Pán", 2), ("Pásli ovce Valaši", 1)]
    d = client.get(f"/api/pieces/{ps[0]['id']}").json()
    assert d["composer"] == "Test Skladatel"
    assert (d["music_key"], d["instrumentation"]) == ("G dur", "klavír")  # K-09, „G-dur“ sjednoceno
    assert "Štítek co neexistuje" not in [t["name"] for t in d["tags"]]  # AI nezakládá nové štítky
    assert any(t["name"] == "Koledy" and t["source"] in ("ai", "auto") for t in d["tags"])


def test_ai_neprepise_rucni_upravu(client):
    """Z-09: co uživatelka opravila ručně, AI při dalším použití výsledků nepřepíše."""
    uid = upload(client, "scan_0002.pdf", make_pdf([(None, "[[AI:Název od AI]] nějaký text stránky.")]))
    wait_done(client, uid)
    [p] = pieces_of(client, uid)
    assert p["title"] == "Název od AI"
    client.patch(f"/api/pieces/{p['id']}", json={"title": "Můj název"})
    with db() as con:
        ai.apply_upload(con, uid)
    assert client.get(f"/api/pieces/{p['id']}").json()["title"] == "Můj název"


def test_vypadek_ai(client):
    """Kritérium 7: chyba AI nezastaví nahrání, skladba má OCR název a stránka stav chyby."""
    uid = upload(client, "scan_0003.pdf", make_pdf([("Večerní píseň", "[[AI:CHYBA]] text písně na stránce.")]))
    wait_done(client, uid)
    [p] = pieces_of(client, uid)
    d = client.get(f"/api/pieces/{p['id']}").json()
    assert d["title"].replace("\xa0", " ") == "Večerní píseň"
    assert d["pages"][0]["ai_status"] == "error"


def test_nepodporovany_soubor_preskocen(client):
    r = client.post("/api/upload", files=[("files", ("virus.exe", b"MZ", "application/octet-stream"))])
    assert r.status_code == 200 and r.json() == {"uploads": [], "skipped": ["virus.exe"], "duplicates": [],
                                                 "zprava": "Nahráno souborů: 0. Přeskočeno (nepodporovaný formát): virus.exe"}


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract není nainstalovaný (běží v Dockeru / CI)")
def test_fotka_ocr(client):
    """Fotka listu na tmavém stole → vyčištění + Tesseract najde nadpis a text (Z-02, Z-03)."""
    page = Image.new("RGB", (1240, 1754), "white")
    dr = ImageDraw.Draw(page)
    big = ImageFont.truetype(FONT, 80) if FONT else ImageFont.load_default()
    small = ImageFont.truetype(FONT, 36) if FONT else ImageFont.load_default()
    dr.text((180, 160), "Hájej dadej", font=big, fill="black")
    for i, line in enumerate(["Hajej dadej, andílku,", "spinkej sladce chvilku,", "maminka tu bude stát."]):
        dr.text((160, 700 + i * 60), line, font=small, fill="black")
    for y in range(1100, 1600, 20):  # notová osnova
        dr.line((120, y, 1120, y), fill="black", width=3)
    photo = Image.new("RGB", (1700, 2200), (60, 45, 35))
    photo.paste(page.rotate(4, expand=True, fillcolor=(60, 45, 35)), (150, 150))
    buf = io.BytesIO()
    photo.save(buf, "JPEG", quality=90)

    uid = upload(client, "IMG_0001.jpg", buf.getvalue())
    u = wait_done(client, uid, timeout=180)
    assert u["status"] == "done"
    [p] = pieces_of(client, uid)
    d = client.get(f"/api/pieces/{p['id']}").json()
    assert d["pages"][0]["ocr_status"] == "done"
    assert "andilku" in d["pages"][0]["ocr_text"].lower().replace("í", "i")
    assert any(h["id"] == p["id"] for h in client.get("/api/pieces", params={"q": "spinkej"}).json()["items"])


def test_razeni(client):
    """K-07: podle názvu (bez ohledu na diakritiku), podle skladatele, bez názvu na konec."""
    uid = upload(client, "razeni.pdf", make_pdf([("A", "a"), ("B", "b"), ("C", "c")]), split="each")
    wait_done(client, uid)
    a, b, c = sorted(p["id"] for p in pieces_of(client, uid))
    client.patch(f"/api/pieces/{a}", json={"title": "Žabí píseň", "composer": "Bach"})
    client.patch(f"/api/pieces/{b}", json={"title": "", "composer": ""})  # bez názvu i skladatele
    client.patch(f"/api/pieces/{c}", json={"title": "Ave verum", "composer": "Schubert"})

    def order(sort):
        items = client.get("/api/pieces", params={"sort": sort, "limit": 500}).json()["items"]
        return [i["id"] for i in items if i["id"] in (a, b, c)]

    assert order("title") == [c, a, b]
    assert order("composer") == [a, c, b]
    assert order("new") == [c, b, a]  # stejný čas nahrání → novější id první
    r = client.get("/api/pieces", params={"sort": "title", "limit": 1, "offset": 1}).json()
    assert len(r["items"]) == 1 and r["total"] >= 3


def test_duplicita(client):
    """F-09: stejný soubor podruhé nenahrát; po smazání skladeb ho jde nahrát znovu."""
    data = make_pdf([("Duplicitní píseň", "jen jednou")])
    uid = upload(client, "dup.pdf", data)
    wait_done(client, uid)
    r = client.post("/api/upload", files=[("files", ("kopie.pdf", data, "application/pdf")),
                                          ("files", ("jina.pdf", make_pdf([("Jiná", "x")]), "application/pdf"))]).json()
    assert r["duplicates"] == [{"file": "kopie.pdf", "existing": "dup.pdf"}] and len(r["uploads"]) == 1
    assert "Už je v knihovně" in r["zprava"]
    wait_done(client, r["uploads"][0])
    for p in pieces_of(client, uid):
        client.delete(f"/api/pieces/{p['id']}")
    again = client.post("/api/upload", files=[("files", ("dup.pdf", data, "application/pdf"))]).json()
    assert again["duplicates"] == [] and len(again["uploads"]) == 1
    wait_done(client, again["uploads"][0])


def db_rows(sql, *args):
    from app.db import db
    with db() as con:
        return con.execute(sql, args).fetchall()


def test_kos_po_30_dnech_a_vysypani(client):
    """D-08: po 30 dnech se koš sám vysype, AI v koši nepočítá, Vysypat koš smaže vše."""
    from app import main
    from app.db import db
    uid = upload(client, "kos.pdf", make_pdf([("Do koše", "a"), ("Taky", "b")]), split="each")
    wait_done(client, uid)
    old, new = sorted(p["id"] for p in pieces_of(client, uid))
    for pid in (old, new):
        client.delete(f"/api/pieces/{pid}")
    with db() as con:
        con.execute("UPDATE pieces SET deleted_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (old,))
        con.execute("UPDATE pages SET ai_status = 'pending' WHERE piece_id = ?", (new,))  # jako by AI ještě běžela
        con.execute("UPDATE pages SET ai_status = 'trash' WHERE piece_id = ?", (new,))
    client.get("/api/stats")  # údržba koše běží i při načtení přehledu
    assert client.get(f"/api/pieces/{old}").status_code == 404
    assert client.get(f"/api/pieces/{new}").status_code == 200
    ai_status = lambda: {r[0] for r in db_rows("SELECT ai_status FROM pages WHERE piece_id = ?", new)}
    from app import ai
    ai.wake()
    time.sleep(1)
    assert ai_status() == {"trash"}  # v koši AI stránku nezpracuje
    client.post(f"/api/pieces/{new}/restore")
    wait_done(client, uid)
    assert ai_status() == {"done"}  # po obnovení AI pokračuje
    client.delete(f"/api/pieces/{new}")
    assert client.delete("/api/trash").status_code == 200
    assert client.get(f"/api/pieces/{new}").status_code == 404 and client.get("/api/stats").json()["trash"] == 0
    assert main.TRASH_DAYS == 30


def test_sestavy_na_serveru(client):
    """E-04: uložené sestavy – vytvořit, přepsat, seznam, smazat; neplatná položka se odmítne."""
    items = [{"k": "s1", "label": "Tichá noc", "sub": "2 stránky", "thumb": 1}, {"k": "p7", "label": "Strana 3"}]
    s = client.post("/api/setlists", json={"name": "Půlnoční", "items": items}).json()
    assert s["name"] == "Půlnoční" and s["items"][0] == items[0] and s["items"][1]["k"] == "p7"
    s2 = client.put(f"/api/setlists/{s['id']}", json={"name": "Půlnoční 2026", "items": items[:1]}).json()
    assert s2["id"] == s["id"] and len(s2["items"]) == 1
    assert [x["name"] for x in client.get("/api/setlists").json()] == ["Půlnoční 2026"]
    assert client.post("/api/setlists", json={"name": "x", "items": [{"k": "drop table"}]}).status_code == 422
    assert client.post("/api/setlists", json={"name": "", "items": []}).status_code == 422
    assert client.put("/api/setlists/9999", json={"name": "x", "items": []}).status_code == 404
    client.delete(f"/api/setlists/{s['id']}")
    assert client.get("/api/setlists").json() == []


def test_presun_stranky(client):
    """D-07: změna pořadí ve skladbě, přesun do jiné skladby, prázdná skladba zmizí."""
    uid = upload(client, "presun.pdf", make_pdf([("Prvni", "a"), (None, "b"), (None, "c")]), split="one")
    wait_done(client, uid)
    src = pieces_of(client, uid)[0]["id"]
    uid2 = upload(client, "cil.pdf", make_pdf([("Cil", "x")]), split="one")
    wait_done(client, uid2)
    dst = pieces_of(client, uid2)[0]["id"]
    pages = lambda pid: [pg["id"] for pg in client.get(f"/api/pieces/{pid}").json()["pages"]]
    a, b, c = pages(src)
    assert client.post(f"/api/pages/{c}/move", json={"piece_id": src, "position": 0}).json()["source_exists"]
    assert pages(src) == [c, a, b]
    client.post(f"/api/pages/{c}/move", json={"piece_id": src, "position": 99})
    assert pages(src) == [a, b, c]
    r = client.post(f"/api/pages/{b}/move", json={"piece_id": dst}).json()
    assert r["source_exists"] and pages(src) == [a, c] and pages(dst)[-1] == b
    client.post(f"/api/pages/{a}/move", json={"piece_id": dst, "position": 0})
    assert not client.post(f"/api/pages/{c}/move", json={"piece_id": dst}).json()["source_exists"]
    assert client.get(f"/api/pieces/{src}").status_code == 404
    assert pages(dst)[0] == a and pages(dst)[-2:] == [b, c]
    assert client.post("/api/pages/999999/move", json={"piece_id": dst}).status_code == 404


def test_filtry_tonina_obsazeni(client):
    """K-09: ruční tónina/obsazení, nabídka filtrů (bez skladeb v koši), filtrování seznamu, doplnění ze staré AI."""
    import json
    from app.db import init_db
    uid = upload(client, "filtry.pdf", make_pdf([("Jedna", "a"), ("Dva", "b"), ("Tri", "c")]), split="each")
    wait_done(client, uid)
    p1, p2, p3 = sorted(p["id"] for p in pieces_of(client, uid))
    client.patch(f"/api/pieces/{p1}", json={"music_key": "Es-dur", "instrumentation": "varhany"})
    client.patch(f"/api/pieces/{p2}", json={"music_key": "es dur"})
    client.patch(f"/api/pieces/{p3}", json={"music_key": "c moll"})
    fc = client.get("/api/facets").json()
    es = next(f for f in fc["music_key"] if f["value"].lower() == "es dur")
    assert es["count"] >= 2 and any(f["value"] == "varhany" for f in fc["instrumentation"])
    ids = lambda **kw: {i["id"] for i in client.get("/api/pieces", params={"limit": 500, **kw}).json()["items"]}
    assert {p1, p2} <= ids(key="Es dur") and p3 not in ids(key="Es dur")
    assert p1 in ids(key="es-dur", instr="Varhany") and p2 not in ids(key="es-dur", instr="Varhany")
    client.delete(f"/api/pieces/{p3}")
    assert not any(f["value"] == "c moll" for f in client.get("/api/facets").json()["music_key"])
    # starší databáze: údaje se doplní z uloženého výsledku AI
    with db() as con:
        con.execute("UPDATE pieces SET music_key = '', instrumentation = '' WHERE id = ?", (p2,))
        con.execute("UPDATE pages SET ai_json = ? WHERE piece_id = ?",
                    (json.dumps({"tonina": "F  dur", "obsazeni": "zpěv a klavír"}), p2))
        con.execute("PRAGMA user_version = 2")
    init_db()
    d = client.get(f"/api/pieces/{p2}").json()
    assert (d["music_key"], d["instrumentation"]) == ("F dur", "zpěv a klavír")


def test_poznamky_pres_noty(client):
    """H-08: uložit, načíst, otočit se stránkou, kontrola vstupu, v záloze, smazání se stránkou."""
    import io
    import json
    import zipfile
    uid = upload(client, "poznamky.pdf", make_pdf([("Prstoklad", "a")]), split="one")
    wait_done(client, uid)
    pid = pieces_of(client, uid)[0]["id"]
    page = client.get(f"/api/pieces/{pid}").json()["pages"][0]["id"]
    url = f"/api/pages/{page}/annotations"
    assert client.get(url).json() == {"strokes": []}
    stroke = {"c": "#1d4ed8", "w": 0.004, "p": [[0.1, 0.2], [0.3, 0.4]]}
    assert client.put(url, json={"strokes": [stroke]}).status_code == 200
    assert client.get(url).json()["strokes"] == [stroke]
    assert client.put(url, json={"strokes": [{**stroke, "c": "red; x"}]}).status_code == 422
    client.post(f"/api/pages/{page}/rotate", json={"deg": 90})
    assert client.get(url).json()["strokes"][0]["p"] == [[0.8, 0.1], [0.6, 0.3]]  # (x, y) → (1 − y, x)
    with zipfile.ZipFile(io.BytesIO(client.get("/api/backup.zip").content)) as z:
        meta = json.loads(z.read("knihovna.json"))
    assert next(p for p in meta["pieces"] if p["id"] == pid)["annotations"]["1"][0]["c"] == "#1d4ed8"
    client.put(url, json={"strokes": []})
    assert client.get(url).json() == {"strokes": []}
    # tisk: červená čára vlevo uprostřed otočené stránky musí v PDF být vlevo uprostřed, ne jinde
    import pymupdf as fitz
    client.put(url, json={"strokes": [{"c": "#ff0000", "w": 0.02, "p": [[0.05, 0.5], [0.3, 0.5]]}]})
    with fitz.open(stream=client.get("/api/export.pdf", params={"items": f"p{page}"}).content) as d:
        pix = d[0].get_pixmap(dpi=40)
    red = lambda fx, fy: pix.pixel(int(fx * pix.width), int(fy * pix.height))[:3] == (255, 0, 0)
    assert pix.width > pix.height and red(0.17, 0.5) and not red(0.83, 0.5) and not red(0.5, 0.17)
    client.put(url, json={"strokes": [stroke]})
    client.delete(f"/api/pages/{page}")
    with db() as con:
        assert con.execute("SELECT COUNT(*) FROM annotations WHERE page_id = ?", (page,)).fetchone()[0] == 0
    assert client.put(url, json={"strokes": [stroke]}).status_code == 404


def test_oblibene_a_naposledy_hrane(client):
    """K-08: hvězdička nemění user_edited, filtr fav=1, řazení played dává hrané dopředu."""
    uid = upload(client, "oblibene.pdf", make_pdf([("Prvni", "a"), ("Druha", "b"), ("Treti", "c")]), split="each")
    wait_done(client, uid)
    a, b, c = sorted(p["id"] for p in pieces_of(client, uid))
    assert client.patch(f"/api/pieces/{b}", json={"favorite": True}).json()["user_edited"] == 0
    favs = client.get("/api/pieces", params={"fav": 1}).json()
    assert [p["id"] for p in favs["items"]] == [b] and favs["items"][0]["favorite"] is True
    client.post(f"/api/pieces/{a}/played")
    time.sleep(1.1)  # now() má přesnost na sekundy
    client.post(f"/api/pieces/{c}/played")
    ids = [p["id"] for p in client.get("/api/pieces", params={"sort": "played", "limit": 500}).json()["items"]]
    assert ids[:2] == [c, a] and b in ids[2:]
    assert client.post("/api/pieces/999999/played").status_code == 404


def _noty(seeds):
    """PDF s „notami“ (osnovy + náhodné noty), seed = obsah stránky."""
    import random
    d = fitz.open()
    for seed in seeds:
        rnd, p = random.Random(seed), d.new_page()
        for s in range(9):
            y0 = 120 + s * 78
            for k in range(5):
                p.draw_line((50, y0 + k * 7), (545, y0 + k * 7), width=0.6)
            for _ in range(rnd.randint(18, 30)):
                x, y = rnd.uniform(70, 530), y0 + rnd.randint(-2, 10) * 3.5
                p.draw_circle((x, y), 3.2, fill=(0, 0, 0))
                p.draw_line((x + 3, y), (x + 3, y - 22), width=0.8)
    data = d.tobytes()
    d.close()
    return data


def test_stejna_stranka_v_jinem_souboru(client):
    """F-09: stránka, která už je v knihovně z jiného PDF, se v detailu nové skladby ohlásí; jiná ne."""
    ua = upload(client, "sbornik-a.pdf", _noty([101]), split="one")
    wait_done(client, ua)
    a = pieces_of(client, ua)[0]["id"]
    ub = upload(client, "sbornik-b.pdf", _noty([202, 101]), split="each")
    wait_done(client, ub)
    b1, b2 = sorted(p["id"] for p in pieces_of(client, ub))
    assert client.get(f"/api/pieces/{b1}").json()["same_pages"] == []
    same = client.get(f"/api/pieces/{b2}").json()["same_pages"]
    assert [(s["other_piece"], s["position"], s["other_position"]) for s in same] == [(a, 1, 1)]
    client.delete(f"/api/pieces/{a}")  # v koši se už nehlásí
    assert client.get(f"/api/pieces/{b2}").json()["same_pages"] == []
    client.post(f"/api/pieces/{a}/restore")


def test_historie_uprav(client):
    """D-08: ruční změna se zapíše, vrácení přes PATCH obnoví hodnotu i štítky; smazaná skladba historii nenechá."""
    import json
    uid = upload(client, "historie.pdf", make_pdf([("Puvodni nazev", "a")]), split="one")
    wait_done(client, uid)
    pid = pieces_of(client, uid)[0]["id"]
    old_title = client.get(f"/api/pieces/{pid}").json()["title"]
    client.patch(f"/api/pieces/{pid}", json={"title": "Nový název", "tags": ["Koledy", "Svatba"]})
    client.patch(f"/api/pieces/{pid}", json={"tags": ["Svatba"]})
    hist = client.get(f"/api/pieces/{pid}/history").json()
    assert all(h["source"] == "user" for h in hist)
    title = next(h for h in hist if h["field"] == "title")
    tags = hist[0]  # nejnovější: odebrání štítku Koledy
    assert title["old_value"] == old_title and title["new_value"] == "Nový název"
    assert tags["field"] == "tags" and json.loads(tags["old_value"]) == ["Koledy", "Svatba"]
    n = len(hist)
    client.patch(f"/api/pieces/{pid}", json={"title": title["old_value"], "tags": json.loads(tags["old_value"])})
    p = client.get(f"/api/pieces/{pid}").json()
    assert p["title"] == old_title and sorted(t["name"] for t in p["tags"]) == ["Koledy", "Svatba"]
    assert len(client.get(f"/api/pieces/{pid}/history").json()) == n + 2  # i vrácení je změna
    client.delete(f"/api/pieces/{pid}", params={"forever": 1})
    with db() as con:
        assert con.execute("SELECT COUNT(*) FROM piece_history WHERE piece_id = ?", (pid,)).fetchone()[0] == 0
