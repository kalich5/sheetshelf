"""Kontrolní skript Claude API (app/ai_check.py) proti napodobenému API – tvar požadavku, výpis, cena."""
import json

import anthropic
import httpx2
import pytest
from PIL import Image

from app import ai, ai_check

AI_DATA = {"zacatek_skladby": True, "nazev": "Tichá noc", "skladatel": "Franz Xaver Gruber", "upravil": "",
           "druh": "koleda", "obsazeni": "zpěv a klavír", "tonina": "B dur", "takt": "6/8",
           "jazyk_textu": "čeština", "text_pisne": "Tichá noc, svatá noc", "stitky": ["Koledy"], "popis": "Koleda."}


@pytest.fixture
def api(monkeypatch):
    """Napodobené Claude API; vrací (zachycené požadavky, odpověď k úpravě)."""
    sent, reply = [], {"stop_reason": "end_turn", "text": json.dumps(AI_DATA, ensure_ascii=False)}

    def handler(request):
        sent.append(request)
        return httpx2.Response(200, json={
            "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": reply["text"]}], "stop_reason": reply["stop_reason"],
            "stop_sequence": None, "usage": {"input_tokens": 1500, "output_tokens": 800}})

    client = anthropic.Anthropic(api_key="test-klic", max_retries=0,
                                 http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
    monkeypatch.setattr(ai, "_claude_client", client)
    return sent, reply


@pytest.fixture
def stranka(tmp_path):
    p = tmp_path / "stranka.png"
    Image.new("RGB", (2480, 3508), "white").save(p)  # A4 při 300 DPI – musí se zmenšit
    return p


def test_uspesne_volani(api, stranka, capsys):
    sent, _ = api
    assert ai_check.main([str(stranka)]) == 0
    out = capsys.readouterr().out
    assert '"nazev": "Tichá noc"' in out
    assert "cca 0.0220 USD za stránku" in out  # 1500 × $4/M + 800 × $20/M

    [req] = sent
    body = json.loads(req.content)
    assert req.url.path == "/v1/messages"
    assert "server-side-fallback-2026-07-01" in req.headers["anthropic-beta"]
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
    assert body["output_config"]["format"] == {"type": "json_schema", "schema": ai.SCHEMA}
    image, text = body["messages"][0]["content"]
    assert image["type"] == "image" and image["source"]["media_type"] == "image/jpeg"
    assert "Koledy" in text["text"]  # seznam povolených štítků je v promptu


def test_odmitnuti(api, stranka, capsys):
    _, reply = api
    reply.update(stop_reason="refusal", text="")
    assert ai_check.main([str(stranka)]) == 1
    assert "Model odmítl" in capsys.readouterr().out


def test_cena():
    assert ai.cost_usd("claude-opus-5-5", 1_000_000, 0) == 4
    assert ai.cost_usd("neznamy-model", 10, 10) is None
