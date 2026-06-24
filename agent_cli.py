"""Resolve and spawn Cursor Agent CLI (Windows-safe)."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

_VERSION_DIR_RE = re.compile(
    r"^\d{4}\.\d{1,2}\.\d{1,2}(?:-\d{1,2}-\d{1,2}-\d{1,2})?-[a-f0-9]+$"
)


def _parse_version_key(name: str) -> tuple[int, ...]:
    date_part = name.split("-")[0]
    parts = date_part.split(".")
    if len(parts) != 3:
        return (0, 0, 0)
    return tuple(int(p) for p in parts)


def find_node_script() -> tuple[str, str] | None:
    """Latest cursor-agent: (node.exe, index.js)."""
    custom_node = os.getenv("CURSOR_AGENT_NODE")
    custom_script = os.getenv("CURSOR_AGENT_SCRIPT")
    if custom_node and custom_script:
        if Path(custom_node).is_file() and Path(custom_script).is_file():
            return custom_node, custom_script

    base = Path(os.environ.get("LOCALAPPDATA", "")) / "cursor-agent" / "versions"
    if not base.is_dir():
        return None

    versions = [
        d
        for d in base.iterdir()
        if d.is_dir() and _VERSION_DIR_RE.match(d.name)
    ]
    versions.sort(key=lambda d: _parse_version_key(d.name), reverse=True)

    for ver in versions:
        node = ver / "node.exe"
        script = ver / "index.js"
        if node.is_file() and script.is_file():
            return str(node), str(script)

    return None


def build_agent_argv(*args: str) -> tuple[list[str], bool]:
    """
    Returns (argv, use_shell).
    Prefer node.exe + index.js — works with asyncio.create_subprocess_exec on Windows.
    """
    pair = find_node_script()
    if pair:
        node, script = pair
        return [node, script, *args], False

    custom = os.getenv("CURSOR_AGENT_PATH")
    exe = custom or shutil.which("agent") or "agent"
    argv = [exe, *args]

    if sys.platform == "win32":
        suffix = Path(exe).suffix.lower()
        if suffix in {".cmd", ".bat", ".ps1"} or not Path(exe).is_file():
            return argv, True

    return argv, False


async def create_agent_process(
    *args: str,
    cwd: str | None = None,
    env: dict[str, str] | None = None,
) -> asyncio.subprocess.Process:
    argv, use_shell = build_agent_argv(*args)

    kwargs: dict = {
        "stdout": asyncio.subprocess.PIPE,
        "stderr": asyncio.subprocess.PIPE,
        "cwd": cwd,
        "env": env or os.environ.copy(),
    }

    if use_shell:
        cmd = subprocess.list2cmdline(argv)
        logger.debug("agent shell: %s", cmd)
        return await asyncio.create_subprocess_shell(cmd, **kwargs)

    logger.debug("agent exec: %s", argv[:3])
    return await asyncio.create_subprocess_exec(*argv, **kwargs)


def agent_diagnostics() -> str:
    pair = find_node_script()
    if pair:
        return f"node: {pair[0]}"
    exe = os.getenv("CURSOR_AGENT_PATH") or shutil.which("agent") or "(not found)"
    return f"fallback: {exe}"
