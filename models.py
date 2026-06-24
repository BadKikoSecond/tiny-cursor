"""Cursor agent models list."""

from __future__ import annotations

import logging
import re

from agent_cli import create_agent_process

logger = logging.getLogger(__name__)

DEFAULT_MODEL_LABEL = "agent (default)"

_cache: list[tuple[str, str]] | None = None


async def fetch_models(*, force: bool = False) -> list[tuple[str, str]]:
    global _cache
    if _cache is not None and not force:
        return _cache

    try:
        proc = await create_agent_process("models")
        stdout, stderr = await proc.communicate()
        text = stdout.decode(errors="replace")
        if proc.returncode != 0:
            err = stderr.decode(errors="replace").strip()
            logger.warning("agent models exit %s: %s", proc.returncode, err)
    except OSError as e:
        logger.error("agent models failed: %s", e)
        _cache = [("", DEFAULT_MODEL_LABEL)]
        return _cache

    models: list[tuple[str, str]] = [("", DEFAULT_MODEL_LABEL)]
    for line in text.splitlines():
        m = re.match(r"^(\S+)\s+-\s+(.+)$", line.strip())
        if m:
            models.append((m.group(1), m.group(2)))

    if len(models) <= 1:
        logger.warning("agent models parsed 0 entries, raw head: %r", text[:300])

    _cache = models
    return _cache


def model_label(model_id: str | None, models: list[tuple[str, str]]) -> str:
    if not model_id:
        return DEFAULT_MODEL_LABEL
    for mid, label in models:
        if mid == model_id:
            return label
    return model_id
