#!/bin/bash
# systemd wrapper -> `valorant-shop timers`.
# The repo's .env holds the bot token + channel ids; config.py finds it by
# walking up from the package, and VALORANT_SHOP_ENV pins it explicitly so this
# works regardless of how uv installed the package.
set -u
exec env VALORANT_SHOP_ENV=/home/ubuntu/valorant-shop/.env \
  /home/ubuntu/valorant-shop/.venv/bin/valorant-shop timers
