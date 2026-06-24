"""Inline folder browser for workspace selection (local FS on bot machine)."""

from __future__ import annotations

import os
import string
from dataclasses import dataclass, field
from pathlib import Path

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from config import default_workspace

PER_PAGE = 7

_sessions: dict[int, "BrowseSession"] = {}


@dataclass
class BrowseSession:
    current: str
    page: int = 0
    dirs: list[str] = field(default_factory=list)


def _safe_dir(path: str) -> Path:
    p = Path(path).expanduser()
    try:
        p = p.resolve()
    except OSError:
        p = p.absolute()
    if p.is_dir():
        return p
    parent = p.parent
    return parent if parent.is_dir() else Path(default_workspace())


def _list_dirs(path: Path) -> list[Path]:
    try:
        items = [
            x
            for x in path.iterdir()
            if x.is_dir() and not x.name.startswith(".")
        ]
    except (OSError, PermissionError):
        return []
    return sorted(items, key=lambda x: x.name.lower())


def list_drives() -> list[str]:
    if os.name != "nt":
        return [str(Path.home())]
    drives: list[str] = []
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if os.path.isdir(root):
            drives.append(root)
    return drives


def start_session(user_id: int, start_path: str | None = None) -> BrowseSession:
    current = str(_safe_dir(start_path or default_workspace()))
    session = BrowseSession(current=current)
    _refresh_dirs(session)
    _sessions[user_id] = session
    return session


def get_session(user_id: int) -> BrowseSession | None:
    return _sessions.get(user_id)


def _refresh_dirs(session: BrowseSession) -> None:
    session.dirs = [str(p) for p in _list_dirs(Path(session.current))]


def browse_text(session: BrowseSession) -> str:
    total = len(session.dirs)
    pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
    page = min(session.page, pages - 1)
    session.page = page
    path = session.current.replace("\\", "/")
    return (
        f"📂 `{path}`\n\n"
        f"Папок: {total} · стр. {page + 1}/{pages}\n"
        "Нажми 📁 чтобы зайти, ✅ — выбрать текущую."
    )


def browse_keyboard(session: BrowseSession) -> InlineKeyboardMarkup:
    total = len(session.dirs)
    pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
    page = min(session.page, pages - 1)
    session.page = page

    start = page * PER_PAGE
    chunk = session.dirs[start : start + PER_PAGE]

    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="✅ Выбрать эту папку", callback_data="wsb:sel")],
    ]

    for i, path in enumerate(chunk):
        name = Path(path).name or path
        if len(name) > 32:
            name = name[:29] + "…"
        rows.append(
            [InlineKeyboardButton(text=f"📁 {name}", callback_data=f"wsb:i:{start + i}")]
        )

    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"wsb:p:{page - 1}"))
    if page < pages - 1:
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"wsb:p:{page + 1}"))
    if nav:
        rows.append(nav)

    rows.append([InlineKeyboardButton(text="⬆️ Вверх", callback_data="wsb:up")])

    if os.name == "nt":
        rows.append(
            [
                InlineKeyboardButton(text="💾 Диски", callback_data="wsb:drv"),
                InlineKeyboardButton(text="🏠 Д:\\Work", callback_data="wsb:jump:work"),
            ]
        )
    else:
        rows.append([InlineKeyboardButton(text="🏠 Home", callback_data="wsb:jump:home")])

    rows.append([InlineKeyboardButton(text="↩️ Назад", callback_data="pick:back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def drives_keyboard() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for drive in list_drives():
        letter = drive[0]
        row.append(InlineKeyboardButton(text=f"💾 {letter}:", callback_data=f"wsb:d:{letter}"))
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="↩️ К обзору", callback_data="wsb:open")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def enter_dir(session: BrowseSession, index: int) -> bool:
    if index < 0 or index >= len(session.dirs):
        return False
    session.current = session.dirs[index]
    session.page = 0
    _refresh_dirs(session)
    return True


def go_up(session: BrowseSession) -> None:
    parent = Path(session.current).parent
    if str(parent) == session.current:
        return
    session.current = str(parent)
    session.page = 0
    _refresh_dirs(session)


def jump(session: BrowseSession, target: str) -> None:
    if target == "home":
        session.current = str(Path.home())
    elif target == "work":
        work = Path("D:/Work")
        session.current = str(work if work.is_dir() else Path.home())
    else:
        session.current = str(_safe_dir(target))
    session.page = 0
    _refresh_dirs(session)


def jump_drive(session: BrowseSession, letter: str) -> None:
    session.current = f"{letter.upper()}:\\"
    session.page = 0
    _refresh_dirs(session)


def selected_path(session: BrowseSession) -> str:
    return session.current
