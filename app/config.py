import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "./data")).resolve()
# Heslo do aplikace i token pro iOS zkratku. Prázdné = bez přihlášení (jen pro vývoj).
APP_TOKEN = os.environ.get("APP_TOKEN", "")
# Cloudflare Access: tým (xyz.cloudflareaccess.com) a "Application Audience (AUD) Tag"
CF_ACCESS_TEAM_DOMAIN = os.environ.get("CF_ACCESS_TEAM_DOMAIN", "").replace("https://", "").strip("/")
CF_ACCESS_AUD = os.environ.get("CF_ACCESS_AUD", "")
SECRET_KEY = os.environ.get("SECRET_KEY") or APP_TOKEN or "dev-secret"
OCR_LANGS = os.environ.get("OCR_LANGS", "ces+eng+deu")
# Jazyk obsahu serveru: výchozí štítky, automatické štítky a odpovědi AI ("cs" nebo "en").
# Nastav před prvním spuštěním – existující štítky v databázi se nepřejmenují.
CONTENT_LANG = "en" if os.environ.get("CONTENT_LANG", "cs").strip().lower() == "en" else "cs"
# AI rozpoznávání: "claude", "ollama", "off", nebo prázdné = automaticky podle toho, co je nastavené
AI_PROVIDER = os.environ.get("AI_PROVIDER", "").strip().lower()
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
# Lokální AI (Ollama)
OLLAMA_URL = os.environ.get("OLLAMA_URL", "").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5vl:7b")
PHOTO_CLEANUP = os.environ.get("PHOTO_CLEANUP", "1") == "1"
VIEW_DPI = int(os.environ.get("VIEW_DPI", "200"))
OCR_DPI = int(os.environ.get("OCR_DPI", "300"))

# Převod not do MusicXML (Audiveris). OMR_ENABLED=0 vypne.
AUDIVERIS_BIN = os.environ.get("AUDIVERIS_BIN", "/opt/audiveris/bin/Audiveris")
OMR_ENABLED = os.environ.get("OMR_ENABLED", "1") == "1" and Path(AUDIVERIS_BIN).exists()
OMR_TIMEOUT = int(os.environ.get("OMR_TIMEOUT", "1800"))

ORIGINALS = DATA_DIR / "originals"
OMR_DIR = DATA_DIR / "musicxml"
PAGES = DATA_DIR / "pages"
DB_PATH = DATA_DIR / "notovnik.db"

for d in (DATA_DIR, ORIGINALS, PAGES, OMR_DIR):
    d.mkdir(parents=True, exist_ok=True)
