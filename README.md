# ♫ SheetShelf

🌐 **English** · [Čeština](README.cs.md)

A home sheet-music library for musicians. Take a photo or drop a PDF from your phone – the server
reads the music, splits songbooks into pieces, tags them and makes them searchable, playable on an
iPad and printable. It runs on your own server, is used from an iPad and iPhone as an app (PWA),
and is reachable from outside only through a Cloudflare tunnel with sign-in.

> **Language:** the app's interface follows the device language – Czech on a Czech device (where it is called
> **Notovník**), English everywhere else. The language of the content – default tags,
> automatic tags and the AI's answers – is set per server with `CONTENT_LANG` (`cs` or `en`, see Settings).
> Project spec (in Czech): [ZADANI.md](ZADANI.md).

📱 Screenshots: [docs/ukazka](docs/ukazka/)

![Library on an iPad](docs/ukazka/1-ipad-knihovna.png)

## Features

| | |
|---|---|
| **Upload** | PDFs, photos (several pages at once), sharing from the iPhone via a Shortcut |
| **Photos of sheet music** | finds the page, corrects perspective and skew (using the staff lines), removes shadows, whitens the paper |
| **Splitting** | every page is stored separately; pages are grouped into pieces (by headings / AI) and can be split, merged, reordered and moved to another piece by hand |
| **OCR** | reads title, composer and lyrics (Czech, English, German by default); adds an invisible text layer to the PDF |
| **AI recognition** | looks at each page: title, composer, genre, instrumentation, key, time signature, lyrics transcript, tags |
| **Digital scores** | converts music to **MusicXML** (Audiveris), shows it in the app, download for MuseScore / Sibelius / Finale |
| **Search** | full-text, accent-insensitive search over titles, composers, tags, notes and lyrics; filters by key and instrumentation (filled in by the AI, editable); ★ favourites and a “Recently played” sort |
| **Playing on an iPad** | full-screen viewer, two pages side by side in landscape, turn pages by tap, swipe or **Bluetooth pedal** (AirTurn, PageFlip…), screen stays on |
| **Set lists and printing** | arrange pieces / pages in order → play through on the iPad or print as a single PDF |
| **Offline** | opened scores stay on the iPad, plus a “Save to device” button |

Your music never goes into Git: all scores, originals and the database live in `./data` on your server.

---

## 1. Installing on a server

You need a Linux machine or VM with Docker (Docker Compose v2). 4 GB RAM or more recommended (Audiveris runs on Java).

```bash
git clone https://github.com/kalich5/sheetshelf.git && cd sheetshelf
cp .env.example .env && chmod 600 .env
nano .env                      # fill in following the steps below; for English tags set CONTENT_LANG=en
docker compose pull            # ready-made image from GitHub (built and tested in GitHub Actions)
docker compose up -d
docker compose logs -f         # check
```

The app listens on port **8000**. Data is in `./data` → **back up this folder**
(scores, originals, MusicXML and the database).

In addition, **⤓ Back up the whole library (ZIP)** at the bottom of the Library downloads a copy you can open
without the app: a PDF of every piece, its MusicXML and `knihovna.json` with titles, composers, tags, notes and lyrics.
It does not contain the original uploads or the database, so it is not a replacement for backing up `./data`.

Updating: `git pull && docker compose pull && docker compose up -d`. The database migrates itself.

The image is built and tested on every push to `main` (the *Actions* tab) and published as
`ghcr.io/kalich5/sheetshelf:latest` (and `:<commit>` – roll back to it if a new version misbehaves).
Without GitHub you can build the image on the server: `docker compose up -d --build`
(takes a few minutes, downloads Audiveris ~190 MB).

---

## 2. Cloudflare Tunnel + Access (security)

The app itself verifies the signed token from Cloudflare Access, so it serves nothing without sign-in –
not even to someone who bypasses Cloudflare and connects to the port on your home network.

### a) Tunnel

**You already run a tunnel (for another service):** Zero Trust → *Networks → Tunnels* → your tunnel →
*Public Hostname* → *Add*:
- Subdomain: `music`, Domain: `your-domain.com`
- Service: `HTTP` → `<IP-of-the-SheetShelf-VM>:8000`

**A new tunnel just for SheetShelf:** create a tunnel, put its token in `.env` (`CLOUDFLARE_TUNNEL_TOKEN`),
run `docker compose --profile tunnel up -d` and enter `http://notovnik:8000` as the Service.

### b) Access application (sign-in)

