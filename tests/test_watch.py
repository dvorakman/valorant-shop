from valorant_shop import discord, watch
from valorant_shop.store import Accessory, Bundle, Offer, Store


def _store() -> Store:
    return Store(
        offers=[
            Offer("Sovereign Ghost", 1775, "Premium", "#d1b06bff", "http://x/1.png"),
            Offer("Reaver Vandal", 1775, "Premium", "#d1b06bff", ""),
        ],
        bundle=Bundle(
            name="Sovereign Collection",
            icon="",
            total_discounted=7000,
            total_base=8000,
            items=["Sovereign Phantom", "Sovereign Ares"],
            seconds_remaining=100,
        ),
        wallet_vp=500,
        wallet_radianite=0,
        seconds_remaining=3600,
        accessories=[Accessory("Ion Buddy", 300, "Buddy", "")],
        wallet_kc=0,
        accessories_seconds_remaining=86400,
    )


def test_parse_terms_strips_and_lowercases():
    assert watch.parse_terms(" Reaver , , ION buddy,") == ["reaver", "ion buddy"]


def test_find_hits_matches_offer_bundle_item_and_accessory():
    st, terms = _store(), watch.parse_terms("ghost, sovereign collection, ion")
    hits = watch.find_hits(st, terms)
    assert {(h.name, h.where) for h in hits} == {
        ("Sovereign Ghost", "daily"),
        ("Sovereign Collection", "bundle"),
        ("Ion Buddy", "accessories"),
    }


def test_find_hits_matches_bundle_items():
    hits = watch.find_hits(_store(), watch.parse_terms("phantom"))
    assert [(h.name, h.where) for h in hits] == [("Sovereign Phantom", "bundle")]


def test_find_hits_empty_terms_is_noop():
    assert watch.find_hits(_store(), []) == []


def test_build_watch_payload_wraps_numeric_mention():
    hits = watch.find_hits(_store(), watch.parse_terms("ghost"))
    assert discord.build_watch_payload(hits, "42")["content"].startswith("<@42> ")
    assert not discord.build_watch_payload(hits)["content"].startswith("<@")


def test_build_watch_payload_pings_and_limits_embeds():
    hits = watch.find_hits(_store(), watch.parse_terms("sovereign"))
    payload = discord.build_watch_payload(hits, mention="<@42>")
    assert payload["content"].startswith("<@42> ")
    assert len(payload["embeds"]) <= 10
    assert payload["embeds"][0]["title"] in {"Sovereign Ghost", "Sovereign Collection"}
    assert 0 <= payload["embeds"][0]["color"] <= 0xFFFFFF
