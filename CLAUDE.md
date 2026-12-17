# Notovník – pokyny pro Clauda

Domácí archiv not pro klavíristku (iPhone + iPad). Kompletní zadání, stav a plán:
**[ZADANI.md](ZADANI.md)** – před prací ho přečti. Návod pro správce: [README.md](README.md) (anglicky, hlavní) a [README.cs.md](README.cs.md) (česky).

## Zásady
- Komunikace, UI texty, logy, komentáře a commit zprávy **česky**.
- Kód už pokrývá milníky M1–M5. **Navazuj na existující kód, nepřepisuj ho znovu.**
- Po dokončení položky ze zadání přepni její stav v `ZADANI.md` (⬜ → 🟡 → ✅) a doplň README, mění-li se provoz – **vždy obě verze** (`README.md` anglicky, `README.cs.md` česky).
- Ruční úpravy uživatelky mají vždy přednost před AI (`pieces.user_edited`).
- Nepřidávej frameworky ani build krok do frontendu (vanilla JS PWA), žádné CDN – vše přibalit do `app/static/vendor/`.
- Každý nový text v UI piš česky přes `t('…')` a doplň anglický překlad do `EN` v `app/static/i18n.js`
  (hlídá to `tests/test_preklady.py`, včetně hlášek `HTTPException` v API).
- Po změně souborů PWA zvyš verzi cache v `app/static/sw.js` (`notovnik-shell-vN`).
- Změny DB jen přes `MIGRATIONS` / `PRAGMA user_version` v `app/db.py` – existující data se nesmí ztratit.
- Tajemství nikdy do repozitáře; nová nastavení do `app/config.py` + `.env.example` + tabulka v obou README.

## Spuštění pro vývoj
```bash
pip install -r requirements.txt          # + systémově tesseract-ocr(-ces,-eng,-deu)
DATA_DIR=./data APP_TOKEN=tajne AI_PROVIDER=off uvicorn app.main:app --reload --port 8000
```
- Bez Cloudflare se přihlašuje heslem `APP_TOKEN` (`POST /api/login {"token": "..."}`).
- AI lze vyzkoušet bez klíče proti napodobenému Ollama serveru (`AI_PROVIDER=ollama`, `OLLAMA_URL`).
- Docker: `docker compose up -d --build` (profily `tunnel` = cloudflared, `ai` = ollama).

## Ověřování změn
- Testy: `python -m pytest -q tests` (z kořene repa; AI je v testech napodobená, PDF se generují s textovou
  vrstvou, takže lokálně stačí bez Tesseractu – test fotky se pak přeskočí). GitHub Actions (`.github/workflows/testy.yml`)
  sestaví Docker image a spustí testy v něm, včetně Tesseractu.
- API: `fastapi.testclient.TestClient` používej v `with TestClient(app) as c:` (jinak neproběhne startup).
- UI: Playwright se zařízeními `iPad Pro 11` a `iPhone 15`. Spodní lišta je `position: fixed` a překrývá
  prvky – klikej přes `el.click()` v `$eval`, ne `page.click`.
- Testovací noty: nejsnáz vysázet v LilyPondu do PDF; „fotku“ udělat perspektivním zkreslením + stínem.

## Poučení z vývoje
- Obraz kontejneru je **ubuntu:24.04** (Audiveris .deb je pro Ubuntu 24.04). Audiveris se rozbaluje
  `dpkg-deb -x` (postinst padá na xdg menu) a potřebuje `libgtk-3-0t64` i v dávkovém režimu.
- OpenCV `HoughLinesP` vrací různé tvary – vždy `lines.reshape(-1, 4)`.
- PyMuPDF importuj jako `import pymupdf as fitz`.
- Audiveris nečte text písně – ten dodává AI (`text_pisne`).
- Anthropic SDK (2.22+) stojí na `httpx2`; v testech mockuj přes `httpx2.MockTransport`.
- iOS Safari: přesměrování na přihlášení Cloudflare se v `fetch` projeví jako `opaqueredirect` –
  `api()` v `app.js` ho zachytí a ukáže výzvu k novému přihlášení.
