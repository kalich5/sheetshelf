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


# ------------------------------------------------------------------ jazyk obsahu serveru (CONTENT_LANG)
def test_obsah_cesky_vychozi():
    from app import ai, config, db, tagging
    assert config.CONTENT_LANG == "cs"
    assert db.default_tags() == db.DEFAULT_TAGS
    assert ai.prompt_template() is ai.PROMPT
    assert tagging.auto_tags("Tichá noc")[0] == ["Koledy"]


def test_obsah_anglicky(monkeypatch):
    from app import ai, config, db, tagging
    monkeypatch.setattr(config, "CONTENT_LANG", "en")
    tags = db.default_tags()
    assert ("Christmas", "Occasion") in tags and ("Piano solo", "Instrumentation") in tags
    assert {n for n, _ in tags} == set(tagging.TAG_EN.values()) | {"Pop", "Jazz"}
    assert {c for _, c in tags} == set(tagging.CATEGORY_EN.values())
    assert tagging.auto_tags("Silent night – W. A. Mozart") == (["Christmas", "Classical"], "W. A. Mozart")
    assert tagging.auto_tags("Čajkovskij: Louskáček")[1] == "P. I. Tchaikovsky"
    prompt = ai.prompt_template().format(tags="Christmas, Folk", ocr="")
    assert "in English" in prompt and "Christmas, Folk" in prompt
    assert set(ai.DRUH_EN) == set(ai.DRUHY)


def test_vnitrni_jmena_stitku_jsou_ve_vychozich():
    """Štítky z pravidel a z AI musí mít překlad, jinak by v anglickém režimu vznikaly české štítky."""
    from app import ai, db, tagging
    names = {n for n, _ in db.DEFAULT_TAGS}
    assert set(tagging.TAG_RULES) <= names and set(ai.DRUH_TAG.values()) <= names
    assert names - {"Pop", "Jazz"} == set(tagging.TAG_EN)
