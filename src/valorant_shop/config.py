"""Minimal .env loading with write-back (Riot rotates the ssid cookie on reauth)."""

from __future__ import annotations

import os
from pathlib import Path

ENV_PATH = Path(os.environ.get("VALORANT_SHOP_ENV", Path(__file__).resolve().parents[2] / ".env"))


class EnvError(RuntimeError):
    pass


def _parse(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def load() -> dict[str, str]:
    values = _parse(ENV_PATH)
    keys = (
        "RIOT_SSID",
        "RIOT_TDID",
        "DISCORD_BOT_TOKEN",
        "DISCORD_CHANNEL_ID",
        "DISCORD_CHANNEL_DAILY",
        "DISCORD_CHANNEL_ACCESSORIES",
        "VOICE_CHANNEL_DAILY",
        "VOICE_CHANNEL_ACCESSORIES",
        "WATCH_SKINS",
        "WATCH_MENTION",
    )
    for key in keys:
        if os.environ.get(key):
            values[key] = os.environ[key]
    return values


def get(key: str, required: bool = True) -> str:
    value = load().get(key, "")
    if required and not value:
        raise EnvError(f"{key} is not set in {ENV_PATH}")
    return value


def set_value(key: str, value: str) -> None:
    """Rewrite one key in .env in place, preserving comments and order."""
    lines = ENV_PATH.read_text().splitlines() if ENV_PATH.exists() else []
    replaced = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and stripped.split("=", 1)[0].strip() == key:
            lines[i] = f"{key}={value}"
            replaced = True
            break
    if not replaced:
        lines.append(f"{key}={value}")
    tmp = ENV_PATH.with_suffix(".env.tmp")
    tmp.write_text("\n".join(lines) + "\n")
    os.chmod(tmp, 0o600)
    tmp.replace(ENV_PATH)
