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
uv run valorant-shop post      # post embeds to DISCORD_CHANNEL_ID
uv run valorant-shop post --dry-run   # build embeds + print JSON, no network write
uv run valorant-shop post --token-url "<pasted redirect URL>"   # one-shot, no cookie (3h token)
```

Exit codes: 0 ok, 2 auth expired (needs a fresh `ssid`), 3 Riot/API error.

`post` records the shop signature in `state.json` and refuses to double-post the same
rotation unless `--force` is passed, so a re-run or double cron fire is harmless.

## Tests

```sh
uv run pytest -q && uv run ruff check .
```

## Notes

- Uses Riot's unofficial storefront endpoint (`pd.{shard}.a.pvp.net`) with your session token.
  Read-only, once a day. Not sanctioned by Riot; small ToS risk, same as any shop checker.
- Asset data (names, art, prices, client version) comes from <https://valorant-api.com>.
