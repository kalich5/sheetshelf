# Notovník – zadání projektu

> Domácí archiv not pro klavíristku. Fotka nebo PDF z telefonu → server noty přečte,
> rozdělí na skladby, otaguje a zpřístupní k hledání, hraní z iPadu a tisku.

| | |
|---|---|
| **Verze zadání** | 1.0 (prosinec 2026) |
| **Uživatelka** | klavíristka (hlavní uživatelka) |
| **Správce** | manžel – provozuje domácí server |
| **Jazyk aplikace** | čeština |
| **Stav** | kód v tomto repozitáři už pokrývá milníky M1–M5 – co je hotové, má ✅ (kap. 13); navazujeme, nic se nepíše znovu |

Legenda priorit: **M** = musí být (MVP) · **S** = mělo by být · **C** = může být později
Legenda stavu: ✅ hotovo v prototypu · 🟡 částečně · ⬜ zbývá

---

## 1. Cíl a motivace

Uživatelka má velkou sbírku not – část digitálně (PDF stažená z internetu, skeny), část jen na papíře.
Noty se těžko hledají, papírové se ztrácejí a na vystoupení je potřeba rychle poskládat program.

Cílem je **jedno místo pro všechny noty**, které:

1. přijme noty z telefonu nebo iPadu jedním klepnutím (fotka stránky, PDF, obrázek ze Souborů),
2. **samo** pozná, co na stránkách je (název, skladatel, druh, text písně…), rozdělí sborníky
   na jednotlivé skladby a otaguje je,
3. umožní noty **najít** (podle názvu, skladatele, slov z textu písně, štítků),
4. umožní z not **hrát na iPadu** a **tisknout / exportovat PDF**,
5. převede noty i do **digitální notové podoby** (MusicXML) pro MuseScore apod.,
6. běží **doma** na vlastním serveru, data neopouštějí domácnost (kromě volání AI, viz kap. 8),
7. je dostupné odkudkoli, ale **bezpečně** – schované za Cloudflare tunelem.

### 1.1 Mimo rozsah (záměrně ne)

- Více nezávislých uživatelů s oddělenými knihovnami (jde o jednu domácí knihovnu).
- Editor not (úpravy se dělají v MuseScore nad exportovaným MusicXML).
- Nativní aplikace z App Store – stačí PWA.
- Sdílení not s cizími lidmi přes veřejné odkazy.
- Přehrávání zvuku / doprovodu.

---

## 2. Uživatelé a zařízení

| Kdo | Zařízení | Co dělá |
|---|---|---|
| Uživatelka | **iPhone** | fotí papírové noty, nahrává PDF, hledá, kontroluje rozpoznání |
| Uživatelka | **iPad** | hraje z not (u klavíru, u někoho na návštěvě), skládá sestavy |
| Uživatelka | tiskárna | tiskne vybrané skladby nebo celou sestavu |
| Manžel | iPhone, PC | správa serveru, zálohy, nastavení Cloudflare |

**Server:** starý domácí počítač AMD, 128 GB RAM, virtuální stroj (Linux), Docker.
Výkon není omezení – lze provozovat i lokální AI model a OMR.

---

## 3. Hlavní scénáře použití

**S1 – Vyfotit papírové noty.** Uživatelka otevře Notovník na iPhonu → *Nahrát* → *Vyfotit stránku*,
postupně nafotí 3 stránky jedné písně, nechá zaškrtnuté „Spojit fotky do jednoho souboru“ a odešle.
Do minuty se skladba objeví v knihovně s názvem, skladatelem a štítky; fotky jsou vyrovnané,
bez stínů a pozadí stolu.

**S2 – Nahrát sborník PDF.** Stáhne z e-mailu 40stránkový sborník koled, v Safari → *Sdílet* →
zkratka *Do Notovníku* (nebo v aplikaci *Vybrat soubory*). Server sborník rozdělí na jednotlivé
koledy, každou pojmenuje a otaguje „Koledy“.

**S3 – Najít skladbu.** Napíše „kdopak vam“ (bez diakritiky) – najde Rolničky podle textu písně.
Nebo klepne na štítek *Koledy* + *Doprovod zpěvu*.

**S4 – Zkontrolovat rozpoznání.** Na kartě *Ke kontrole* (s počtem na odznaku) projde nové skladby,
opraví název, přidá štítek, případně rozdělí špatně spojené / spojí špatně rozdělené stránky,
otočí stránku. Potvrdí „Zkontrolováno“.

**S5 – Hrát z iPadu.** Otevře skladbu → *Hrát*. Na šířku vidí dvě stránky vedle sebe, listuje
klepnutím na okraj, přejetím nebo **Bluetooth pedálem**. Displej po dobu hraní nezhasne.

