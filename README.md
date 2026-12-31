# valorant-shop

Posts your daily Valorant store to Discord as embeds. Headless, no web UI.

One message per day: 4 daily skin offers (tier-coloured, with art + price), the featured
bundle, and the Kingdom-Credit accessory store (player cards + gun buddies, which rotate
weekly) plus your VP/KC balances. Discord caps a message at 10 embeds, so accessories are
trimmed to fit.

Auth is a Riot `ssid` cookie -> `POST /api/v1/authorization` reauth, so no interactive login
is needed while the cookie is alive. Riot rotates `ssid` on every reauth; the new value is
written back to `.env`, so a daily cron keeps the session alive indefinitely.

## Setup

```sh
uv sync
cp .env.example .env && chmod 600 .env   # fill RIOT_SSID, DISCORD_BOT_TOKEN
```

Grabbing `RIOT_SSID` (one time, desktop browser):

1. Open <https://auth.riotgames.com/authorize?redirect_uri=http%3A%2F%2Flocalhost%2Fredirect&client_id=riot-client&response_type=token%20id_token&nonce=1&scope=openid%20link%20ban%20lol_region%20account&prompt=login>
   and sign in. Landing on "can't reach localhost" is expected.
2. DevTools -> Application -> Cookies -> `https://auth.riotgames.com` -> copy `ssid`.
   The login form itself lives on `authenticate.riotgames.com` (cookies `authenticator.sid`,
   `tdid`, `__cflb`); `ssid` only appears on `auth.riotgames.com` after the credentials are
   submitted and the page bounces to `localhost/redirect`.
3. Paste into `.env` as `RIOT_SSID`.

## Use

```sh
uv run valorant-shop preview   # print the store, post nothing
uv run valorant-shop post      # post to DISCORD_CHANNEL_DAILY + DISCORD_CHANNEL_ACCESSORIES
uv run valorant-shop post --dry-run   # build embeds + print JSON, no network write
uv run valorant-shop post --token-url "<pasted redirect URL>"   # one-shot, no cookie (3h token)
uv run valorant-shop timers    # rename the locked voice channels to the time till reset
```

Exit codes: 0 ok, 2 auth expired (needs a fresh `ssid`), 3 Riot/API error.

`post` keeps one message per channel: the daily skins + bundle in `DISCORD_CHANNEL_DAILY`, the
Kingdom-Credit accessories in `DISCORD_CHANNEL_ACCESSORIES`. `state.json` remembers each
message id, so later runs edit that message in place (PATCH) instead of posting again; a fresh
message is posted only when the stored one is gone (deleted by hand, >14 days old). `--force`
posts a fresh message and deletes the old one. The same state stores each reset timestamp,
which is what `timers` reads to rename `VOICE_CHANNEL_DAILY` / `VOICE_CHANNEL_ACCESSORIES`
(`daily · 22h 39m`, `accessories · 6d 22h`). Watchlist alerts are still new messages.

## Deploy (this box)

- Cron: Hermes job `valorant-shop-daily`, `5 0 * * *` UTC -> `~/.hermes/scripts/valorant-shop.sh`.
- Countdown: `deploy/valorant-shop-timers.{service,timer}`, copied to `~/.config/systemd/user/`,
  `systemctl --user enable --now valorant-shop-timers.timer` (every 15 min, no Riot call).

## Watchlist

Set `WATCH_SKINS` in `.env` to comma-separated substrings (case-insensitive) of skin, bundle or
accessory names. After the normal post, `post` checks the current store and, on a hit, sends a
separate alert message to `DISCORD_CHANNEL_DAILY` (one embed per hit, ping `WATCH_MENTION` if set —
a Discord user id like `<@123...>`). Alerts dedupe per store reset, so a watched skin sitting in
the shop alerts once per rotation, not once per cron run. The daily shop message header ends with
`· watching: <terms>` so the channel shows what is being watched.

Each alert records the rotation it belongs to (daily reset, or the weekly accessory reset for
accessory hits) in `state.json` under `watch_alerts`. On the next run after that rotation ends the
alert message is deleted, so the channel only ever holds alerts for the current rotation. If a
delete fails the alert stays queued and is retried next run. `--force` clears live alerts and
re-alerts the current hits.

## Tests

```sh
uv run pytest -q && uv run ruff check .
```

## Notes

- Uses Riot's unofficial storefront endpoint (`pd.{shard}.a.pvp.net`) with your session token.
  Read-only, once a day. Not sanctioned by Riot; small ToS risk, same as any shop checker.
- Asset data (names, art, prices, client version) comes from <https://valorant-api.com>.
