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


def test_daily_payload_lists_watch_terms():
    st = _store()
    content = discord.build_daily_payload(st, 1000.0, ["ghost", "reaver"])["content"]
    assert content.endswith(" · watching: ghost, reaver")
    assert "watching" not in discord.build_daily_payload(st, 1000.0, [])["content"]
    assert "watching" not in discord.build_daily_payload(st, 1000.0)["content"]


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


def _run_post(monkeypatch, tmp_path, st, now, calls, daily_channel="cd"):
    from valorant_shop import cli, discord

    monkeypatch.setattr(cli, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(cli, "fetch_store", lambda token_url=None: st)
    monkeypatch.setattr(cli.time, "time", lambda: now)
    env = {
        "DISCORD_BOT_TOKEN": "tok",
        "DISCORD_CHANNEL_DAILY": daily_channel,
        "DISCORD_CHANNEL_ACCESSORIES": "ca",
        "WATCH_SKINS": "ghost",
        "WATCH_MENTION": "",
    }
    monkeypatch.setattr(cli.config, "get", lambda key, required=True: env.get(key, ""))
    monkeypatch.setattr(
        discord, "post", lambda payload, t, ch: calls.append(("post", ch, payload)) or "m-new"
    )
    monkeypatch.setattr(discord, "edit", lambda *a: calls.append(("edit", a[2], a[3])) or True)
    monkeypatch.setattr(
        discord, "delete", lambda t, ch, mid: calls.append(("delete", ch, mid)) or True
    )
    return cli.main(["post"])


def test_watch_alert_posted_once_per_rotation_and_deleted_on_rotation(monkeypatch, tmp_path):
    calls = []
    st = _store()
    assert _run_post(monkeypatch, tmp_path, st, 1000.0, calls) == 0
    alerts = [
        c for c in calls if c[0] == "post" and c[1] == "cd" and "Watchlist hit" in c[2]["content"]
    ]
    assert len(alerts) == 1
    assert alerts[0][2]["content"].endswith("Sovereign Ghost is in your shop")

    calls.clear()
    _run_post(monkeypatch, tmp_path, st, 2000.0, calls)  # same rotation (resets at 4600)
    assert [c for c in calls if c[0] in ("post", "delete") and "Watchlist" in str(c)] == []

    calls.clear()
    _run_post(monkeypatch, tmp_path, st, 5000.0, calls)  # rotation ended
    deletes = [c for c in calls if c[0] == "delete"]
    assert deletes == [("delete", "cd", "m-new")]
    assert len([c for c in calls if c[0] == "post" and "Watchlist hit" in c[2]["content"]]) == 1


def test_watch_alert_skipped_when_skin_not_in_shop(monkeypatch, tmp_path):
    calls = []
    st = _store()
    st.offers = [o for o in st.offers if "Ghost" not in o.name]
    st.accessories = []
    _run_post(monkeypatch, tmp_path, st, 1000.0, calls)
    assert [c for c in calls if c[0] == "post" and "Watchlist hit" in c[2]["content"]] == []