**S6 – Připravit program vystoupení.** Do *Sestavy* přidá 8 skladeb, seřadí je, pojmenuje
„Vánoční koncert 20. 12.“ a buď je přehraje v jednom kuse na iPadu, nebo vytiskne jako jedno PDF.

**S7 – Digitální noty.** U skladby zobrazí převedené noty (MusicXML), stáhne `.mxl`
a otevře v MuseScore – transponuje do jiné tóniny pro zpěváka.

**S8 – Offline u klavíru.** Skladby, které nedávno hrála (nebo jsou v sestavě), jdou otevřít
i bez připojení (iPad u známých bez Wi-Fi). *(priorita S)*

---

## 4. Funkční požadavky

### 4.1 Nahrávání

| ID | Požadavek | Prio | Stav |
|---|---|---|---|
| F-01 | Nahrání PDF, JPG, PNG, HEIC (iPhone fotky) z telefonu i iPadu | M | ✅ |
| F-02 | Přímé focení fotoaparátem z PWA (stránku po stránce) | M | ✅ |
| F-03 | Více fotek najednou lze **spojit do jedné skladby** v daném pořadí; pořadí jde upravit, fotku odebrat | M | ✅ |
| F-04 | Při nahrání lze volitelně zvolit, co soubor obsahuje: *poznat automaticky* / *jedna skladba* / *každá stránka zvlášť* | M | ✅ |
| F-05 | Při nahrání lze rovnou přidat štítky (základní otagování na telefonu) | M | ✅ |
| F-06 | Nahrávání přes **iOS Zkratku** (menu Sdílet → „Do Notovníku“) | S | ✅ |
| F-07 | Velké soubory (sborníky 100+ stran, 200 MB) – nahrání nesmí spadnout, zpracování běží na pozadí | M | ✅ |
| F-08 | Originál se vždy uchová beze změny (lze ho stáhnout) | M | ✅ |
| F-09 | Detekce duplicit – upozornit, když se nahraje stejné PDF / stejná stránka znovu | C | 🟡 (stejný soubor se nenahraje a aplikace upozorní; stejná stránka v jiném souboru ✅ – otisk obrázku, upozornění v detailu nové skladby; nová fotka téže stránky ⬜, otisk ji nepozná) |
| F-10 | Fronta nahrávání při výpadku sítě (odeslat, až bude připojení) | C | ✅ (čeká v IndexedDB zařízení, odešle se při startu, návratu do aplikace nebo obnovení sítě – jen s otevřenou aplikací; na iPhonu neověřeno) |

### 4.2 Zpracování na serveru

| ID | Požadavek | Prio | Stav |
|---|---|---|---|
| Z-01 | PDF se rozdělí na **jednotlivé stránky**, každá se uloží samostatně (obrázek pro zobrazení, náhled, jednostránkové PDF) | M | ✅ |
| Z-02 | **Vyčištění fotek**: najít list papíru, srovnat perspektivu, narovnat podle osnov, odstranit stíny / zabarvení | M | ✅ |
| Z-03 | **OCR** textu (čeština, angličtina, němčina) – název, skladatel, text písně | M | ✅ (latina není potřeba, viz kap. 17) |
| Z-04 | Do stránkových PDF se vloží neviditelná textová vrstva (hledání v PDF, kopírování) | S | ✅ |
| Z-05 | **AI rozpoznání** každé stránky (kap. 8): začíná tu skladba? název, skladatel, úprava, druh, obsazení, tónina, takt, jazyk, text písně, štítky, popis | M | ✅ |
| Z-06 | **Automatické dělení** vícestránkového souboru na skladby podle toho, kde skladba začíná | M | ✅ |
| Z-07 | Bez AI (výpadek, chybí klíč) aplikace funguje dál – záložní rozpoznání z OCR a pravidel | M | ✅ |
| Z-08 | **OMR** – převod not na **MusicXML** (Audiveris) | S | ✅ |
| Z-09 | Ruční zásahy mají přednost: AI nikdy nepřepíše, co uživatelka ručně opravila | M | ✅ |
| Z-10 | Zpracování je na pozadí a odolné vůči restartu (rozpracované se po startu dokončí) | M | ✅ |
| Z-11 | Stav zpracování je vidět v aplikaci (zpracovává se / čeká na AI / hotovo / chyba) | M | ✅ |
| Z-12 | Rozpoznání lze u skladby spustit znovu (AI i OMR) | S | ✅ |
| Z-13 | Ručně psané noty – alespoň OCR názvu a zařazení přes AI (OMR u nich nemusí fungovat) | S | 🟡 |

### 4.3 Knihovna, štítky a hledání

