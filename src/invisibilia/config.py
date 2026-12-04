"""Runtime configuration, read from environment variables."""

from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass
from pathlib import Path


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Config:
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 8480
    secret_key: str | None = None
    secure_cookies: bool = False
    scheduler_enabled: bool = True
    tick_seconds: int = 30

    @property
    def db_path(self) -> Path:
        return self.data_dir / "invisibilia.db"

    @property
    def key_path(self) -> Path:
        return self.data_dir / "secret.key"


def load_config(data_dir: str | os.PathLike[str] | None = None) -> Config:
    env = os.environ
    chosen = data_dir or env.get("INVISIBILIA_DATA_DIR") or Path.home() / ".invisibilia"
    return Config(
        data_dir=Path(chosen).expanduser().resolve(),
        host=env.get("INVISIBILIA_HOST", "127.0.0.1"),
        port=int(env.get("INVISIBILIA_PORT", "8480")),
        secret_key=env.get("INVISIBILIA_SECRET_KEY") or None,
        secure_cookies=_bool(env.get("INVISIBILIA_SECURE_COOKIES")),
        scheduler_enabled=_bool(env.get("INVISIBILIA_SCHEDULER"), True),
        tick_seconds=max(5, int(env.get("INVISIBILIA_TICK_SECONDS", "30"))),
    )


def prepare_data_dir(config: Config) -> None:
    """Create the data directory, private to the current user."""
    config.data_dir.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):  # e.g. a mounted volume we do not own
        config.data_dir.chmod(0o700)
