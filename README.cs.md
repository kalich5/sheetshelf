# ♫ Notovník (SheetShelf)

🌐 [English](README.md) · **Čeština**

Domácí archiv not pro klavíristku. Běží na vlastním serveru, ovládá se z iPadu a iPhonu
jako aplikace (PWA) a zvenku je dostupný jen přes Cloudflare tunel s přihlášením.

Rozhraní je v jazyce zařízení: na českém zařízení česky (Notovník), jinde anglicky (SheetShelf).
Jazyk obsahu (výchozí štítky, automatické štítky, odpovědi AI) se nastavuje pro celý server: `CONTENT_LANG`.

📋 **Zadání projektu, stav a plán dalšího vývoje: [ZADANI.md](ZADANI.md)** · 📱 snímky: [docs/ukazka](docs/ukazka/)

![Knihovna na iPadu](docs/ukazka/1-ipad-knihovna.png)

## Co umí

| | |
|---|---|
| **Nahrávání** | PDF, fotky (i víc stránek najednou), sdílení z iPhonu přes zkratku „Do Notovníku“ |
| **Fotky not** | samo najde list, srovná perspektivu a náklon (podle notových osnov), odstraní stín, vybělí papír |
| **Rozsekání** | každá stránka se ukládá zvlášť, stránky se seskupí do skladeb (podle nadpisů / AI), dá se ručně rozdělit, spojit, přeskládat a přesunout do jiné skladby |
| **OCR** | přečte název, skladatele, text písně (čeština, angličtina, němčina); do PDF přidá neviditelnou textovou vrstvu |
| **AI rozpoznání** | podívá se na stránku: název, skladatel, druh (koleda, lidová, klasika…), obsazení, tónina, takt, přepis textu písně, štítky |
| **Digitální noty** | převod not do **MusicXML** (Audiveris), zobrazení přímo v aplikaci, stažení do MuseScore / Sibelia / Finale |
| **Hledání** | fulltext bez diakritiky přes názvy, skladatele, štítky, poznámky i text písně („ticha noc“, „marianin“); filtry podle tóniny a obsazení (doplní AI, jdou opravit); ★ oblíbené a řazení „Naposledy hrané“ |
| **Hraní na iPadu** | celoobrazovkový prohlížeč, na šířku dvojstrana, otáčení klepnutím, swipem nebo **pedálem** (AirTurn, PageFlip…), displej nezhasíná |
| **Sestavy a tisk** | poskládej skladby / stránky do pořadí → přehrát na iPadu nebo vytisknout jako jedno PDF |
| **Offline** | otevřené noty zůstanou v iPadu, tlačítko „Uložit do zařízení“ |

---

## 1. Instalace na server

Potřeba: Linux VM s Dockerem (Docker Compose v2). Doporučeno 4 GB RAM a víc (Audiveris je Java).

```bash
git clone https://github.com/kalich5/sheetshelf.git && cd sheetshelf
cp .env.example .env && chmod 600 .env
nano .env                      # vyplň podle kroků níže
docker compose pull            # hotový image z GitHubu (sestavený a otestovaný v GitHub Actions)
docker compose up -d
docker compose logs -f         # kontrola
```

Aplikace poslouchá na portu **8000**. Data jsou v `./data` → **tuhle složku zálohuj**
(noty, originály, MusicXML i databáze).

Navíc tlačítko **⤓ Záloha celé knihovny (ZIP)** dole v Knihovně stáhne kopii, kterou otevřeš i bez aplikace:
PDF každé skladby, její MusicXML a `knihovna.json` s názvy, skladateli, štítky, poznámkami a texty písní.
Nejsou v ní původní nahrané soubory ani databáze, takže zálohu složky `./data` nenahrazuje.

Aktualizace: `git pull && docker compose pull && docker compose up -d`. Databáze se převede sama.

Image se sestaví a otestuje při každém pushi do `main` (záložka *Actions*) a zveřejní jako
`ghcr.io/kalich5/sheetshelf:latest` (a `:<commit>` – k němu se dá vrátit, když nová verze zlobí).
Bez GitHubu jde image sestavit i přímo na serveru: `docker compose up -d --build`
(trvá pár minut, stahuje Audiveris ~190 MB).

