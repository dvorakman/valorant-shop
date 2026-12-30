"""Storefront fetch + parsing."""

from __future__ import annotations

from dataclasses import dataclass, field

import httpx

from .assets import CLIENT_PLATFORM, Assets
from .riot import Auth, RiotError

VP_CURRENCY = "85ad13f7-3d1b-5128-9eb2-7cd8ee0b5741"
RADIANITE_CURRENCY = "e59aa87c-4cbf-517a-5983-6e81511be9b7"
KC_CURRENCY = "85ca954a-41f2-ce94-9b45-8ca3dd39a00d"
TIMEOUT = 30.0


@dataclass
class Offer:
    name: str
    price: int
    tier_name: str
    tier_color: str
    icon: str


@dataclass
class Accessory:
    name: str
    price: int
    kind: str
    icon: str


@dataclass
class Bundle:
    name: str
    icon: str
    total_discounted: int
    total_base: int
    items: list[str] = field(default_factory=list)
    seconds_remaining: int = 0


@dataclass
class Store:
    offers: list[Offer]
    bundle: Bundle | None
    wallet_vp: int
    wallet_radianite: int
    seconds_remaining: int
    accessories: list[Accessory] = field(default_factory=list)
    wallet_kc: int = 0
    accessories_seconds_remaining: int = 0


def _headers(auth: Auth, assets: Assets) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {auth.access_token}",
        "X-Riot-Entitlements-JWT": auth.entitlements,
        "X-Riot-ClientPlatform": CLIENT_PLATFORM,
        "X-Riot-ClientVersion": assets.client_version,
        "Content-Type": "application/json",
        "User-Agent": "ShooterGame/13.11 Windows/10.0.19042.1.256.64bit",
    }


def fetch_raw(auth: Auth, assets: Assets) -> dict:
    url = f"https://pd.{auth.shard}.a.pvp.net/store/v3/storefront/{auth.puuid}"
    with httpx.Client(timeout=TIMEOUT, headers=_headers(auth, assets)) as client:
        resp = client.post(url, json={})
        if resp.status_code == 429:
            raise RiotError("rate limited by storefront (429)")
        if resp.status_code in (401, 403):
            raise RiotError(f"storefront rejected the session ({resp.status_code})")
        if resp.status_code >= 400:
            raise RiotError(f"storefront returned {resp.status_code}: {resp.text[:200]}")
        return resp.json()


def fetch_wallet(auth: Auth, assets: Assets) -> tuple[int, int, int]:
    url = f"https://pd.{auth.shard}.a.pvp.net/store/v1/wallet/{auth.puuid}"
    with httpx.Client(timeout=TIMEOUT, headers=_headers(auth, assets)) as client:
        resp = client.get(url)
        if resp.status_code >= 400:
            return 0, 0, 0
        balances = resp.json().get("Balances", {})
    return (
        balances.get(VP_CURRENCY, 0),
        balances.get(RADIANITE_CURRENCY, 0),
        balances.get(KC_CURRENCY, 0),
    )


def parse_offer(raw_offer: dict, assets: Assets) -> Offer:
    rewards = raw_offer.get("Rewards") or []
    item_uuid = rewards[0].get("ItemID") if rewards else raw_offer.get("OfferID", "")
    skin = assets.skin(item_uuid) or assets.skin(raw_offer.get("OfferID", ""))
    price = (raw_offer.get("Cost") or {}).get(VP_CURRENCY, 0)

    if not skin:
        return Offer(
            name="Unknown Skin",
            price=price,
            tier_name="Unknown",
            tier_color="",
            icon="",
        )

    tier = assets.tier(skin.get("contentTierUuid", "")) or {}
    return Offer(
        name=skin["displayName"] or "Unknown Skin",
        price=price,
        tier_name=tier.get("name", "").title() or "Unknown",
        tier_color=tier.get("highlight_color", ""),
        icon=skin.get("displayIcon", ""),
    )


def parse_bundle(raw: dict, assets: Assets) -> Bundle | None:
    bundles = (raw.get("FeaturedBundle") or {}).get("Bundles") or []
    if not bundles:
        return None

    top = bundles[0]
    info = assets.bundle(top.get("DataAssetID", "")) or {}
    items: list[str] = []
    total_base = 0
    total_discounted = 0

    for item in top.get("Items") or []:
        uuid = (item.get("Item") or {}).get("ItemID", "")
        base = item.get("BasePrice", 0) or 0
        discounted = item.get("DiscountedPrice", base) or 0
        total_base += base
        total_discounted += discounted
        skin = assets.skin(uuid)
        if skin:
            items.append(skin["displayName"])

    return Bundle(
        name=info.get("displayName") or "Unknown Bundle",
        icon=info.get("displayIcon") or "",
        total_discounted=total_discounted,
        total_base=total_base,
        items=items,
        seconds_remaining=top.get("DurationRemainingInSeconds", 0) or 0,
    )


def parse_accessories(raw: dict, assets: Assets) -> list[Accessory]:
    """Kingom-Credit rotating store: player cards and gun buddies (weekly refresh)."""
    store = raw.get("AccessoryStore") or {}
    out: list[Accessory] = []
    for entry in store.get("AccessoryStoreOffers") or []:
        offer = entry.get("Offer") or entry
        cost = (offer.get("Cost") or {}).get(KC_CURRENCY, 0)
        rewards = offer.get("Rewards") or []
        item_uuid = rewards[0].get("ItemID", "") if rewards else offer.get("OfferID", "")
        info = assets.accessory(item_uuid) or {}
        out.append(
            Accessory(
                name=info.get("displayName") or "Unknown Accessory",
                price=cost,
                kind=info.get("kind") or "Accessory",
                icon=info.get("displayIcon") or "",
            )
        )
    return out


def parse_store(raw: dict, assets: Assets, wallet: tuple[int, int, int] = (0, 0, 0)) -> Store:
    panel = raw.get("SkinsPanelLayout") or {}
    offers = [parse_offer(o, assets) for o in panel.get("SingleItemStoreOffers") or []]
    accessories_store = raw.get("AccessoryStore") or {}
    return Store(
        offers=offers,
        bundle=parse_bundle(raw, assets),
        wallet_vp=wallet[0],
        wallet_radianite=wallet[1],
        seconds_remaining=panel.get("SingleItemOffersRemainingDurationInSeconds", 0) or 0,
        accessories=parse_accessories(raw, assets),
        wallet_kc=wallet[2] if len(wallet) > 2 else 0,
        accessories_seconds_remaining=(
            accessories_store.get("AccessoryStoreRemainingDurationInSeconds", 0) or 0
        ),
    )
