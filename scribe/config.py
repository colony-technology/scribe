"""Private local configuration loader for scribe (~/.config/scribe/config.json)."""
import json
import os
from pathlib import Path


def config_dir() -> Path:
    return Path(os.environ.get("SCRIBE_CONFIG_DIR", str(Path.home() / ".config/scribe")))


def load_local_config() -> dict:
    p = config_dir() / "config.json"
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_setting(env_key: str, cfg_key: str, default=None):
    v = os.environ.get(env_key, "").strip()
    if v:
        return v
    cfg = load_local_config()
    cv = cfg.get(cfg_key)
    if cv is not None and str(cv).strip() != "":
        return cv
    return default
