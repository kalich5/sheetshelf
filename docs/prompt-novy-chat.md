Ahoj, navazujeme na projekt **Notovník** – domácí archiv not pro mou manželku, klavíristku.
Kód je v repozitáři `notovnik` (připojeném k tomuto chatu). Mluv se mnou česky.

**Než cokoli uděláš:**
1. Přečti `CLAUDE.md` (zásady a poučení z vývoje), `ZADANI.md` (kompletní zadání se stavem
   každého požadavku a milníky) a `README.cs.md` (provoz, Cloudflare, iPad/iPhone; anglicky `README.md`).
2. Projdi strukturu kódu podle kapitoly „Kde je co v kódu“ v ZADANI.md.
3. Shrň mi v pár bodech, jak aplikaci rozumíš, co je hotové a co zbývá – ať víme, že jsme na stejné vlně.

**Kontext:**
- Aplikace je PWA (iPhone na focení a nahrávání, iPad na hraní), backend FastAPI + SQLite v Dockeru
  na mém domácím serveru (AMD, 128 GB RAM, VM), přístup jen přes Cloudflare Tunnel + Access.
- AI rozpoznávání přes Claude API, převod not do MusicXML přes Audiveris.
- Milníky M1–M5 jsou hotové a otestované na ukázkových datech. **Nic nepiš znovu, navazuj na existující kód.**
- Neotestováno zatím: skutečné Claude API, skutečný Cloudflare, fyzický iPhone/iPad a její reálné noty.

**Co teď chci řešit:** milník **M6 – ostrý provoz** (nasazení na můj server, test na reálných notách,
ladění rozpoznávání). Projdeme spolu otevřené otázky z kapitoly 17 v ZADANI.md a pak mě krok
po kroku provedeš nasazením.

**Pravidla práce:**
- Po každé hotové věci aktualizuj stav v ZADANI.md (⬜ → 🟡 → ✅).
- Změny vždy ověř (testem nebo spuštěním) a řekni mi, co jsi ověřil a co ne.
- Commituj a pushuj, až ti řeknu.
