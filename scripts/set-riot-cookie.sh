#!/usr/bin/env bash
# Store Riot session cookies in ~/valorant-shop/.env, then verify with a live preview.
#
# Usage:
#   scripts/set-riot-cookie.sh                 # interactive prompts (echo off)
#   scripts/set-riot-cookie.sh <ssid> [tdid]   # args
#   RIOT_SSID=... RIOT_TDID=... scripts/set-riot-cookie.sh
#   scripts/set-riot-cookie.sh --no-verify     # skip the preview run
#   scripts/set-riot-cookie.sh --show          # prompt with input visible (paste feedback)
#
# Where the values come from: log in at the authorize URL in a desktop browser, then
# DevTools -> Application -> Cookies -> https://auth.riotgames.com -> copy `ssid`
# (and `tdid` if present). `ssid` is HttpOnly; it is not on authenticate.riotgames.com.

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$REPO_DIR/.env"
VERIFY=1
SHOW=0
SSID="${RIOT_SSID:-}"
TDID="${RIOT_TDID:-}"

while [ $# -gt 0 ]; do
  case "$1" in
    --no-verify) VERIFY=0 ;;
    --show) SHOW=1 ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *)
      if [ -z "$SSID" ]; then SSID="$1"; elif [ -z "$TDID" ]; then TDID="$1"; fi
      ;;
  esac
  shift
done

if [ ! -f "$ENV_FILE" ]; then
  echo "error: $ENV_FILE not found" >&2
  exit 1
fi

if [ -z "$SSID" ]; then
  if [ ! -t 0 ]; then
    echo "error: no tty for prompts; pass the ssid as an argument or RIOT_SSID=" >&2
    exit 1
  fi
  if [ "$SHOW" -eq 1 ]; then
    read -rp "ssid: " SSID
  else
    read -rsp "ssid: " SSID; echo "  (hidden — paste works, press Enter)" >&2
  fi
  read -rp  "tdid (blank if none): " TDID
fi

# strip surrounding quotes / whitespace that a copy-paste might carry
clean() {
  local v
  v="$(printf '%s' "$1" | tr -d '[:space:]')"
  v="${v%\"}"; v="${v#\"}"; v="${v%\'}"; v="${v#\'}"
  printf '%s' "$v"
}
SSID="$(clean "$SSID")"
TDID="$(clean "$TDID")"

if [ -z "$SSID" ]; then
  echo "error: empty ssid" >&2
  exit 1
fi
if [ "${#SSID}" -lt 20 ]; then
  echo "error: that ssid is only ${#SSID} chars — looks truncated (copy the whole Value cell)" >&2
  exit 1
fi
if printf '%s' "$SSID" | grep -q '[^A-Za-z0-9._~+/=-]'; then
  echo "error: ssid contains unexpected characters (paste the raw cookie value only)" >&2
  exit 1
fi

cp -p "$ENV_FILE" "$ENV_FILE.bak"
chmod 600 "$ENV_FILE.bak"

python3 - "$ENV_FILE" "$SSID" "$TDID" <<'PY'
import pathlib, sys

env_path, ssid, tdid = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
lines = env_path.read_text().splitlines()
seen = {"RIOT_SSID": False, "RIOT_TDID": False}
out = []
for line in lines:
    if line.startswith("RIOT_SSID="):
        line = f"RIOT_SSID={ssid}"
        seen["RIOT_SSID"] = True
    elif line.startswith("RIOT_TDID="):
        line = f"RIOT_TDID={tdid}"
        seen["RIOT_TDID"] = True
    out.append(line)
for key, val in (("RIOT_SSID", ssid), ("RIOT_TDID", tdid)):
    if not seen[key]:
        out.append(f"{key}={val}")
env_path.write_text("\n".join(out) + "\n")
env_path.chmod(0o600)
PY

echo "saved: ssid=${#SSID} chars, tdid=${#TDID} chars -> $ENV_FILE (mode 600, backup .env.bak)"

if [ "$VERIFY" -eq 1 ]; then
  echo "--- verifying with a live fetch ---"
  cd "$REPO_DIR"
  UV="$(command -v uv || true)"
  if [ -z "$UV" ] && [ -x "$HOME/.hermes/bin/uv" ]; then UV="$HOME/.hermes/bin/uv"; fi
  if [ -z "$UV" ]; then
    echo "note: uv not on PATH; cookie saved, skipped the live check" >&2
    echo "      run it yourself: \$HOME/.hermes/bin/uv run valorant-shop preview" >&2
    exit 0
  fi
  if "$UV" run valorant-shop preview; then
    echo "OK: cookie works; the daily cron at 00:05 UTC will post to #valorant-shop"
  else
    rc=$?
    echo "FAILED (exit $rc): cookie rejected or Riot unreachable — see message above" >&2
    exit "$rc"
  fi
fi
