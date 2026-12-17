"""Přihlášení: Cloudflare Access JWT (B-03, akceptační kritérium 6) a záložní heslo APP_TOKEN (B-05)."""
import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app import cfaccess, config

TEAM, AUD = "test.cloudflareaccess.com", "aud-notovnik"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(key=KEY, **over):
    claims = {"aud": AUD, "iss": f"https://{TEAM}", "email": "uzivatelka@example.cz",
              "exp": int(time.time()) + 600, **over}
    return jwt.encode(claims, key, algorithm="RS256")


@pytest.fixture
def cf(monkeypatch):
    """Zapne Cloudflare Access s napodobenými veřejnými klíči týmu (bez sítě)."""
    monkeypatch.setattr(config, "CF_ACCESS_TEAM_DOMAIN", TEAM)
    monkeypatch.setattr(config, "CF_ACCESS_AUD", AUD)
    fake = SimpleNamespace(get_signing_key_from_jwt=lambda t: SimpleNamespace(key=KEY.public_key()))
    monkeypatch.setattr(cfaccess, "_jwks", fake)


PROTECTED = ["/api/pieces", "/api/stats", "/api/uploads", "/api/tags", "/files/page/1.jpg", "/api/export.pdf?items=s1"]


@pytest.mark.parametrize("path", PROTECTED)
def test_bez_tokenu_401(client, cf, path):
    assert client.get(path).status_code == 401


def test_platny_token_v_hlavicce(client, cf):
    assert client.get("/api/pieces", headers={"Cf-Access-Jwt-Assertion": token()}).status_code == 200


def test_platny_token_v_cookie(client, cf):
    client.cookies.set("CF_Authorization", token())
    try:
        assert client.get("/api/pieces").status_code == 200
    finally:
        client.cookies.clear()


@pytest.mark.parametrize("bad", [
    token(aud="cizi-aplikace"),
    token(iss="https://cizi.cloudflareaccess.com"),
    token(exp=int(time.time()) - 60),
    token(key=OTHER_KEY),
    "nesmysl",
])
def test_neplatny_token_401(client, cf, bad):
    assert client.get("/api/pieces", headers={"Cf-Access-Jwt-Assertion": bad}).status_code == 401


def test_upload_bez_tokenu_401(client, cf):
    r = client.post("/api/upload", files=[("files", ("x.pdf", b"%PDF-1.4", "application/pdf"))])
    assert r.status_code == 401


def test_verejne_cesty_bez_prihlaseni(client, cf):
    """Healthcheck kontejneru (/api/me) a soubory pro instalaci PWA (B-09) musí jít i bez přihlášení."""
    me = client.get("/api/me")
    assert me.status_code == 200 and me.json() == {"authed": False, "password_login": False, "cloudflare": True}
    for path in ("/", "/manifest.webmanifest", "/sw.js", "/static/icon-192.png"):
        assert client.get(path).status_code == 200, path


def test_app_token(client, monkeypatch):
    monkeypatch.setattr(config, "APP_TOKEN", "tajne-heslo")
    assert client.get("/api/pieces").status_code == 401
    assert client.get("/api/pieces", headers={"Authorization": "Bearer spatne"}).status_code == 401
    assert client.get("/api/pieces", headers={"Authorization": "Bearer tajne-heslo"}).status_code == 200
    assert client.post("/api/login", json={"token": "spatne"}).status_code == 403
    try:
        assert client.post("/api/login", json={"token": "tajne-heslo"}).status_code == 200
        assert client.get("/api/pieces").status_code == 200  # httpOnly cookie z přihlášení
    finally:
        client.cookies.clear()