| ID | Požadavek | Prio | Stav |
|---|---|---|---|
| K-01 | Knihovna jako mřížka karet s náhledem první stránky, názvem, skladatelem, počtem stran, štítky | M | ✅ |
| K-02 | **Fulltext**: název, skladatel, poznámky, text písně, OCR, výsledek AI; **bez ohledu na diakritiku** a velikost písmen; prefixové hledání („rolni“) | M | ✅ |
| K-03 | Ve výsledku je vidět úryvek se zvýrazněnou shodou | S | ✅ |
| K-04 | Filtrování podle štítků (kombinace více štítků = průnik), u štítku počet skladeb | M | ✅ |
| K-05 | Výchozí sada štítků (kap. 7.2), správa štítků: přidat, přejmenovat, sloučit, smazat, kategorie | M | ✅ |
| K-06 | U každé skladby: datum nahrání, z jakého souboru a které stránky pochází | M | ✅ |
| K-07 | Řazení: naposledy nahrané, podle názvu, podle skladatele | S | ✅ (volba v Knihovně, pamatuje se v zařízení; „ch“ se řadí pod c) |
| K-08 | Oblíbené / naposledy hrané | C | ✅ (☆ u skladby, filtr ★ Oblíbené, řazení „Naposledy hrané“; hraní bez připojení se nezapíše) |
| K-09 | Hledání podle tóniny, obsazení, druhu (strukturovaná pole z AI) | C | ✅ (pole Tónina/Obsazení u skladby – z AI nebo ručně, filtry v Knihovně; druh = štítky; ověřeno s napodobenou AI) |

### 4.4 Detail skladby a úpravy

| ID | Požadavek | Prio | Stav |
|---|---|---|---|
| D-01 | Úprava názvu, skladatele, poznámek, textu písně, štítků | M | ✅ |
| D-02 | Stránky skladby: otočit, smazat, **rozdělit** skladbu od dané stránky, **spojit** s následující skladbou | M | ✅ |
| D-03 | Fronta **Ke kontrole** – nové a neověřené skladby; „Zkontrolováno“ / „Označit vše“ | M | ✅ |
| D-04 | Zobrazení rozpoznaného OCR textu | S | ✅ |
| D-05 | Digitální noty: zobrazit v prohlížeči, stáhnout `.mxl`, převést znovu | S | ✅ |
| D-06 | Smazání celé skladby (s potvrzením) | M | ✅ |
| D-07 | Přesun stránky do jiné skladby | C | ✅ (⇄ u stránky: dřív/později nebo hledání cílové skladby, na její konec) |
| D-08 | Historie změn / koš (obnovení smazaného do 30 dnů) | C | ✅ (koš: smazaná skladba jde 30 dní vrátit, pak se smaže sama; historie úprav: změny názvu, skladatele, tóniny, obsazení, poznámek, textu a štítků – ruční i od AI – s tlačítkem Vrátit, posledních 200 na skladbu) |

### 4.5 Hraní z iPadu

| ID | Požadavek | Prio | Stav |
|---|---|---|---|
| H-01 | Celoobrazovkový prohlížeč; na šířku **dvě stránky vedle sebe**, na výšku jedna | M | ✅ |
| H-02 | Listování: klepnutí na okraj, přejetí, klávesy / **Bluetooth pedál** (šipky, PageUp/Down, mezerník) | M | ✅ |
| H-03 | Displej nezhasíná (Wake Lock) | M | ✅ |
| H-04 | Ovládací lišta se schová, ukazuje název a číslo stránky | M | ✅ |
| H-05 | Hraní celé sestavy plynule (skladba za skladbou) | M | ✅ |
| H-06 | Ostré zobrazení na Retina displeji (rozlišení stránek ≥ 200 DPI) | M | ✅ |
| H-07 | Offline přístup k vybraným skladbám (S8) | S | ✅ (uložené + 20 naposledy hraných; obrazovka „V zařízení“; ukládání ověřeno v prohlížeči, skutečný iPad bez sítě neověřen) |
| H-08 | Poznámky / značky přes noty (prstoklad, dýchání) | C | ✅ (✎ v prohlížeči: 3 pera, guma, krok zpět; uložené na serveru u stránky; jsou i v tisku PDF (ne v záloze PDF ani pro OMR); Apple Pencil neověřen) |
| H-09 | Režim půl stránky (posun o polovinu, aby šlo číst dopředu) | C | ✅ (tlačítko ½ v prohlížeči, na výšku; pamatuje se v zařízení) |

### 4.6 Sestava, tisk a export

| ID | Požadavek | Prio | Stav |
|---|---|---|---|
| E-01 | Sestava: přidat skladby i jednotlivé stránky, změnit pořadí, odebrat, pojmenovat | M | ✅ |
| E-02 | Export do **jednoho PDF** (skladba / sestava) – tisk přes AirPrint, uložit do Souborů, sdílet | M | ✅ |
| E-03 | Export zachová kvalitu originálu (u PDF vektor, ne rastrový obrázek, pokud to jde) | S | 🟡 |
| E-04 | Sestava se pamatuje v zařízení; uložené sestavy na serveru (víc sestav, sdílené mezi iPhonem a iPadem) | S | ✅ (rozpracovaná v zařízení, „☁ Uložit na server“ + seznam uložených sestav) |
| E-05 | Export celé knihovny (záloha ZIP s PDF a metadaty JSON) | C | ✅ (`/api/backup.zip`, tlačítko dole v Knihovně) |
| E-06 | Tisk na domácí tiskárnu i mimo AirPrint (ze serveru přes CUPS) – jen pokud tiskárna AirPrint neumí | C | ✅ není potřeba (Epson WF-7840 umí AirPrint) |