---

## 2. Cloudflare tunel + Access (zabezpečení)

Aplikace sama ověřuje podepsaný token od Cloudflare Access. Bez přihlášení tedy nic nevydá,
ani když ji někdo zkusí obejít přímo přes port v domácí síti.

### a) Tunel

**Máš tunel už spuštěný (kvůli jiné službě):** Zero Trust → *Networks → Tunnels* → tvůj tunel →
*Public Hostname* → *Add*:
- Subdomain: `noty`, Domain: `tvoje-domena.cz`
- Service: `HTTP` → `<IP-VM-s-Notovníkem>:8000`

**Nový tunel jen pro Notovník:** vytvoř tunel, token dej do `.env` (`CLOUDFLARE_TUNNEL_TOKEN`),
spusť `docker compose --profile tunnel up -d` a jako Service zadej `http://notovnik:8000`.

### b) Access aplikace (přihlášení)

Zero Trust → *Access → Applications → Add → Self-hosted*:
1. **Domain:** `noty.tvoje-domena.cz`
2. **Session duration:** klidně `1 month`, ať se nemusíte přihlašovat často
3. **Policy „Rodina“:** Action *Allow*, Include → *Emails* → e-maily členů domácnosti
4. Ulož a v *Overview* zkopíruj **Application Audience (AUD) Tag** → do `.env` jako `CF_ACCESS_AUD`
5. Do `.env` dej i `CF_ACCESS_TEAM_DOMAIN=<tvuj-tym>.cloudflareaccess.com`
   (název týmu najdeš v *Settings → Custom Pages*)

### c) Service token pro iPhone zkratku

Zkratka v iPhonu se neumí přihlásit e-mailem, a proto dostane vlastní „klíč“:
1. *Access → Service Auth → Service Tokens → Create* → pojmenuj `iphone-zkratka`
2. Opiš si **Client ID** a **Client Secret** (secret se ukáže jen jednou)
3. V Access aplikaci Notovníku přidej druhou policy: Action **Service Auth**, Include → *Service Token* → `iphone-zkratka`

### d) Ikona a manifest pro plochu iPadu

iOS si ikonu aplikace stahuje bez přihlášení. Přidej proto další Access aplikaci se stejnou doménou
a cestami `static/*` a `manifest.webmanifest` s policy **Bypass → Everyone**.
Jsou to jen statické soubory aplikace, žádné noty.

> Limit Cloudflare (free plán): jeden upload max. **100 MB**. Větší PDF nahraj po částech.

Po úpravě `.env` vždy: `docker compose up -d`.

---

## 3. iPad a iPhone

1. V **Safari** otevři `https://noty.tvoje-domena.cz` a přihlas se (Cloudflare pošle kód na e-mail).
2. **Sdílet → Přidat na plochu**. Ikona „Notovník“ se pak chová jako aplikace.
3. Při prvním spuštění z plochy se přihlas ještě jednou. Aplikace na ploše má vlastní přihlášení, oddělené od Safari.

**Hraní:** ▶ Hrát → klepnutí vpravo/vlevo nebo swipe otáčí stránky, uprostřed se zobrazí lišta.
Na šířku se ukazuje dvojstrana. Bluetooth pedál funguje rovnou (posílá šipky / PageDown). Tlačítkem **✎** jde do not kreslit prstem nebo Apple Pencilem (prstoklad, nádechy): tři pera, guma a krok zpět. Poznámky se ukládají na server ke stránce, takže jsou na všech zařízeních; vkreslí se i do PDF pro tisk (PDF v záloze zůstávají čistá, tahy jsou v `knihovna.json`). Na výšku tlačítko **½** zapne půlstránkové listování: první otočení vymění jen horní polovinu za začátek další stránky, takže jde číst dopředu a dohrát tu aktuální.

**Focení not:** Nahrát → 📷 Vyfotit stránku (postupně všechny stránky) → Nahrát.
Foť shora, celý list v záběru, ideálně na tmavším podkladu. Zbytek udělá server.

