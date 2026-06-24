"""Persisted bot settings (owner, model, workspace)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

CONFIG_PATH = Path(__file__).parent / "data" / "config.json"


@dataclass
class BotConfig:
    owner_id: int | None = None
    model: str | None = None  # None → CLI default (auto)
    workspace: str | None = None  # None → cwd при запуске бота


def load_config() -> BotConfig:
    if not CONFIG_PATH.exists():
        default_ws = os.getenv("CURSOR_WORKSPACE")
        return BotConfig(workspace=default_ws or None)

    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return BotConfig(
            owner_id=raw.get("owner_id"),
            model=raw.get("model"),
            workspace=raw.get("workspace"),
        )
    except (json.JSONDecodeError, OSError):
        return BotConfig()


def save_config(cfg: BotConfig) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(
        json.dumps(asdict(cfg), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def default_workspace() -> str:
    cfg = load_config()
    if cfg.workspace:
        return cfg.workspace
    env = os.getenv("CURSOR_WORKSPACE")
    if env:
        return env
    return os.getcwd()


def workspace_choices() -> list[str]:
    """Кандидаты для inline-кнопок workspace."""
    seen: set[str] = set()
    result: list[str] = []

    def add(path: str | None) -> None:
        if not path:
            return
        p = Path(path).expanduser().resolve()
        if not p.is_dir():
            return
        key = str(p)
        if key in seen:
            return
        seen.add(key)
        result.append(key)

    cfg = load_config()
    add(cfg.workspace)
    add(os.getenv("CURSOR_WORKSPACE"))
    add(os.getcwd())

    for part in os.getenv("WORKSPACES", "").split(";"):
        add(part.strip())

    return result[:8]