---

## 5. Nefunkční požadavky

| ID | Požadavek |
|---|---|
| N-01 | **PWA** instalovatelná na plochu iPhonu/iPadu (ikona, celoobrazovkový režim, safe-area, tmavé pozadí při hraní) |
| N-02 | Ovládání palcem, velké cíle dotyku (≥ 44 px), čitelné písmo, celé česky |
| N-03 | Rychlost: knihovna do 1 s při 5 000 skladbách; hledání do 300 ms; stránka v prohlížeči do 1 s na domácím připojení |
| N-04 | Zpracování: běžná stránka (OCR + AI) do 30 s; OMR může trvat minuty, nesmí blokovat zbytek |
| N-05 | Kapacita: desetitisíce stránek; data na disku, ne v databázi |
| N-06 | **Data se nikdy neztratí**: originály zůstávají, SQLite ve WAL režimu, zálohovatelný adresář `data/` |
| N-07 | Nasazení jedním `docker compose up -d`, konfigurace přes `.env` |
| N-08 | Bez externích závislostí za běhu kromě AI API (žádné CDN – vše přibalené) |
| N-09 | Logy srozumitelné správci (česky), zdravotní kontrola kontejneru |
| N-10 | Prohlížeče: Safari iOS/iPadOS 17+; Chrome/Firefox/Safari na desktopu |

---

## 6. Architektura

```
 iPhone / iPad (PWA, Safari)          iOS Zkratka „Do Notovníku“
            │  HTTPS                              │  HTTPS + service token
            ▼                                     ▼
 ┌──────────────── Cloudflare (Access + Tunnel) ────────────────┐
 └───────────────────────────────┬──────────────────────────────┘
                                 │ cloudflared (kontejner)
 domácí server (VM, Docker)      ▼
 ┌──────────────────────────────────────────────────────────────┐
 │ notovnik (FastAPI, Python)                                   │
 │   ├─ REST API + statické soubory PWA                         │
 │   ├─ worker OCR      – PyMuPDF, OpenCV (fotky), Tesseract    │
 │   ├─ worker AI       – Claude API  (nebo lokální Ollama)     │
 │   └─ worker OMR      – Audiveris → MusicXML                  │
 │ data/  notovnik.db (SQLite+FTS5) · originals/ · pages/ ·     │
 │        musicxml/                                             │
 └──────────────────────────────────────────────────────────────┘
```

### 6.1 Technologie

| Vrstva | Volba | Proč |
|---|---|---|
| Backend | Python 3.12, **FastAPI**, uvicorn | jednoduché, výborné knihovny na PDF/obraz |
| DB | **SQLite** (WAL) + **FTS5** (`unicode61 remove_diacritics 2`) | žádný další server, hledání bez diakritiky |
| PDF | **PyMuPDF** | dělení, render stránek, export, textová vrstva |
| Fotky | **OpenCV**, Pillow + pillow-heif | detekce listu, perspektiva, srovnání, HEIC z iPhonu |
| OCR | **Tesseract** 5 (`ces+eng+deu`) | lokálně, zdarma |
| AI | **Claude API** (vision, strukturovaný JSON výstup); alternativa **Ollama** (`qwen2.5vl`) | spolehlivé čtení not, textu i ručního písma |
| OMR | **Audiveris** 5.x (CLI, batch) | open-source převod not → MusicXML |
| Frontend | **vanilla JS** PWA bez frameworku a bez build kroku, service worker | jednoduchá údržba, rychlé na iPadu |
| Noty v prohlížeči | **OpenSheetMusicDisplay** (přibalené) | vykreslení MusicXML |
| Nasazení | Docker (Ubuntu 24.04), docker compose, profily `tunnel`, `ai` | jeden příkaz |

### 6.2 Zpracování nahraného souboru (pipeline)

1. **Příjem** – uložit originál(y) do `originals/{upload_id}/`, záznam `uploads` (stav `processing`).
2. **Normalizace** – obrázky převést do PDF; fotky (detekce „vypadá jako fotka“) vyčistit (Z-02);
   více fotek spojit do jednoho PDF.