### Zkratka „Do Notovníku“ (sdílení PDF z mailu, Safari, WhatsAppu…)

V aplikaci **Zkratky** → **+** → pojmenuj ji **Do Notovníku**:

1. Klepni na ⓘ (dole) → zapni **Zobrazit v nabídce Sdílet**. Typy vstupu: *Soubory, PDF, Obrázky*.
2. Přidej akci **Opakovat s každou položkou** (vstup: *Vstup zkratky*).
3. Dovnitř smyčky přidej **Získat obsah URL** (*Get Contents of URL*):
   - URL: `https://noty.tvoje-domena.cz/api/upload`
   - Metoda: **POST**
   - Záhlaví (Headers):
     - `CF-Access-Client-Id` = *Client ID ze service tokenu*
     - `CF-Access-Client-Secret` = *Client Secret*
   - Tělo požadavku: **Formulář**
     - `files` → typ **Soubor** → *Opakovaná položka*
     - `source` → text `zkratka`
     - *(volitelně)* `tags` → text, např. `Ke cvičení`
4. Za smyčku přidej **Zobrazit oznámení** s textem „Odesláno do Notovníku ♫“.

Zkratku pak najdeš v nabídce **Sdílet** u každého PDF nebo fotky. Pošli ji uživatelce přes
*Sdílet → Kopírovat odkaz iCloudu*. Ve sdíleném odkazu jsou vidět i hlavičky se secretem,
proto ho posílej jen jí.

---

## 4. AI rozpoznávání

Nastavuje se v `.env` (`AI_PROVIDER`):

| | **claude** (doporučeno) | **ollama** (lokálně) |
|---|---|---|
| Přesnost | výborná, přečte i ručně psané poznámky a čte text písní | slušná, slabší na rukopis a delší texty |
| Rychlost | pár sekund na stránku | bez GPU řádově minuty na stránku (běží na pozadí) |
| Cena | placené API, odhadem jednotky Kč za 10 stránek (ověř si v konzoli) | zdarma |
| Soukromí | obrázky stránek se posílají do Anthropic API | nic neopouští server |

