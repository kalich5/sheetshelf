"""Kontrola Claude API na jedné stránce not – stejné volání jako při zpracování, nic se neukládá.

    python -m app.ai_check stranka.jpg               # fotka / sken
    python -m app.ai_check sbornik.pdf --strana 3    # stránka z PDF

Na serveru:  docker compose exec notovnik /venv/bin/python -m app.ai_check /data/originals/<soubor>
Přihlášení: ANTHROPIC_API_KEY (v .env / prostředí); na vlastním PC stačí i `ant auth login`.
Vypíše rozpoznané údaje, kterým modelem odpověď přišla, tokeny a orientační cenu.
"""
import argparse
import json
import logging
import sys
from pathlib import Path

import anthropic
import pymupdf as fitz
from PIL import Image

from . import ai, config
from .db import default_tags


def load_page(path: Path, strana: int):
    """Vrátí (obrázek stránky, text z textové vrstvy PDF)."""
    if path.suffix.lower() != ".pdf":
        return Image.open(path), ""
    with fitz.open(path) as d:
        if not 1 <= strana <= len(d):
            raise SystemExit(f"PDF má {len(d)} stran, strana {strana} neexistuje")
        page = d[strana - 1]
        pix = page.get_pixmap(dpi=150)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples), page.get_text("text")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ověří volání Claude API na jedné stránce not.")
    ap.add_argument("soubor", type=Path, help="obrázek (jpg, png…) nebo PDF")
    ap.add_argument("--strana", type=int, default=1, help="číslo stránky v PDF (od 1)")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # čeština i ve Windows konzoli
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    img, ocr = load_page(args.soubor, args.strana)
    prompt = ai.prompt_template().format(tags=", ".join(name for name, _ in default_tags()), ocr=ocr[:3000])
    print(f"Model: {config.CLAUDE_MODEL} · soubor: {args.soubor} (strana {args.strana})")
    try:
        data = ai._claude(prompt, ai.encode_image(img, 1568))
    except anthropic.AuthenticationError:
        print("Chyba: neplatné přihlášení – zkontroluj ANTHROPIC_API_KEY (nebo `ant auth login`).")
        return 2
    except anthropic.APIStatusError as e:
        print(f"Chyba API {e.status_code}: {e.message}")
        return 1
    except anthropic.APIConnectionError:
        print("Chyba: nepodařilo se spojit s api.anthropic.com (síť, proxy, firewall).")
        return 1
    except (anthropic.AnthropicError, TypeError) as e:
        if isinstance(e, TypeError) and "authentication" not in str(e):  # SDK hlásí chybějící údaje jako TypeError
            raise
        print("Chyba: chybí přihlašovací údaje – nastav ANTHROPIC_API_KEY (nebo na vlastním PC `ant auth login`).")
        return 2
    except RuntimeError as e:  # odmítnutí / useknutá odpověď (viz ai._claude)
        print(f"Chyba: {e}")
        return 1

    print(json.dumps(data, ensure_ascii=False, indent=2))
    c = ai.last_call
    print(f"\nOdpověděl model {c['model']} · tokeny: vstup {c['input_tokens']}, výstup {c['output_tokens']}")
    if c["usd"] is not None:
        print(f"Cena: cca {c['usd']:.4f} USD za stránku ≈ {c['usd'] * 100:.2f} USD za 100 stran")
    return 0


if __name__ == "__main__":
    sys.exit(main())