3. **Rozdělení na stránky** – každá stránka: JPG pro zobrazení (200 DPI), náhled, jednostránkové PDF.
4. **OCR** (300 DPI) – text + odhad názvu (velké písmo v horní čtvrtině), textová vrstva do PDF.
5. **Prvotní seskupení** – podle volby uživatelky / odhadu názvu, pravidlové štítky (regex, skladatelé).
   → skladby jsou hned vidět a dají se hledat.
6. **AI** (asynchronně, stránka po stránce) – strukturovaný výsledek (kap. 8), přeskupení stránek
   na skladby podle `zacatek_skladby` (jen pokud nic nebylo ručně upraveno), doplnění polí a štítků.
7. **OMR** (asynchronně, po AI) – PDF skladby → Audiveris → `musicxml/{piece_id}/noty.mxl`.
8. **Reindex** fulltextu po každé změně.

Každý krok je idempotentní; workery po restartu pokračují podle stavů v DB.

---

## 7. Datový model

### 7.1 Tabulky (SQLite) – tak, jak jsou v `app/db.py`

```
uploads    id, filename, stored_name, files(JSON – více fotek), uploaded_at, source(web|shortcut),
           status(queued|processing|done|error), error, page_count, initial_tags(JSON), split_mode(auto|one|each)
pieces     id, title, composer, notes, lyrics, created_at, upload_id, user_edited, needs_review,
           omr_status(pending|running|done|error|off), omr_error
pages      id, upload_id, piece_id, source_page (č. stránky v originálu), position (pořadí ve skladbě),
           created_at, ocr_text, ocr_status, title_guess, ai_status(pending|done|error), ai_json
tags       id, name UNIQUE NOCASE, category
piece_tags piece_id, tag_id, source(user|auto|ai)
search_fts piece_id, page_id, content   (FTS5, bez diakritiky; AI výsledek indexován jako text)
```

Nové sloupce se přidávají přes seznam `MIGRATIONS` (při startu), změny indexu přes `PRAGMA user_version`.

Soubory: `data/originals/…`, `data/pages/{page_id}.jpg|_thumb.jpg|.pdf`,
`data/musicxml/{piece_id}/noty.mxl`.

### 7.2 Výchozí štítky

| Kategorie | Štítky |
|---|---|
| Druh | Koledy, Liturgie, Lidové, Pop, Klasika, Etuda, Jazz |
| Obsazení | Klavír sólo, Doprovod zpěvu, Čtyřruční, Sbor, Varhany |
| Použití | Repertoár, Ke cvičení, Na vystoupení, Svatba, Pohřeb, Výuka |

Štítky od AI se vybírají **jen z existujících** (žádné vymýšlení nových); nové zakládá uživatelka.

---

## 8. Rozpoznávání pomocí AI

### 8.1 Poskytovatel

- **Výchozí: Claude API** (`AI_PROVIDER=claude`, `ANTHROPIC_API_KEY`), model nastavitelný (`CLAUDE_MODEL`).
- **Alternativa: Ollama** lokálně na serveru (`AI_PROVIDER=ollama`) – vše zůstane doma.
- **Vypnuto** (`off`) – funguje jen OCR + pravidla.

### 8.2 Vstup a výstup

Vstup: obrázek stránky (~1600 px) + OCR text jako nápověda + seznam povolených štítků.
Výstup: **striktní JSON schéma** (structured output):

| Pole | Význam |
|---|---|
| `zacatek_skladby` | bool – začíná na stránce nová skladba |
| `nazev`, `skladatel`, `upravil` | texty; „lidová“ u lidových písní |
| `druh` | výčet: koleda, duchovní / liturgická, lidová píseň, píseň (pop, muzikál, film), klasická skladba, etuda / cvičení, jazz, jiné |
| `obsazeni`, `tonina`, `takt`, `jazyk_textu` | texty |
| `text_pisne` | zpívaný text, slabiky spojené do slov, sloky po řádcích |
| `stitky` | podmnožina povolených štítků |
| `popis` | jedna věta česky |

### 8.3 Pravidla

- Na každou stránku jedno volání; výsledek uložit do `pages.ai_json` (lze kdykoli přepočítat).
- Ruční úpravy (`user_edited`) AI nepřepisuje; skladby se přeskupují jen dokud je nikdo neupravil.
- Chyba API → opakovat s odstupem (zatím jen vestavěné opakování SDK), po vyčerpání `ai_status=error`
  a ukázat ve stavu; aplikace funguje dál. Ručně jde spustit *Rozpoznat znovu*. ⬜ automatické pozdější
  doběhnutí chybných stránek.
- Logovat spotřebu tokenů a orientační cenu (`ai.PRICES`) u každého volání ✅; kontrola jedné stránky
  `python -m app.ai_check <soubor>` vypíše výsledek, tokeny a cenu ✅. Reálná cena za stránku → doplnit po M6.
- **Soukromí:** do AI odchází jen obrázek stránky a OCR text, nic dalšího. Kdo nechce, použije Ollama.

---

## 9. Digitalizace not (OMR / MusicXML)

