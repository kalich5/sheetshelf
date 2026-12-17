"""Záloha celé knihovny do ZIPu (E-05)."""
import io
import json
import zipfile

import pymupdf as fitz

from conftest import make_pdf, upload, wait_done


def test_zaloha_zip(client):
    uid = upload(client, "zaloha.pdf", make_pdf([("Zálohová píseň", "Tichá noc, svatá noc"), (None, "druhá strana")]),
                 split="one")
    wait_done(client, uid)
    pid = client.get("/api/uploads").json()[0]["pieces"][0]["id"]
    client.patch(f"/api/pieces/{pid}", json={"title": 'Píseň: "A/B"', "lyrics": "Tichá noc", "tags": ["Koledy"]})
    client.post("/api/setlists", json={"name": "Vánoce", "items": [{"k": f"s{pid}", "label": "Píseň"}]})
    from app import omr
    omr.piece_dir(pid).mkdir(parents=True, exist_ok=True)
    (omr.piece_dir(pid) / "noty.mxl").write_bytes(b"PK-mxl")  # jako by Audiveris už noty převedl

    r = client.get("/api/backup.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "attachment" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.testzip() is None
    meta = json.loads(z.read("knihovna.json"))
    p = next(x for x in meta["pieces"] if x["id"] == pid)
    assert p["title"] == 'Píseň: "A/B"' and p["lyrics"] == "Tichá noc" and p["tags"] == ["Koledy"]
    assert p["source_file"] == "zaloha.pdf"
    assert p["pdf"] == f"skladby/{pid:04d} Píseň_ _A_B_.pdf"  # nebezpečné znaky pryč, diakritika zůstává
    assert p["musicxml"] == [f"musicxml/{pid:04d} Píseň_ _A_B_/noty.mxl"] and z.read(p["musicxml"][0]) == b"PK-mxl"
    with fitz.open(stream=z.read(p["pdf"]), filetype="pdf") as d:
        assert d.page_count == 2
    # každá skladba s PDF v metadatech má soubor v ZIPu
    assert {x["pdf"] for x in meta["pieces"] if x["pdf"]} <= set(z.namelist())
    assert any(t["name"] == "Koledy" for t in meta["tags"])
    assert [s["name"] for s in meta["setlists"]] == ["Vánoce"]


def test_zaloha_vyzaduje_prihlaseni(client, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "APP_TOKEN", "tajne")
    client.cookies.clear()
    assert client.get("/api/backup.zip").status_code == 401
