"""Základní automatické štítkování podle textu (OCR + název souboru)."""
import re
import unicodedata

from . import config

# CONTENT_LANG=en: v kódu jsou štítky česky (vnitřní jména), do databáze jdou přeložené
TAG_EN = {
    "Koledy": "Christmas", "Velikonoce": "Easter", "Svatba": "Wedding", "Pohřeb": "Funeral",
    "Liturgie": "Liturgy", "Klavír sólo": "Piano solo", "Čtyřručně": "Piano four hands",
    "Doprovod zpěvu": "Vocal accompaniment", "Sbor": "Choir", "Varhany": "Organ",
    "Housle a klavír": "Violin and piano", "Klasika": "Classical", "Lidové": "Folk",
    "Filmová hudba": "Film music", "Muzikál": "Musical", "Etuda": "Étude",
    "Ke cvičení": "To practise", "Repertoár": "Repertoire",
}
CATEGORY_EN = {"Příležitost": "Occasion", "Obsazení": "Instrumentation", "Žánr": "Genre", "Stav": "Status"}
COMPOSER_EN = {"P. I. Čajkovskij": "P. I. Tchaikovsky"}


def tag_name(name):
    return TAG_EN.get(name, name) if config.CONTENT_LANG == "en" else name


def category_name(name):
    return CATEGORY_EN.get(name, name) if config.CONTENT_LANG == "en" else name


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.lower())


# štítek -> seznam regulárních výrazů (na textu bez diakritiky, malými písmeny)
TAG_RULES = {
    "Koledy": [r"\bvanoc", r"\bnarodil se", r"\bbetlem", r"\bjezulat", r"\bpastyr", r"\bpastusk",
               r"\bnesem vam", r"\bticha noc", r"\bchristmas", r"\bxmas\b", r"\bnoel\b", r"\bweihnacht",
               r"\bjingle bell", r"\bsilent night", r"\badeste fideles", r"\bstille nacht",
               r"\btannenbaum", r"\brolnick", r"\bkoled", r"\bcarol\b", r"\bjesisku", r"\bkristus se narodil"],
    "Velikonoce": [r"\bvelikonoc", r"\beaster\b", r"\bostern\b", r"\bvzkrisen"],
    "Liturgie": [r"\bkyrie\b", r"\bsanctus\b", r"\bagnus dei\b", r"\bmissa\b", r"\bmse\b",
                 r"\balle?luj?a\b", r"\bzalm\b", r"\bpsalm\b", r"\bkancional"],
    "Svatba": [r"\bwedding\b", r"\bsvatebn", r"\bhochzeit", r"\bbridal\b"],
    "Čtyřručně": [r"\bctyrruc", r"\bfour hands\b", r"\b4 hands\b", r"\ba quatre mains\b",
                  r"\bvierhandig", r"\bpiano duet\b", r"\bprimo\b.*\bsecondo\b"],
    "Sbor": [r"\bsatb\b", r"\bsbor\b", r"\bchoir\b", r"\bsoprano?\b.*\balt(o)?\b.*\btenor"],
    "Varhany": [r"\bvarhan", r"\borgan\b", r"\borgel\b", r"\bmanual\b.*\bpedal\b"],
    "Doprovod zpěvu": [r"\bvoice and piano\b", r"\bzpev a klavir", r"\bgesang und klavier", r"\bvocal\b"],
    "Etuda": [r"\betud", r"\betude\b"],
    "Muzikál": [r"\bmusical\b", r"\bmuzikal"],
    "Lidové": [r"\blidov", r"\bfolk song\b", r"\bvolkslied"],
}

# Kanonické jméno -> vzory
COMPOSERS = {
    "J. S. Bach": [r"\bbach\b"], "W. A. Mozart": [r"\bmozart\b"], "L. van Beethoven": [r"\bbeethoven\b"],
    "F. Chopin": [r"\bchopin\b"], "F. Schubert": [r"\bschubert\b"], "R. Schumann": [r"\bschumann\b"],
    "J. Haydn": [r"\bhaydn\b"], "G. F. Händel": [r"\bhaendel\b", r"\bhandel\b"], "F. Liszt": [r"\bliszt\b"],
    "J. Brahms": [r"\bbrahms\b"], "P. I. Čajkovskij": [r"\bcajkovsk", r"\btchaikovsk", r"\btschaikowsk"],
    "C. Debussy": [r"\bdebussy\b"], "E. Grieg": [r"\bgrieg\b"], "A. Dvořák": [r"\bdvorak\b"],
    "B. Smetana": [r"\bsmetana\b"], "L. Janáček": [r"\bjanacek\b"], "F. Mendelssohn": [r"\bmendelssohn"],
    "M. Clementi": [r"\bclementi\b"], "C. Czerny": [r"\bczerny\b", r"\bcerny\b"], "E. Satie": [r"\bsatie\b"],
    "S. Rachmaninov": [r"\brachmanin"], "M. Ravel": [r"\bravel\b"], "A. Vivaldi": [r"\bvivaldi\b"],
    "Z. Fibich": [r"\bfibich\b"], "B. Martinů": [r"\bmartinu\b"], "J. J. Ryba": [r"\bryba\b"],
    "F. Burgmüller": [r"\bburgmuller\b", r"\bburgmueller\b"], "Y. Tiersen": [r"\btiersen\b"],
    "L. Einaudi": [r"\beinaudi\b"],
}
CLASSICAL = set(COMPOSERS) - {"Y. Tiersen", "L. Einaudi"}


def auto_tags(text: str):
    """Vrátí (seznam štítků, odhad skladatele)."""
    t = norm(text)
    tags = [tag for tag, pats in TAG_RULES.items() if any(re.search(p, t) for p in pats)]
    composer = ""
    for name, pats in COMPOSERS.items():
        if any(re.search(p, t) for p in pats):
            composer = name
            if name in CLASSICAL and "Klasika" not in tags:
                tags.append("Klasika")
            break
    if config.CONTENT_LANG == "en":
        composer = COMPOSER_EN.get(composer, composer)
    return [tag_name(t) for t in tags], composer


_BORING = re.compile(r"^(img|image|scan|sken|naskenovan|dokument|document|photo|foto|file|soubor|untitled|bez nazvu)",
                     re.I)


def meaningful_filename(stem: str) -> bool:
    s = norm(stem).strip()
    if not s or _BORING.match(s):
        return False
    letters = sum(c.isalpha() for c in s)
    return letters >= 3 and letters / max(len(s), 1) > 0.4


def clean_filename_title(stem: str) -> str:
    s = re.sub(r"[_]+", " ", stem)
    s = re.sub(r"\s+", " ", s).strip(" -.")
    return s[:1].upper() + s[1:] if s else s


def plausible_title(text: str) -> bool:
    text = text.strip()
    if len(text) < 3 or len(text) > 80:
        return False
    letters = sum(c.isalpha() for c in text)
    return letters >= 3 and letters / len(text.replace(" ", "")) > 0.75