- Audiveris v kontejneru, dávkový režim, timeout (`OMR_TIMEOUT`), jedna úloha naráz.
- Výstup `.mxl` ke skladbě; zobrazení v aplikaci (OpenSheetMusicDisplay), stažení, převod znovu.
- **Očekávání:** tištěné noty dobře, fotky po vyčištění srovnatelně se skeny; ručně psané a složité
  partitury s chybami. Text písně Audiveris nečte – ten dodává AI (pole `text_pisne`).
- MusicXML je **pomůcka** (transpozice, přehrání v MuseScore). K hraní a tisku slouží vždy originální stránky.

---

## 10. Bezpečnost a přístup

| ID | Požadavek |
|---|---|
| B-01 | Aplikace **není nikdy vystavená přímo** do internetu – jen přes **Cloudflare Tunnel** (`cloudflared` v compose, žádné otevřené porty na routeru) |
| B-02 | **Cloudflare Access** (přihlášení e-mailem/OTP nebo Google) jen pro povolené adresy domácnosti |
| B-03 | Aplikace **sama ověřuje** Access JWT (`Cf-Access-Jwt-Assertion` / cookie `CF_Authorization`): podpis RS256 proti klíčům týmu, `aud`, `iss`, expirace. Bez platného tokenu 401 |
| B-04 | iOS Zkratka používá **Cloudflare service token** (`CF-Access-Client-Id/Secret`) |
| B-05 | Pro přístup v domácí síti bez Cloudflare volitelně heslo `APP_TOKEN` (podepsaná httpOnly cookie) |
| B-06 | Vypršení Access session → aplikace ukáže srozumitelnou výzvu k novému přihlášení (ne bílou stránku) |
| B-07 | Tajemství (API klíče, tokeny) jen v `.env`, nikdy v repozitáři; `.env.example` bez hodnot |
| B-08 | Kontrola nahrávaných souborů (typ, velikost), bezpečné názvy souborů, žádné path traversal |
| B-09 | Bypass v Access jen pro statické soubory potřebné k instalaci PWA (manifest, ikony) |

---

## 11. Uživatelské rozhraní (obrazovky)

Spodní lišta: **Knihovna · Nahrát · Ke kontrole (odznak) · Sestava (odznak) · Štítky**

1. **Knihovna** – vyhledávací pole, řada štítků s počty, mřížka karet (náhled, název, skladatel,
   počet stran, štítky, značka „nové“, úryvek při hledání).
2. **Nahrát** – dvě velké volby *Vyfotit stránku* / *Vybrat soubory*, seznam vybraných fotek s náhledy
   a pořadím, „Spojit fotky do jednoho souboru“, *Co je v souboru?*, štítky, tlačítko Nahrát, průběh.
3. **Ke kontrole** – nové skladby k ověření, *Označit vše jako zkontrolované*, poslední nahrávání se stavem.
4. **Detail skladby** – název, skladatel, štítky; tlačítka *Hrát, Do sestavy, Tisk/PDF, Uložit do zařízení,
   Rozpoznat znovu, Zkontrolováno*; poznámky; text písně; *Digitální noty*; stránky (otočit / rozdělit /
   přidat do sestavy / smazat); odkud pochází; OCR text; smazat skladbu.
5. **Prohlížeč (hraní)** – celá obrazovka, 1/2 stránky dle orientace, lišta s názvem a číslem strany.
6. **Sestava** – seznam s posunem nahoru/dolů, název sestavy, *Hrát sestavu, Tisk/PDF, Uložit, Vyprázdnit*.
7. **Štítky** – správa štítků po kategoriích.
8. **Přihlášení** – jen když chybí Cloudflare session nebo pro heslo v domácí síti.

Snímky: [`docs/ukazka/`](docs/ukazka/).

Vzhled: teplé světlé pozadí („papír“), vínová akcentní barva, systémové písmo, v prohlížeči tmavé okolí.

---

## 12. API (přehled)

| Metoda | Cesta | Účel |
|---|---|---|
| POST | `/api/login` · GET `/api/me` | heslo (volitelné) · stav přihlášení |
| POST | `/api/upload` | multipart `files[]`, `tags`, `split=auto\|one\|each`, `merge`, `source` |
| GET | `/api/uploads` · `/api/uploads/{id}/original?i=` | historie nahrávání · originál |
| GET | `/api/stats` | počty ke kontrole, ve zpracování, čeká AI/OMR |
| GET | `/api/pieces?q=&tags=&review=&offset=&limit=` | knihovna / hledání |
| GET/PATCH/DELETE | `/api/pieces/{id}` | detail / úprava / smazání |
| POST | `/api/pieces/{id}/split` · `/merge` · `/ai` · `/omr` | rozdělit · spojit · znovu AI · znovu OMR |
| POST/DELETE | `/api/pages/{id}/rotate` · `/api/pages/{id}` | otočit · smazat stránku |
| GET | `/files/page/{id}.jpg\|.pdf` · `/files/thumb/{id}.jpg` | stránky |
| GET | `/files/omr/{piece_id}/{name}` | MusicXML |
| GET | `/api/export.pdf?items=p12,s5&name=` | PDF ze skladeb (`p`) a stránek (`s`) |
| GET/POST/PATCH/DELETE | `/api/tags[/{id}]` | štítky (PATCH umí i sloučit) |