**Claude:** API klíč z [console.anthropic.com](https://console.anthropic.com) → *API Keys* →
do `.env` jako `ANTHROPIC_API_KEY`. Používá se model `claude-opus-5-5`. Pokud model stránku
odmítne zpracovat, server automaticky zkusí záložní model.

**Ollama:**
```bash
docker compose --profile ai up -d
docker exec ollama ollama pull qwen2.5vl:7b
```
a v `.env`: `AI_PROVIDER=ollama`, `OLLAMA_URL=http://ollama:11434`.

Stejný soubor nahraný podruhé (dokud jsou z něj skladby v knihovně) se přeskočí a aplikace na to upozorní. Stránku, která už v knihovně je z jiného PDF (třeba stejná píseň ve dvou sbornících), aplikace ohlásí v detailu nové skladby, dokud čeká na kontrolu; novou fotku téže stránky nepozná. Bez připojení (nebo když server neběží) noty počkají v zařízení a odešlou se samy, až se aplikace znovu otevře nebo se vrátí síť; čekající nahrávání jsou vidět na obrazovce Nahrát.

Sestava se skládá v zařízení (funguje i offline); **☁ Uložit na server** ji uloží na server, odkud ji otevře iPhone i iPad. Uložené sestavy jsou i v záloze ZIP.

**Offline u klavíru:** **⤓ Uložit do zařízení** (u skladby nebo sestavy) ji nechá v iPadu a 20 naposledy hraných skladeb se ukládá samo. Bez připojení se aplikace otevře na obrazovce **V zařízení** se vším, co jde offline. Aplikace k tomu musí být přidaná na plochu.

Smazaná skladba jde do koše (odkaz dole v Knihovně). 30 dní ji lze vrátit, pak se smaže natrvalo; původní nahraný soubor na serveru zůstává tak jako tak. Každá skladba má i **Historii změn** (název, skladatel, tónina, obsazení, poznámky, text, štítky – ruční úpravy i změny od AI), odkud jde dřívější hodnotu vrátit.

Co uživatel upraví ručně (název, štítky, rozdělení), to AI už nepřepíše. Tlačítko
**🤖 Rozpoznat znovu** v detailu skladby nechá AI projít skladbu znovu.

**Kontrola Claude API** (před ostrým provozem, po změně klíče nebo modelu): pošle jednu stránku
stejně jako aplikace, nic neuloží a vypíše výsledek, model, tokeny a orientační cenu.
```bash
docker compose exec notovnik /venv/bin/python -m app.ai_check /data/originals/<soubor.pdf> --strana 1
```
Cenu každého volání píše i log (`docker compose logs notovnik | grep Claude`).

---

## 5. Digitální noty (MusicXML)

Každá skladba se po zpracování převede programem [Audiveris](https://github.com/Audiveris/audiveris)
do MusicXML. V detailu skladby je pak vidíš přepsané a můžeš je stáhnout.
Soubor `.mxl` otevřeš v **MuseScore** (zdarma), Sibeliu, Finale, Dorico… Tam jde noty přehrát,
transponovat do jiné tóniny nebo upravit.

Na co se dá spolehnout:
- **tištěné noty** (stažená PDF, kvalitní sken i fotka): výška tónů, rytmus, předznamenání a takt sedí většinou dobře
- občas si splete slabiku textu s dynamikou (`p`) nebo korunou → v MuseScore se to opraví pár klepnutími
- **ručně psané noty** převést prakticky nejde (to dnes neumí spolehlivě žádný nástroj)
- text písně Audiveris nepřepisuje, ten čte OCR a AI (pole „Text písně“)

---

## Nastavení (.env)

| Proměnná | Význam |
|---|---|
| `CF_ACCESS_TEAM_DOMAIN`, `CF_ACCESS_AUD` | ověření Cloudflare Access (doporučeno) |
| `CLOUDFLARE_TUNNEL_TOKEN` | token tunelu, jen s profilem `tunnel` |
| `APP_TOKEN` | záložní heslo (přihlášení v aplikaci / `Authorization: Bearer …`), může být prázdné |
| `AI_PROVIDER` | `claude`, `ollama`, `off` |
| `ANTHROPIC_API_KEY`, `CLAUDE_MODEL` | Claude API |
| `OLLAMA_URL`, `OLLAMA_MODEL` | lokální AI |
| `OCR_LANGS` | jazyky OCR, výchozí `ces+eng+deu` |
| `CONTENT_LANG` | jazyk výchozích štítků, automatických štítků a odpovědí AI: `cs` (výchozí) nebo `en`. Nastav **před prvním spuštěním** – existující štítky se nepřejmenují |
| `OMR_ENABLED` | převod do MusicXML (1/0) |
| `PHOTO_CLEANUP` | čištění fotek (1/0) |

Když není nastavené `CF_ACCESS_*` ani `APP_TOKEN`, aplikace běží **bez ochrany**
(jen pro zkoušení doma) a v logu na to upozorní.

## Jak to funguje uvnitř

- `app/main.py`: API (FastAPI)
- `app/processing.py`: rozsekání PDF na stránky, náhledy, OCR (Tesseract), textová vrstva
- `app/photo.py`: čištění fotek (OpenCV)
- `app/ai.py`: AI rozpoznání (Claude / Ollama); `app/ai_check.py`: kontrola Claude API
- `app/omr.py`: převod do MusicXML (Audiveris)
- `app/cfaccess.py`: ověření Cloudflare Access
- `app/tagging.py`: základní štítky podle klíčových slov (koledy, skladatelé…)
- `app/static/`: aplikace pro iPad/iPhone (PWA, bez frameworku), zobrazení not přes OpenSheetMusicDisplay
- data: `data/notovnik.db` (SQLite + fulltext), `data/originals/`, `data/pages/`, `data/musicxml/`
- překlady: `app/static/i18n.js` (klíčem je český text, anglický slovník `EN`)
- testy: `python -m pytest -q tests` (spouští je i GitHub Actions v Dockeru)

## Licence

[MIT](LICENSE)