Zero Trust → *Access → Applications → Add → Self-hosted*:
1. **Domain:** `music.your-domain.com`
2. **Session duration:** e.g. `1 month`, so you don't have to sign in often
3. **Policy “Family”:** Action *Allow*, Include → *Emails* → your household's e-mail addresses
4. Save, and in *Overview* copy the **Application Audience (AUD) Tag** → into `.env` as `CF_ACCESS_AUD`
5. Also put `CF_ACCESS_TEAM_DOMAIN=<your-team>.cloudflareaccess.com` in `.env`
   (the team name is under *Settings → Custom Pages*)

### c) Service token for the iPhone Shortcut

A Shortcut can't sign in by e-mail, so it gets its own key:
1. *Access → Service Auth → Service Tokens → Create* → name it `iphone-shortcut`
2. Note the **Client ID** and **Client Secret** (the secret is shown only once)
3. In the SheetShelf Access application add a second policy: Action **Service Auth**, Include → *Service Token* → `iphone-shortcut`

### d) Icon and manifest for the iPad home screen

iOS downloads the app icon without signing in. Add another Access application on the same domain
with the paths `static/*` and `manifest.webmanifest` and the policy **Bypass → Everyone**.
These are only the app's static files, no sheet music.

> Cloudflare limit (free plan): a single upload is at most **100 MB**. Upload larger PDFs in parts.

After editing `.env`, always run: `docker compose up -d`.

---

## 3. iPad and iPhone

1. Open `https://music.your-domain.com` in **Safari** and sign in (Cloudflare e-mails you a code).
2. **Share → Add to Home Screen**. The icon then behaves like an app.
3. Sign in once more on the first launch from the home screen – the home-screen app has its own sign-in, separate from Safari.

**Playing:** ▶ Play → tap right/left or swipe to turn pages; a tap in the middle shows the toolbar.
Landscape shows two pages side by side. A Bluetooth pedal works out of the box (it sends arrow keys / PageDown). The **✎** button lets you draw on the page with a finger or Apple Pencil (fingering, breath marks): three pens, an eraser and undo. Annotations are stored on the server with the page, so they show on every device; they are drawn into the PDF for printing (backup PDFs stay clean; the strokes are in `knihovna.json`). In portrait, the **½** button turns on half-page turns: the first turn replaces only the top half with the start of the next page, so you can read ahead while finishing the current one.

**Photographing music:** Upload → 📷 Take photo (one page after another) → Upload.
Shoot from above with the whole page in frame, ideally on a darker surface. The server does the rest.

### Shortcut “To SheetShelf” (share PDFs from Mail, Safari, WhatsApp…)

In the **Shortcuts** app → **+** → name it **To SheetShelf**:

1. Tap ⓘ (bottom) → turn on **Show in Share Sheet**. Input types: *Files, PDFs, Images*.
2. Add the action **Repeat with Each** (input: *Shortcut Input*).
3. Inside the loop add **Get Contents of URL**:
   - URL: `https://music.your-domain.com/api/upload`
   - Method: **POST**
   - Headers:
     - `CF-Access-Client-Id` = *Client ID of the service token*
     - `CF-Access-Client-Secret` = *Client Secret*
   - Request Body: **Form**
     - `files` → type **File** → *Repeat Item*
     - `source` → text `shortcut`
     - *(optional)* `tags` → text, e.g. `Practice`
4. After the loop add **Show Notification** with the text “Sent to SheetShelf ♫”.

The Shortcut then appears in the **Share** menu of every PDF or photo. Share it with other household members via
*Share → Copy iCloud Link*. The shared link also reveals the headers with the secret,
so only send it to people you trust.

---

## 4. AI recognition

Configured in `.env` (`AI_PROVIDER`):

| | **claude** (recommended) | **ollama** (local) |
|---|---|---|
| Accuracy | excellent, reads handwritten notes and lyrics too | decent, weaker on handwriting and longer lyrics |
| Speed | a few seconds per page | without a GPU on the order of minutes per page (runs in the background) |
| Cost | paid API, billed per token – measure the real cost per page with the check below | free |
| Privacy | page images are sent to the Anthropic API | nothing leaves the server |