Všechny `/api` a `/files` cesty vyžadují ověření (kap. 10).

---

## 13. Milníky

| Milník | Obsah | Stav |
|---|---|---|
| **M1 – Základ** | Docker, DB, nahrání PDF, dělení na stránky, OCR, knihovna, hledání, štítky, detail, export PDF | ✅ |
| **M2 – iPad a sestavy** | prohlížeč pro hraní, pedál, sestava, PWA instalace, iOS Zkratka | ✅ |
| **M3 – Fotky a AI** | vyčištění fotek, focení z PWA, spojování fotek, Claude/Ollama rozpoznání, automatické dělení, Ke kontrole | ✅ |
| **M4 – Bezpečnost a nasazení** | Cloudflare Tunnel + Access JWT, service token, README pro správce | ✅ (neověřeno na reálném Cloudflare) |
| **M5 – Digitální noty** | Audiveris → MusicXML, zobrazení a stažení | ✅ |
| **M6 – Ostrý provoz** | nasazení na domácí server, test na reálných notách uživatelky (100+ stran: sborníky, fotky, ručně psané), ladění promptu a prahů, měření ceny AI | 🟡 (otázky zodpovězeny, automatické testy + CI; nasazení a reálné noty zbývají) |
| **M7 – Pohodlí** | offline skladby na iPadu (H-07) ✅, sestavy na serveru (E-04) ✅, řazení (K-07) ✅, duplicity (F-09) 🟡 (chybí jen fotka téže stránky), záloha (E-05) ✅, koš (D-08) ✅ | 🟡 |
| **M8 – Nadstavba** | poznámky přes noty (H-08) ✅, půlstránkové listování (H-09) ✅, přesun stránek (D-07) ✅, filtry tónina/obsazení (K-09) ✅ | ✅ |
| **M9 – Pro ostatní** | veřejný repozitář **SheetShelf** (`kalich5/sheetshelf`; v české verzi všude **Notovník**), anglické README (+ české) ✅, překlady UI (`cs`/`en`, jazyk podle zařízení) ✅, hlášky API ✅, výchozí štítky a AI prompt podle jazyka (`CONTENT_LANG`) ✅, image v ghcr.io; až po M6; noty a data zůstávají soukromé jen na serveru (`data/`, mimo git) | ✅ (anglický AI prompt neověřen proti skutečnému API) |

---

## 14. Kde je co v kódu

| Soubor | Obsah |
|---|---|
| `app/main.py` | FastAPI – všechny API cesty, ověření, statické soubory |
| `app/config.py` | konfigurace z proměnných prostředí |
| `app/db.py` | schéma SQLite, migrace, výchozí štítky, fulltext |
| `app/processing.py` | pipeline nahrání: PDF/fotky → stránky, OCR, textová vrstva, dělení, export PDF |
| `app/photo.py` | vyčištění fotek (OpenCV) |
| `app/tagging.py` | pravidlové štítky a odhad názvu bez AI |
| `app/ai.py` | rozpoznání přes Claude / Ollama, JSON schéma, prompt, přeskupení skladeb, cena volání |
| `app/ai_check.py` | kontrola Claude API na jedné stránce: `python -m app.ai_check <soubor>` |
| `app/omr.py` | Audiveris → MusicXML |
| `app/cfaccess.py` | ověření Cloudflare Access JWT |
| `app/static/` | PWA: `index.html`, `app.js`, `i18n.js` (překlady), `style.css`, `sw.js`, ikony, `vendor/` (OSMD) |
| `Dockerfile`, `docker-compose.yml`, `.env.example` | nasazení |
| `README.md` / `README.cs.md` | návod pro správce anglicky (hlavní) / česky – udržovat obě verze stejné |
| `CLAUDE.md` | pokyny pro Clauda (zásady, spuštění, poučení z vývoje) |
| `docs/prompt-novy-chat.md` | úvodní zpráva pro nový chat s Claudem |
| `tests/` | automatické testy (pytest): přihlášení/Cloudflare JWT, nahrání → skladby, hledání, úpravy, export, AI (napodobená), fotka + OCR |
| `.github/workflows/testy.yml` | CI: sestaví Docker image, spustí v něm testy a z `main` ho zveřejní jako `ghcr.io/kalich5/sheetshelf` |
| `docs/ukazka/` | snímky obrazovek z iPadu a iPhonu |

