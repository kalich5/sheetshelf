"""Ověření Cloudflare Access (Zero Trust).

Když je aplikace za Cloudflare tunelem s Access aplikací, Cloudflare ke každému
požadavku přidá podepsaný JWT (hlavička Cf-Access-Jwt-Assertion / cookie
CF_Authorization). Tady ho ověříme proti veřejným klíčům vašeho týmu – díky tomu
nejde aplikaci obejít ani přímým přístupem na port v domácí síti.
"""
import logging

import jwt

from . import config

log = logging.getLogger("notovnik.cf")
_jwks = None


def enabled() -> bool:
    return bool(config.CF_ACCESS_TEAM_DOMAIN and config.CF_ACCESS_AUD)


def _client():
    global _jwks
    if _jwks is None:
        _jwks = jwt.PyJWKClient(f"https://{config.CF_ACCESS_TEAM_DOMAIN}/cdn-cgi/access/certs",
                                cache_keys=True, lifespan=3600)
    return _jwks


def verify(token: str):
    """Vrátí claims (email nebo common_name service tokenu), nebo None."""
    if not token or not enabled():
        return None
    try:
        key = _client().get_signing_key_from_jwt(token).key
        return jwt.decode(token, key, algorithms=["RS256"], audience=config.CF_ACCESS_AUD,
                          issuer=f"https://{config.CF_ACCESS_TEAM_DOMAIN}")
    except Exception as e:
        log.warning("Neplatný Cloudflare Access token: %s", e)
        return None


def from_request(request):
    token = request.headers.get("cf-access-jwt-assertion") or request.cookies.get("CF_Authorization", "")
    return verify(token)
