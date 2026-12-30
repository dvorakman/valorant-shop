import httpx

from valorant_shop import assets, config, discord, riot
from valorant_shop.store import parse_offer, parse_store

ASSETS = assets.Assets(
    {
        "client_version": "release-13.11-shipping-8-6022148",
        "skins": {
            "skin-uu": {
                "uuid": "skin-uu",
                "displayName": "Reaver Vandal",
                "displayIcon": "https://media.valorant-api.com/reaver.png",
                "contentTierUuid": "tier-uu",
            }
        },
        "levels": {"level-uu": "skin-uu"},
        "tiers": {"tier-uu": {"name": "Premeium", "highlight_color": "ff0000"}},
        "bundles": {"bundle-uu": {"displayName": "Reaver", "displayIcon": "https://b.png"}},
    }
)

STORE = {
    "SkinsPanelLayout": {
        "SingleItemStoreOffers": [
            {
                "OfferID": "level-uu",
                "Cost": {"85ad13f7-3d1b-5128-9eb2-7cd8ee0b5741": 1775},
                "Rewards": [{"ItemID": "level-uu"}],
            }
        ],
        "SingleItemOffersRemainingDurationInSeconds": 5400,
    },
    "FeaturedBundle": {
        "Bundles": [
            {
                "DataAssetID": "bundle-uu",
                "Items": [
                    {
                        "Item": {"ItemID": "skin-uu"},
                        "BasePrice": 2000,
                        "DiscountedPrice": 1500,
                    }
                ],
                "DurationRemainingInSeconds": 86400,
            }
        ]
    },
}


def test_parse_offer_resolves_level_uuid_to_skin():
    offer = parse_offer(STORE["SkinsPanelLayout"]["SingleItemStoreOffers"][0], ASSETS)
    assert offer.name == "Reaver Vandal"
    assert offer.price == 1775
    assert offer.tier_name == "Premeium"
    assert offer.icon.endswith("reaver.png")


def test_parse_store_bundle_totals():
    st = parse_store(STORE, ASSETS, wallet=(500, 10))
    assert len(st.offers) == 1
    assert st.bundle is not None
    assert st.bundle.total_base == 2000
    assert st.bundle.total_discounted == 1500
    assert st.bundle.items == ["Reaver Vandal"]
    assert st.wallet_vp == 500


def test_build_payload_has_embed_per_offer_plus_bundle():
    st = parse_store(STORE, ASSETS, wallet=(500, 10))
    payload = discord.build_payload(st, now=1_700_000_000)
    assert "wallet **500 VP**" in payload["content"]
    assert len(payload["embeds"]) == 2
    first = payload["embeds"][0]
    assert first["title"] == "Reaver Vandal"
    assert first["color"] == 0xFF0000
    assert first["image"]["url"].endswith("reaver.png")
    assert payload["embeds"][1]["title"] == "Bundle: Reaver"


def test_color_fallback_on_garbage():
    assert discord._color("not-a-colour") == 0x2B2D31
    assert discord._color("") == 0x2B2D31


def test_color_masks_alpha_channel():
    # valorant-api highlight colors are ARGB; Discord rejects anything > 0xFFFFFF
    assert discord._color("f5a0a0b3") == 0xA0A0B3


def test_set_cookie_reads_rotated_value_from_headers():
    r = httpx.Response(
        200,
        headers=[
            ("set-cookie", "ssid=old; Path=/; HttpOnly"),
            ("set-cookie", "ssid=new; Path=/; HttpOnly"),
        ],
    )
    assert riot._set_cookie(r, "ssid", "sent") == "new"
    assert riot._set_cookie(httpx.Response(200), "ssid", "sent") == "sent"
    assert riot._set_cookie(httpx.Response(200), "tdid") == ""


def test_env_set_value_roundtrip(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# comment\nRIOT_SSID=old\nDISCORD_CHANNEL_ID=123\n")
    monkeypatch.setattr(config, "ENV_PATH", env)
    config.set_value("RIOT_SSID", "new-ssid")
    text = env.read_text()
    assert "RIOT_SSID=new-ssid" in text
    assert "# comment" in text
    assert text.index("RIOT_SSID") < text.index("DISCORD_CHANNEL_ID")
    assert oct(env.stat().st_mode)[-3:] == "600"
