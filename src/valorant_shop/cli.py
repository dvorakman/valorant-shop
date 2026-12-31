"""CLI: fetch the store, print or post it."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import httpx

from . import assets, config, discord, riot, store, watch

STATE_PATH = Path.home() / ".cache" / "valorant-shop" / "state.json"

EXIT_OK = 0
EXIT_ENV = 1
EXIT_AUTH = 2
EXIT_API = 3
EXIT_DISCORD = 4


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def signature_daily(st: store.Store) -> str:
    return _hash("|".join(sorted(f"{o.name}:{o.price}" for o in st.offers)))


def signature_accessories(st: store.Store) -> str:
    return _hash("|".join(sorted(f"{a.name}:{a.price}" for a in st.accessories)))


def load_state() -> dict:
    if not STATE_PATH.exists():
        return {}
    try:
        data = json.loads(STATE_PATH.read_text())
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1))
    tmp.replace(STATE_PATH)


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


def sync_message(
    existing: str | None, payload: dict, token: str, channel: str, force: bool = False
) -> tuple[str, str]:
    """Keep one shop message per channel: edit it in place, post only if it is gone.

    `force` posts a fresh message and deletes the old one. Returns (message_id, action).
    """
    if force:
        message_id = discord.post(payload, token, channel)
        if existing and existing != message_id:
            discord.delete(token, channel, existing)
        return message_id, "posted (fresh)"
    if existing and discord.edit(payload, token, channel, existing):
        return existing, "edited in place"
    return discord.post(payload, token, channel), "posted"


def _alert_names(alert: dict) -> list[str]:
    return alert.get("names") or [alert.get("name", "")]


def hit_reset_at(hit, st: store.Store, now: float) -> int:
    """When the rotation a watch hit belongs to ends (daily shop vs weekly accessories)."""
    seconds = (
        st.accessories_seconds_remaining if hit.where == "accessories" else st.seconds_remaining
    )
    return int(now + seconds)


def cmd_post(args: argparse.Namespace) -> int:
    st = fetch_store(args.token_url)
    now = time.time()
    terms = watch.parse_terms(config.get("WATCH_SKINS", required=False))
    daily_payload = discord.build_daily_payload(st, now, terms)
    acc_payload = discord.build_accessories_payload(st, now)

    if args.dry_run:
        print(json.dumps({"daily": daily_payload, "accessories": acc_payload}, indent=2))
        return EXIT_OK

    token = config.get("DISCORD_BOT_TOKEN")
    state = load_state()
    exit_code = EXIT_OK

    targets = [
        (
            "daily",
            signature_daily(st),
            daily_payload,
            config.get("DISCORD_CHANNEL_DAILY"),
            int(now + st.seconds_remaining),
        ),
        (
            "accessories",
            signature_accessories(st),
            acc_payload,
            config.get("DISCORD_CHANNEL_ACCESSORIES"),
            int(now + st.accessories_seconds_remaining),
        ),
    ]

    for key, sig, payload, channel, reset_at in targets:
        if key == "accessories" and not st.accessories:
            continue
        existing = (state.get(key) or {}).get("message_id")
        try:
            message_id, action = sync_message(existing, payload, token, channel, args.force)
        except (httpx.HTTPError, RuntimeError) as exc:
            print(f"{key}: discord error: {exc}", file=sys.stderr)
            exit_code = EXIT_DISCORD
            continue
        state[key] = {"signature": sig, "message_id": message_id, "reset_at": reset_at}
        save_state(state)
        print(f"{key}: {action} in {channel} (message {message_id})")

    hits = watch.find_hits(st, terms)
    channel_daily = config.get("DISCORD_CHANNEL_DAILY")
    live = [a for a in state.get("watch_alerts") or [] if a["reset_at"] > now]
    expired = [a for a in state.get("watch_alerts") or [] if a["reset_at"] <= now]
    if args.force:
        expired, live = live + expired, []
    for alert in expired:
        try:
            discord.delete(token, channel_daily, alert["message_id"])
        except (httpx.HTTPError, RuntimeError) as exc:
            print(f"watch: delete failed for {alert['message_id']}: {exc}", file=sys.stderr)
            exit_code = EXIT_DISCORD
            live.append(alert)
            continue
        print(f"watch: cleared alert for {', '.join(_alert_names(alert))}")
    state["watch_alerts"] = live
    save_state(state)

    if hits:
        current = {h.name: hit_reset_at(h, st, now) for h in hits}
        alerted = {n for a in live for n in _alert_names(a)}
        fresh = [h for h in hits if h.name not in alerted]
        if fresh:
            payload = discord.build_watch_payload(
                fresh, config.get("WATCH_MENTION", required=False)
            )
            try:
                message_id = discord.post(payload, token, channel_daily)
            except (httpx.HTTPError, RuntimeError) as exc:
                print(f"watch: discord error: {exc}", file=sys.stderr)
                exit_code = EXIT_DISCORD
            else:
                names = [h.name for h in fresh]
                state.setdefault("watch_alerts", []).append(
                    {
                        "names": names,
                        "name": ", ".join(names),
                        "reset_at": min(current[n] for n in names),
                        "message_id": message_id,
                    }
                )
                save_state(state)
                print(f"watch: alerted for {', '.join(names)} (message {message_id})")

    return exit_code


def _remaining(seconds: float) -> str:
    seconds = max(int(seconds), 0)
    if seconds == 0:
        return "resetting…"
    days, rest = divmod(seconds, 86400)
    hours, minutes = divmod(rest // 60, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def cmd_timers(args: argparse.Namespace) -> int:
    """Rename the two locked voice channels to the time left before each reset."""
    state = load_state()
    token = config.get("DISCORD_BOT_TOKEN")
    now = time.time()
    exit_code = EXIT_OK

    targets = [
        ("daily", "VOICE_CHANNEL_DAILY", "daily"),
        ("accessories", "VOICE_CHANNEL_ACCESSORIES", "accessories"),
    ]
    for key, cfg_key, prefix in targets:
        reset_at = (state.get(key) or {}).get("reset_at")
        if not reset_at:
            print(f"{key}: no reset_at in state, skipping", file=sys.stderr)
            continue
        name = f"{prefix} · {_remaining(reset_at - now)}"
        try:
            changed = discord.rename_channel(token, config.get(cfg_key), name)
        except (httpx.HTTPError, RuntimeError) as exc:
            print(f"{key}: rename failed: {exc}", file=sys.stderr)
            exit_code = EXIT_DISCORD
            continue
        print(f"{key}: {'renamed to' if changed else 'unchanged'} {name!r}")
    return exit_code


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

    sub.add_parser(
        "timers", help="rename the locked voice channels to the time left before reset"
    ).set_defaults(func=cmd_timers)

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
