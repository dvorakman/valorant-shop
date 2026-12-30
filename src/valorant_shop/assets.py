"""Asset metadata from valorant-api.com (skins, tiers, bundles, client version)."""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx

BASE_URL = "https://valorant-api.com/v1"
CACHE_PATH = Path.home() / ".cache" / "valorant-shop" / "assets.json"
CACHE_TTL = 12 * 3600
CACHE_VERSION = 2

CLIENT_PLATFORM = (
    "ew0KCSJwbGF0Zm9ybVR5cGUiOiAiUEMiLA0KCSJwbGF0Zm9ybU9TIjogIldpbmRvd3MiLA0KCSJwbGF0"
    "Zm9ybU9TVmVyc2lvbiI6ICIxMC4wLjE5MDQyLjEuMjU2LjY0Yml0IiwNCgkicGxhdGZvcm1DaGlwc2V0"
    "IjogIlVua25vd24iDQp9"
)


class Assets:
    def __init__(self, data: dict) -> None:
        self.client_version: str = data["client_version"]
        self._skins: dict[str, dict] = data["skins"]
        self._levels: dict[str, str] = data["levels"]
        self._tiers: dict[str, dict] = data["tiers"]
        self._bundles: dict[str, dict] = data["bundles"]

    # --- lookups ---

    def skin(self, uuid: str) -> dict | None:
        key = uuid.lower()
        if key in self._skins:
            return self._skins[key]
        parent = self._levels.get(key)
        return self._skins.get(parent) if parent else None

    def tier(self, uuid: str) -> dict | None:
        return self._tiers.get(uuid.lower())

    def bundle(self, uuid: str) -> dict | None:
        return self._bundles.get(uuid.lower())


def _fetch() -> dict:
    with httpx.Client(timeout=30.0) as client:
        skins = client.get(f"{BASE_URL}/weapons/skins").json()["data"]
        tiers = client.get(f"{BASE_URL}/contenttiers").json()["data"]
        version = client.get(f"{BASE_URL}/version").json()["data"]
        bundles = client.get(f"{BASE_URL}/bundles").json()["data"]

    out_skins: dict[str, dict] = {}
    levels: dict[str, str] = {}
    for skin in skins:
        uuid = skin["uuid"].lower()
        icon = skin.get("displayIcon") or ""
        if not icon:
            chromas = skin.get("chromas") or []
            icon = chromas[0].get("fullRender", "") if chromas else ""
        if not icon:
            levels = skin.get("levels") or []
            icon = levels[0].get("displayIcon", "") if levels else ""
        out_skins[uuid] = {
            "uuid": uuid,
            "displayName": skin.get("displayName") or "",
            "displayIcon": icon,
            "contentTierUuid": (skin.get("contentTierUuid") or "").lower(),
        }
        for level in skin.get("levels") or []:
            levels[level["uuid"].lower()] = uuid

    return {
        "version": CACHE_VERSION,
        "fetched_at": time.time(),
        "client_version": version.get("riotClientVersion", ""),
        "skins": out_skins,
        "levels": levels,
        "tiers": {
            t["uuid"].lower(): {
                "name": t.get("devName") or "",
                "highlight_color": t.get("highlightColor") or "",
            }
            for t in tiers
        },
        "bundles": {
            b["uuid"].lower(): {
                "displayName": b.get("displayName") or "",
                "displayIcon": b.get("displayIcon") or b.get("displayIcon2") or "",
                "description": b.get("description") or "",
            }
            for b in bundles
        },
    }


def load(force: bool = False) -> Assets:
    if not force and CACHE_PATH.exists():
        try:
            cached = json.loads(CACHE_PATH.read_text())
            fresh = time.time() - cached.get("fetched_at", 0) < CACHE_TTL
            if cached.get("version") == CACHE_VERSION and fresh:
                return Assets(cached)
        except (ValueError, KeyError):
            pass
    data = _fetch()
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(data))
    return Assets(data)
