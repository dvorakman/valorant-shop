"""CLI: fetch the store, print or post it."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import httpx

from . import assets, config, discord, riot, store

STATE_PATH = Path.home() / ".cache" / "valorant-shop" / "state.json"

EXIT_OK = 0
EXIT_ENV = 1
EXIT_AUTH = 2
EXIT_API = 3
EXIT_DISCORD = 4


def _signature(st: store.Store) -> str:
    key = "|".join(sorted(f"{o.name}:{o.price}" for o in st.offers))
    key += "#" + "|".join(sorted(f"{a.name}:{a.price}" for a in st.accessories))
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def _already_posted(sig: str) -> str | None:
    if not STATE_PATH.exists():
        return None
    try:
        data = json.loads(STATE_PATH.read_text())
    except ValueError:
        return None
    if data.get("signature") == sig:
        return data.get("message_id", "?")
    return None


def _record_post(sig: str, message_id: str) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(
        json.dumps({"signature": sig, "message_id": message_id, "posted_at": time.time()})
    )


def fetch_store(token_url: str | None = None) -> store.Store:
    a = assets.load()
    if token_url:
        auth = riot.auth_from_url(token_url, client_version=a.client_version)
    else:
        auth, rotated = riot.session_from_env(client_version=a.client_version)
        if rotated:
            print("note: ssid rotated, .env updated", file=sys.stderr)
    raw = store.fetch_raw(auth, a)
    wallet = store.fetch_wallet(auth, a)
    return store.parse_store(raw, a, wallet)


def cmd_preview(args: argparse.Namespace) -> int:
    st = fetch_store(args.token_url)
    print(f"wallet: {st.wallet_vp:,} VP / {st.wallet_radianite:,} RP / {st.wallet_kc:,} KC")
    print(f"rotates in: {st.seconds_remaining // 60} min")
    for o in st.offers:
        print(f"  - {o.name} — {o.price:,} VP ({o.tier_name})")
    if st.bundle:
        print(f"bundle: {st.bundle.name} — {st.bundle.total_discounted:,} VP")
    if st.accessories:
        print(f"accessories (rotates in {st.accessories_seconds_remaining // 3600} h):")
        for a in st.accessories:
            print(f"  - {a.name} — {a.price:,} KC ({a.kind})")
    return EXIT_OK


def cmd_post(args: argparse.Namespace) -> int:
    st = fetch_store(args.token_url)
    payload = discord.build_payload(st)

    if args.dry_run:
        print(json.dumps(payload, indent=2))
        return EXIT_OK

    sig = _signature(st)
    if not args.force:
        existing = _already_posted(sig)
        if existing:
            print(f"already posted (message {existing}), skipping")
            return EXIT_OK

    token = config.get("DISCORD_BOT_TOKEN")
    channel = config.get("DISCORD_CHANNEL_ID")
    try:
        message_id = discord.post(payload, token, channel)
    except httpx.HTTPError as exc:
        print(f"discord network error: {exc}", file=sys.stderr)
        return EXIT_DISCORD
    except RuntimeError as exc:
        print(f"discord error: {exc}", file=sys.stderr)
        return EXIT_DISCORD

    _record_post(sig, message_id)
    print(f"posted to {channel} (message {message_id})")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="valorant-shop", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--token-url",
        default=None,
        help="paste a Riot redirect URL instead of using the ssid cookie (3h token, no rotation)",
    )

    sub.add_parser("preview", parents=[common], help="print the store, post nothing").set_defaults(
        func=cmd_preview
    )

    post_parser = sub.add_parser("post", parents=[common], help="post embeds to Discord")
    post_parser.add_argument("--dry-run", action="store_true", help="print payload JSON only")
    post_parser.add_argument("--force", action="store_true", help="post even if already posted")
    post_parser.set_defaults(func=cmd_post)

    args = parser.parse_args(argv)

    try:
        return args.func(args)
    except riot.AuthExpired as exc:
        print(f"AUTH EXPIRED: {exc} — need a fresh RIOT_SSID (or --token-url)", file=sys.stderr)
        return EXIT_AUTH
    except riot.RiotError as exc:
        print(f"riot error: {exc}", file=sys.stderr)
        return EXIT_API
    except config.EnvError as exc:
        print(f"env error: {exc}", file=sys.stderr)
        return EXIT_ENV
    except httpx.HTTPError as exc:
        print(f"network error: {exc}", file=sys.stderr)
        return EXIT_API


if __name__ == "__main__":
    raise SystemExit(main())