**Automatické testy** (`tests/`, CI v Dockeru) pokrývají akceptační kritéria 3, 6 (bez reálného Cloudflaru)
a 7, rozdělení sborníku podle nadpisů i podle AI, ochranu ručních úprav a OCR syntetické fotky.
**Co bylo otestováno:** API end-to-end (nahrání, OCR, hledání, dělení/spojování, export), AI cesta proti
simulovanému modelu, tvar požadavku na Claude API, Cloudflare JWT (platný/cizí/prošlý token), vyčištění
syntetické fotky, Audiveris v kontejneru, UI v Playwright na iPad Pro 11 a iPhone 15.
**Neotestováno:** skutečné Claude API, skutečný Cloudflare, fyzický iPhone/iPad, reálné noty uživatelky → M6.

## 15. Akceptační kritéria (testy na reálných datech v M6)

1. Fotka stránky z iPhonu (šikmo, stín, stůl v pozadí) → vyčištěná stránka, správný název ve ≥ 9 z 10 případů.
2. Sborník 30+ koled v jednom PDF → rozdělení na skladby správně u ≥ 90 % skladeb; chyby jdou opravit
   dvěma klepnutími (rozdělit/spojit).
3. Hledání slova z textu písně bez diakritiky najde skladbu.
4. iPad na šířku: dvě stránky, listování pedálem, displej nezhasne po dobu 30 min.
5. Sestava 8 skladeb → jedno PDF, vytisknutelné přes AirPrint.
6. Bez platného Cloudflare přihlášení vrací každá `/api` cesta 401; zkratka se service tokenem nahraje soubor.
7. Výpadek AI (špatný klíč) → nahrání funguje, skladby mají OCR název, ve stavu je vidět chyba AI.
8. Restart kontejneru během zpracování → po startu se vše dokončí, nic se neztratí.
9. Záloha = zkopírování adresáře `data/`; obnova na čistém stroji funguje.

---

## 16. Provoz

- **Konfigurace** (`.env`): `CF_ACCESS_TEAM_DOMAIN`, `CF_ACCESS_AUD`, `CLOUDFLARE_TUNNEL_TOKEN`, `APP_TOKEN` (volitelně),
  `AI_PROVIDER`, `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `OLLAMA_URL`, `OLLAMA_MODEL`, `OCR_LANGS`,
  `PHOTO_CLEANUP`, `VIEW_DPI`, `OCR_DPI`, `OMR_ENABLED`, `OMR_TIMEOUT`.
- **Spuštění:** `docker compose --profile tunnel up -d` (s lokální AI navíc `--profile ai`).
- **Zálohy:** denně `data/` (např. restic/rsync na NAS); SQLite zálohovat přes `sqlite3 .backup`.
- **Aktualizace:** `git pull && docker compose pull && docker compose up -d` (image `ghcr.io/kalich5/sheetshelf`
  sestavuje a testuje GitHub Actions); migrace DB proběhnou při startu.
- **Monitoring:** healthcheck kontejneru, log chyb AI/OMR; volitelně upozornění do telefonu.

---

## 17. Otevřené otázky (odpovědi z prosince 2026)

1. **Reálné noty:** hodně PDF, ale i hodně papírových not k převodu → v M6 ladit hlavně fotky
   (Z-02) a dělení sborníků (Z-06).
2. **Bluetooth pedál:** zatím nemá; stávající mapování (šipky, PageUp/Down, mezerník) stačí.
3. **AI:** rozhodne se později. Aplikace potřebuje API klíč organizace v Claude Console
   (console.anthropic.com, placeno za tokeny), jinak Ollama nebo `off`. Předplatné **Max** obsahuje
   měsíční API kredity, které se uplatní na claude.ai pro organizaci v Console; **Pro** API kredity nemá.
   Ověření jedné stránky a cena: `python -m app.ai_check <soubor>`.
4. **Latina:** není potřeba, texty jsou česky, anglicky, německy (stačí `ces+eng+deu`).
5. **Tisk:** AirPrint z iPadu i doma na tiskárnu → tiskárna **Epson WorkForce WF-7840** umí AirPrint, takže iPad/iPhone na ni tiskne přímo;
   tisk ze serveru (E-06) není potřeba.
6. **Digitální noty:** nechat obojí (zobrazení v aplikaci i stažení).
7. **Doména:** vlastní doména v Cloudflare → `noty.<domena>` (skutečná adresa jen v Cloudflare), **nový tunel** jen pro Notovník (cloudflared z compose, profil `tunnel`).
8. **Pro koho:** i pro ostatní – veřejný repozitář, každý si provozuje vlastní instanci (jedna knihovna
   na instanci zůstává, viz 1.1). Název **SheetShelf** (repozitář, anglická verze), v českém překladu všude **Notovník**.
   Překlady → milník M9, až po ostrém provozu (M6).
