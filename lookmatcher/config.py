"""Settings from config.toml, with config.local.toml on top (same keys, this PC only)."""
import tomllib
from functools import lru_cache
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent


def _merge(base, extra):
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
    return base


@lru_cache(maxsize=1)
def load():
    cfg = tomllib.loads((PROJECT_DIR / "config.toml").read_text(encoding="utf-8"))
    local = PROJECT_DIR / "config.local.toml"
    if local.exists():
        _merge(cfg, tomllib.loads(local.read_text(encoding="utf-8")))
    return cfg


def path(value):
    """A path from the config: absolute as given, otherwise relative to the project folder."""
    p = Path(value)
    return p if p.is_absolute() else PROJECT_DIR / p


def runs_dir():
    d = path(load()["runs"])
    d.mkdir(parents=True, exist_ok=True)
    return d


def models():
    """The image models the agent may use, by name."""
    return {m["name"]: m for m in load()["models"]}
