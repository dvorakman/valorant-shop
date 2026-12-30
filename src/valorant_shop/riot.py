"""Riot cookie-reauth session.

Flow (what the official client does):
  1. POST https://auth.riotgames.com/api/v1/authorization with the ssid cookie
     -> {"response": {"parameters": {"uri": "http://localhost/redirect#access_token=..."}}}
  2. POST entitlements.auth.riotgames.com/api/token/v1 -> entitlements JWT
  3. GET  auth.riotgames.com/userinfo -> puuid
  4. PUT  riot-geo.pas.si.riotgames.com/pas/v1/product/valorant -> region/shard

Riot rotates the ssid cookie on each reauth, which is what keeps the session alive
without a browser.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import httpx

from . import config

AUTH_URL = "https://auth.riotgames.com/api/v1/authorization"
ENTITLEMENTS_URL = "https://entitlements.auth.riotgames.com/api/token/v1"
USERINFO_URL = "https://auth.riotgames.com/userinfo"
GEO_URL = "https://riot-geo.pas.si.riotgames.com/pas/v1/product/valorant"

SHARDS = {"na": "na", "eu": "eu", "ap": "ap", "kr": "kr", "latam": "na", "br": "na"}

TIMEOUT = 30.0


class AuthExpired(RuntimeError):
    """The ssid cookie is dead or was rejected; a fresh login is required."""


class RiotError(RuntimeError):
    """Unexpected Riot API failure."""


@dataclass
class Auth:
    access_token: str
    id_token: str
    entitlements: str
    puuid: str
    shard: str
    region: str


def _user_agent(client_version: str | None = None) -> str:
    version = client_version or "release-11.00-shipping-0-0000000"
    return f"RiotClient/{version} rso-auth (Windows;10;;Professional, x64)"


def reauth(
    ssid: str, tdid: str = "", client_version: str | None = None
) -> tuple[Auth, dict[str, str]]:
    """Exchange the ssid cookie for access/entitlement tokens.

    Returns (auth, new_cookies). Raises AuthExpired when Riot rejects the cookie.
    """
    if not ssid:
        raise AuthExpired("RIOT_SSID is empty")

    cookies = {"ssid": ssid, "asid": "", "did": "", "clid": ""}
    if tdid:
        cookies["tdid"] = tdid

    body = {
        "client_id": "riot-client",
        "nonce": secrets.token_urlsafe(16),
        "redirect_uri": "http://localhost/redirect",
        "response_type": "token id_token",
        "scope": "account openid",
    }
    headers = {
        "User-Agent": _user_agent(client_version),
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Cache-Control": "no-cache",
    }

    with httpx.Client(timeout=TIMEOUT, headers=headers, cookies=cookies) as client:
        resp = client.post(AUTH_URL, json=body)

        if resp.status_code == 429:
            raise RiotError("rate limited by Riot auth (429)")
        if resp.status_code >= 400:
            raise RiotError(f"auth endpoint returned {resp.status_code}")

        try:
            data = resp.json()
        except ValueError as exc:
            raise RiotError(f"auth endpoint returned non-JSON: {resp.text[:200]}") from exc

        if data.get("type") != "response":
            # {"type":"auth", ...} or {"errorCode":"..."} -> cookie no longer valid
            detail = data.get("errorCode") or data.get("type") or "no response"
            raise AuthExpired(f"ssid rejected by Riot ({detail})")

        uri = data.get("response", {}).get("parameters", {}).get("uri", "")
        fragment = urlparse(uri).fragment
        params = parse_qs(fragment)
        access_token = params.get("access_token", [""])[0]
        id_token = params.get("id_token", [""])[0]
        if not access_token:
            raise RiotError(f"no access_token in auth response: {uri[:120]}")

        # Riot re-sets ssid on reauth; read Set-Cookie headers directly because httpx
        # raises CookieConflict when the jar holds both the sent and the new ssid.
        new_cookies = {"ssid": _set_cookie(resp, "ssid", ssid)}
        rotated_tdid = _set_cookie(resp, "tdid", "")
        if rotated_tdid:
            new_cookies["tdid"] = rotated_tdid

        auth = _downstream(client, access_token, id_token, client_version)

    return auth, new_cookies


def _downstream(
    client: httpx.Client, access_token: str, id_token: str, client_version: str | None
) -> Auth:
    """Resolve entitlements, puuid and region/shard for a token pair."""
    auth_headers = {
        "User-Agent": _user_agent(client_version),
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

    ent = client.post(ENTITLEMENTS_URL, headers=auth_headers, json={})
    if ent.status_code == 429:
        raise RiotError("rate limited by Riot entitlements (429)")
    if ent.status_code == 401:
        raise AuthExpired("access_token rejected by entitlements (401)")
    if ent.status_code >= 400:
        raise RiotError(f"entitlements returned {ent.status_code}: {ent.text[:200]}")
    entitlements = ent.json().get("entitlements_token", "")
    if not entitlements:
        raise RiotError("no entitlements_token in response")

    info = client.get(USERINFO_URL, headers=auth_headers)
    if info.status_code >= 400:
        raise RiotError(f"userinfo returned {info.status_code}")
    puuid = info.json().get("sub", "")
    if not puuid:
        raise AuthExpired("userinfo has no sub (session not valid for an account)")

    geo = client.put(GEO_URL, headers=auth_headers, json={"id_token": id_token})
    region = "na"
    if geo.status_code < 400:
        region = geo.json().get("affinities", {}).get("live", "na")
    shard = SHARDS.get(region, "na")

    return Auth(access_token, id_token, entitlements, puuid, shard, region)


def auth_from_url(url: str, client_version: str | None = None) -> Auth:
    """One-shot auth from a pasted Riot redirect URL (works from a phone, 3h validity).

    The URL looks like http://localhost/redirect#access_token=...&id_token=...
    """
    parsed = urlparse(url.strip())
    fragment = parsed.fragment or parsed.query
    if not fragment:
        raise AuthExpired("no tokens in that URL (paste everything after the # too)")
    params = parse_qs(fragment)
    access_token = params.get("access_token", [""])[0]
    id_token = params.get("id_token", [""])[0]
    if not access_token:
        raise AuthExpired("no access_token in that URL")

    headers = {
        "User-Agent": _user_agent(client_version),
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Cache-Control": "no-cache",
    }
    with httpx.Client(timeout=TIMEOUT, headers=headers) as client:
        return _downstream(client, access_token, id_token, client_version)


def _set_cookie(resp: httpx.Response, name: str, fallback: str = "") -> str:
    """Value of `name` from the response's Set-Cookie headers (last one wins)."""
    value = fallback
    lowered = name.lower()
    for header in resp.headers.get_list("set-cookie"):
        pair = header.split(";", 1)[0]
        key, _, val = pair.partition("=")
        if key.strip().lower() == lowered and val.strip():
            value = val.strip()
    return value


def persist_cookies(new_cookies: dict[str, str]) -> bool:
    """Write a rotated ssid/tdid back to .env. Returns True if anything changed."""
    changed = False
    for key, env_key in (("ssid", "RIOT_SSID"), ("tdid", "RIOT_TDID")):
        value = new_cookies.get(key)
        if not value:
            continue
        current = config.load().get(env_key, "")
        if value != current:
            config.set_value(env_key, value)
            changed = True
    return changed


def session_from_env(client_version: str | None = None) -> tuple[Auth, bool]:
    ssid = config.get("RIOT_SSID", required=False)
    if not ssid:
        raise AuthExpired("RIOT_SSID is not set")
    tdid = config.get("RIOT_TDID", required=False)
    auth, new_cookies = reauth(ssid, tdid=tdid, client_version=client_version)
    rotated = persist_cookies(new_cookies)
    return auth, rotated
