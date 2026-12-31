"""Discord embed building + posting."""

from __future__ import annotations

import json
import time

import httpx

from .store import Store

API = "https://discord.com/api/v10"
USER_AGENT = "DiscordBot (https://github.com/dvorakman/valorant-shop, 0.1)"


def _color(hex_color: str, default: int = 0x2B2D31) -> int:
    """Discord colors are 24-bit; valorant-api highlight colors carry an alpha channel."""
    try:
        return int(hex_color.lstrip("#"), 16) & 0xFFFFFF
    except (ValueError, AttributeError):
        return default


def _duration(seconds: int) -> str:
    seconds = max(int(seconds), 0)
    hours, minutes = divmod(seconds // 60, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days}d {hours}h"
    return f"{hours}h {minutes}m"


def build_daily_payload(
    store: Store, now: float | None = None, watch_terms: list[str] | None = None
) -> dict:
    """Skins + featured bundle -> #daily-shop."""
    now = now or time.time()
    reset_at = int(now + store.seconds_remaining)

    content = f"**Daily shop** · rotates <t:{reset_at}:R>" + (
        f" · wallet **{store.wallet_vp:,} VP**" if store.wallet_vp else ""
    )
    if watch_terms:
        content += f" · watching: {', '.join(watch_terms)}"

    embeds = []
    for offer in store.offers:
        embed = {
            "title": offer.name,
            "description": f"**{offer.price:,} VP**"
            + (f" · {offer.tier_name}" if offer.tier_name else ""),
            "color": _color(offer.tier_color),
        }
        if offer.icon:
            embed["image"] = {"url": offer.icon}
        embeds.append(embed)

    if store.bundle:
        b = store.bundle
        price_line = f"**{b.total_discounted:,} VP**"
        if b.total_base and b.total_base != b.total_discounted:
            price_line += f" ~~{b.total_base:,}~~"
        description = f"{price_line} · refreshes in {_duration(b.seconds_remaining)}"
        if b.items:
            description += f"\n{', '.join(b.items[:12])}"
            if len(b.items) > 12:
                description += f" +{len(b.items) - 12} more"
        bundle_embed = {"title": f"Bundle: {b.name}", "description": description}
        if b.icon:
            bundle_embed["image"] = {"url": b.icon}
        embeds.append(bundle_embed)

    return {"content": content, "embeds": embeds}


def build_accessories_payload(store: Store, now: float | None = None) -> dict:
    """Kingdom-Credit accessories (weekly refresh) -> #accessories-shop."""
    now = now or time.time()
    reset_at = int(now + store.accessories_seconds_remaining)

    content = f"**Accessory store** · rotates <t:{reset_at}:R>" + (
        f" · wallet **{store.wallet_kc:,} KC**" if store.wallet_kc else ""
    )

    embeds = []
    for acc in store.accessories[:10]:
        embed = {
            "title": acc.name,
            "description": f"**{acc.price:,} KC** · {acc.kind}",
            "color": 0xD4AF37,
        }
        if acc.icon:
            embed["image"] = {"url": acc.icon}
        embeds.append(embed)

    return {"content": content, "embeds": embeds}


def build_watch_payload(hits, mention: str = "") -> dict:
    """Alert for watchlist hits: one embed per matched skin/gun."""
    names = ", ".join(h.name for h in hits)
    if mention.strip().isdigit():
        mention = f"<@{mention.strip()}>"
    content = (f"{mention} " if mention else "") + f"**Watchlist hit** — {names} is in your shop"
    embeds = []
    for hit in hits:
        embed = {
            "title": hit.name,
            "description": f"{hit.detail} · {hit.where}",
            "color": _color(hit.color, 0xFF4655),
        }
        if hit.icon:
            embed["image"] = {"url": hit.icon}
        embeds.append(embed)
    return {"content": content[:2000], "embeds": embeds[:10]}


def post(payload: dict, token: str, channel_id: str) -> str:
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            f"{API}/channels/{channel_id}/messages",
            headers=_headers(token),
            content=json.dumps(payload),
        )
    if resp.status_code >= 400:
        raise RuntimeError(f"discord returned {resp.status_code}: {resp.text[:300]}")
    return resp.json()["id"]


def edit(payload: dict, token: str, channel_id: str, message_id: str) -> bool:
    """Overwrite an existing message in place.

    Returns False when the message is gone or no longer editable (deleted by hand,
    >14 days old, someone else's message) so the caller can fall back to a fresh
    post; raises on anything else.
    """
    with httpx.Client(timeout=30.0) as client:
        resp = client.patch(
            f"{API}/channels/{channel_id}/messages/{message_id}",
            headers=_headers(token),
            content=json.dumps(payload),
        )
    if resp.status_code in (400, 403, 404):
        return False
    if resp.status_code >= 400:
        raise RuntimeError(f"discord returned {resp.status_code}: {resp.text[:300]}")
    return True


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bot {token}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }


def delete(token: str, channel_id: str, message_id: str) -> bool:
    """Delete a message; False when it is already gone."""
    with httpx.Client(timeout=30.0, headers=_headers(token)) as client:
        resp = client.delete(f"{API}/channels/{channel_id}/messages/{message_id}")
    if resp.status_code in (404, 400):
        return False
    if resp.status_code >= 400:
        raise RuntimeError(f"discord returned {resp.status_code}: {resp.text[:300]}")
    return True


def rename_channel(token: str, channel_id: str, name: str) -> bool:
    """PATCH a channel name, but only when it differs.

    Discord allows ~2 renames / 10 min per channel; a 15-minute tick would burn
    that budget if we PATCHed unconditionally. Returns True if it renamed.
    """
    with httpx.Client(timeout=30.0, headers=_headers(token)) as client:
        current = client.get(f"{API}/channels/{channel_id}")
        if current.status_code >= 400:
            raise RuntimeError(f"discord GET channel {channel_id}: {current.status_code}")
        if current.json().get("name") == name:
            return False
        resp = client.patch(f"{API}/channels/{channel_id}", json={"name": name})
    if resp.status_code >= 400:
        raise RuntimeError(
            f"discord PATCH channel {channel_id}: {resp.status_code} {resp.text[:200]}"
        )
    return True
