"""Úplnost anglického slovníku (app/static/i18n.js) a manifest podle jazyka."""
import json
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")
I18N_JS = (STATIC / "i18n.js").read_text(encoding="utf-8")
EN = json.loads(re.search(r"const EN = (\{.*?\n\});", I18N_JS, re.S).group(1))
CZ = re.compile(r"[ěščřžýáíéůúňťďĚŠČŘŽÝÁÍÉŮÚŇŤĎ]")


def keys_used():
    keys = set(re.findall(r"\bt\('((?:[^'\\]|\\.)*)'", APP_JS))
    for m in re.finditer(r"plural\([^,]+, '([^']*)', '[^']*', '([^']*)'\)", APP_JS):  # anglicky jen 1 / víc
        keys.update(m.groups())
    keys.update(re.findall(r": '([^']*)'", re.search(r"const STATUS = \{(.*?)\};", APP_JS).group(1)))
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    keys.update(re.findall(r"data-i18n>([^<]+)<", html))
    keys.update(re.findall(r'aria-label="([^"]+)"', html))
    keys.update(re.findall(r'placeholder="([^"]+)"', html))
    main = (STATIC.parent / "main.py").read_text(encoding="utf-8")
    keys.update(re.findall(r'HTTPException\(\d+, "([^"]+)"\)', main))  # hlášky API překládá klient
    return keys


def test_vse_prelozeno():
    missing = sorted(k for k in keys_used() if k not in EN)
    assert not missing, missing


def test_zadny_cesky_text_mimo_t():
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", APP_JS, flags=re.S)
    code = re.sub(r"\bt\('(?:[^'\\]|\\.)*'", "", code)
    code = re.sub(r"plural\([^)]*\)", "", code)
    code = re.sub(r"const STATUS = \{.*?\};", "", code)
    code = code.replace("'Nepřihlášeno'", "")  # interní značka chyby, nepřekládá se
    bad = [line.strip() for line in code.splitlines() if CZ.search(line)]
    assert not bad, bad
    assert not re.search(r"\b(let|const|var) t\b", APP_JS)  # zastínilo by funkci t()


def test_manifest_podle_jazyka(client):
    assert client.get("/manifest.webmanifest", headers={"Accept-Language": "cs-CZ,cs;q=0.9"}).json()["name"] == "Notovník"
    assert client.get("/manifest.webmanifest", headers={"Accept-Language": "en-US"}).json()["name"] == "SheetShelf"
