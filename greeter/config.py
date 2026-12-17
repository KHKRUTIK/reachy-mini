"""Runtime settings, read from the environment (.env)."""
from __future__ import annotations

import os
from pathlib import Path
from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class Settings:
    openai_api_key: str
    realtime_model: str = "gpt-realtime"
    voice: str = "marin"
    compliment_model: str = "gpt-4.1-mini"
    server_port: int = 8765
    daemon_url: str = "http://127.0.0.1:8000"
    event_url: str = "https://luma.com/event/evt-ZLcgMdLTqHF8bK3"
    event_name: str = "OpenAI Dev Day"  # spoken: "MLAI welcomes you to the {event_name}!"
    mode: str = "greeter"  # or "translator", "compliment"


MODES = ("greeter", "translator", "compliment")

_OPTIONAL = {
    "REALTIME_MODEL": ("realtime_model", str),
    "REALTIME_VOICE": ("voice", str),
    "COMPLIMENT_MODEL": ("compliment_model", str),
    "GREETER_PORT": ("server_port", int),
    "DAEMON_URL": ("daemon_url", str),
    "EVENT_URL": ("event_url", str),
    "EVENT_NAME": ("event_name", str),
    "REACHY_MODE": ("mode", lambda v: v.lower()),
}


def load_settings(env: Mapping[str, str]) -> Settings:
    key = (env.get("OPENAI_API_KEY") or "").strip()
    if not key:
        raise ValueError("OPENAI_API_KEY is not set")
    overrides = {
        field: cast(env[name].strip())
        for name, (field, cast) in _OPTIONAL.items()
        if (env.get(name) or "").strip()
    }
    if overrides.get("mode", "greeter") not in MODES:
        raise ValueError(f"REACHY_MODE must be one of {', '.join(MODES)}")
    return Settings(openai_api_key=key, **overrides)


def load_dotenv(path: Path, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Load saved settings consistently in the robot and local Field Desk."""
    env = dict(os.environ if environ is None else environ)
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key.startswith("export "):
                key = key[7:].strip()
            value = value.strip().strip('"').strip("'")
            # A newly saved nonempty key supersedes a stale inherited key.
            if key == "OPENAI_API_KEY" and value:
                env[key] = value
            else:
                env.setdefault(key, value)
    return env
