"""Watchlist: match store offers/bundles against terms from WATCH_SKINS."""

from __future__ import annotations

from dataclasses import dataclass

from .store import Store


@dataclass
class Hit:
    name: str
    where: str  # "daily" / "bundle" / "accessories"
    detail: str
    color: str = ""
    icon: str = ""


def parse_terms(raw: str) -> list[str]:
    return [t.strip().lower() for t in raw.split(",") if t.strip()]


def _matches(name: str, terms: list[str]) -> bool:
    low = name.lower()
    return any(t in low for t in terms)


def find_hits(store: Store, terms: list[str]) -> list[Hit]:
    if not terms:
        return []
    hits: list[Hit] = []
    for offer in store.offers:
        if _matches(offer.name, terms):
            hits.append(
                Hit(
                    offer.name,
                    "daily",
                    f"{offer.price:,} VP · {offer.tier_name}",
                    offer.tier_color,
                    offer.icon,
                )
            )
    bundle = store.bundle
    if bundle:
        if _matches(bundle.name, terms):
            hits.append(
                Hit(bundle.name, "bundle", f"{bundle.total_discounted:,} VP", "", bundle.icon)
            )
        else:
            for item in bundle.items:
                if _matches(item, terms):
                    hits.append(Hit(item, "bundle", f"in bundle {bundle.name}", "", bundle.icon))
    for acc in store.accessories:
        if _matches(acc.name, terms):
            hits.append(
                Hit(acc.name, "accessories", f"{acc.price:,} KC · {acc.kind}", "", acc.icon)
            )
    return hits