**Claude:** create an API key in the [Claude Console](https://console.anthropic.com) → *API Keys* →
put it in `.env` as `ANTHROPIC_API_KEY`. The model used is `claude-opus-5-5`. If the model declines to process
a page, the server automatically tries a fallback model. A Claude **Max** subscription includes monthly
API credits, which you claim on claude.ai for an organization in the Console; **Pro** includes none.

**Ollama:**
```bash
docker compose --profile ai up -d
docker exec ollama ollama pull qwen2.5vl:7b
```
and in `.env`: `AI_PROVIDER=ollama`, `OLLAMA_URL=http://ollama:11434`.

If the very same file is uploaded again while pieces from it are still in the library, it is skipped and the app says so. A page that is already in the library from another PDF (e.g. the same song in two collections) is flagged on the new piece while it awaits review; a new photo of the same page is not recognised. Without a connection (or with the server down) the upload waits on the device and goes out by itself the next time the app is opened or the connection comes back; pending uploads are listed on the Upload screen.

Set lists are put together on the device (works offline); **☁ Save to server** stores them on the server, where both iPhone and iPad can open them. Saved set lists are part of the backup ZIP.

**Offline at the piano:** **⤓ Save to device** (on a piece or a set list) keeps it on the iPad, and the last 20 played pieces are kept automatically. Without a connection the app opens **On this device** with everything that works offline. The app must be added to the Home Screen for this.

Deleting a piece moves it to the trash (link at the bottom of the Library). It can be restored for 30 days, then it is deleted for good; the original uploaded file stays on the server either way. Each piece also has an **Edit history** (title, composer, key, instrumentation, notes, lyrics, tags – changes by hand and by the AI) where any earlier value can be restored.

Whatever the user edits by hand (title, tags, splitting), the AI never overwrites. The
**🤖 Recognise again** button on a piece's detail page lets the AI go over the piece once more.

**Checking the Claude API** (before going live, or after changing the key or model): sends one page
exactly as the app does, saves nothing and prints the result, the model, tokens and an approximate cost.
```bash
docker compose exec notovnik /venv/bin/python -m app.ai_check /data/originals/<file.pdf> --strana 1
```
The log also shows the cost of every call (`docker compose logs notovnik | grep Claude`).

> The AI answers in the server's content language (`CONTENT_LANG`).

---

## 5. Digital scores (MusicXML)

After processing, each piece is converted to MusicXML by [Audiveris](https://github.com/Audiveris/audiveris).
The piece's detail page then shows the transcribed score, and you can download it.
Open the `.mxl` file in **MuseScore** (free), Sibelius, Finale, Dorico… to play it back,
transpose it to another key or edit it.

What to expect:
- **printed music** (downloaded PDFs, a good scan or photo): pitches, rhythm, key and time signatures are mostly right
- it sometimes mistakes a lyric syllable for a dynamic (`p`) or a fermata → fixed in MuseScore in a few clicks
- **handwritten music** practically can't be converted (no tool does this reliably today)
- Audiveris does not transcribe lyrics; OCR and AI read those (the “Lyrics” field)

---

## Settings (.env)

| Variable | Meaning |
|---|---|
| `CF_ACCESS_TEAM_DOMAIN`, `CF_ACCESS_AUD` | Cloudflare Access verification (recommended) |
| `CLOUDFLARE_TUNNEL_TOKEN` | tunnel token, only with the `tunnel` profile |
| `APP_TOKEN` | fallback password (sign-in in the app / `Authorization: Bearer …`), may be empty |
| `AI_PROVIDER` | `claude`, `ollama`, `off` |
| `ANTHROPIC_API_KEY`, `CLAUDE_MODEL` | Claude API |
| `OLLAMA_URL`, `OLLAMA_MODEL` | local AI |
| `OCR_LANGS` | OCR languages (Tesseract), default `ces+eng+deu` |
| `CONTENT_LANG` | language of default tags, automatic tags and AI answers: `cs` (default) or `en`. Set it **before the first start** – existing tags are not renamed |
| `OMR_ENABLED` | MusicXML conversion (1/0) |
| `PHOTO_CLEANUP` | photo clean-up (1/0) |

If neither `CF_ACCESS_*` nor `APP_TOKEN` is set, the app runs **unprotected**
(for trying it out at home only) and warns about it in the log.

## How it works inside

- `app/main.py`: API (FastAPI)
- `app/processing.py`: splitting PDFs into pages, previews, OCR (Tesseract), text layer
- `app/photo.py`: photo clean-up (OpenCV)
- `app/ai.py`: AI recognition (Claude / Ollama); `app/ai_check.py`: Claude API check
- `app/omr.py`: MusicXML conversion (Audiveris)
- `app/cfaccess.py`: Cloudflare Access verification
- `app/tagging.py`: basic keyword tags (carols, composers…)
- `app/static/`: the iPad/iPhone app (PWA, no framework), scores rendered with OpenSheetMusicDisplay
- data: `data/notovnik.db` (SQLite + full-text), `data/originals/`, `data/pages/`, `data/musicxml/`
- translations: `app/static/i18n.js` (the Czech text is the key, English dictionary `EN`)
- tests: `python -m pytest -q tests` (also run in Docker by GitHub Actions)

## License

[MIT](LICENSE)
