"""Inline keyboards for settings."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from config import BotConfig, default_workspace, workspace_choices
from models import model_label


def settings_text(cfg: BotConfig, models: list[tuple[str, str]]) -> str:
    ws = cfg.workspace or default_workspace()
    m = model_label(cfg.model, models)
    owner = str(cfg.owner_id) if cfg.owner_id else "—"
    return (
        f"Owner: `{owner}`\n"
        f"Model: `{m}`\n"
        f"Workspace: `{ws}`"
    )


def settings_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🤖 Модель", callback_data="pick:model"),
                InlineKeyboardButton(text="📁 Workspace", callback_data="pick:workspace"),
            ],
        ]
    )


def model_keyboard(models: list[tuple[str, str]], page: int = 0, per_page: int = 8) -> InlineKeyboardMarkup:
    items = models[page * per_page : (page + 1) * per_page]
    rows: list[list[InlineKeyboardButton]] = []

    for mid, label in items:
        short = label if len(label) <= 36 else label[:33] + "…"
        key = mid or "__default__"
        rows.append([InlineKeyboardButton(text=short, callback_data=f"set:model:{key}")])

    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"page:model:{page - 1}"))
    if (page + 1) * per_page < len(models):
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"page:model:{page + 1}"))
    if nav:
        rows.append(nav)

    rows.append([InlineKeyboardButton(text="↩️ Назад", callback_data="pick:back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def workspace_keyboard() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="🗂️ Обзор папок", callback_data="wsb:open")],
    ]

    for i, path in enumerate(workspace_choices()):
        name = short_path(path)
        rows.append([InlineKeyboardButton(text=f"⭐ {name}", callback_data=f"set:ws:{i}")])

    rows.append([InlineKeyboardButton(text="✏️ Ввести путь", callback_data="set:ws:custom")])
    rows.append([InlineKeyboardButton(text="↩️ Назад", callback_data="pick:back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def short_path(path: str) -> str:
    name = path.replace("\\", "/")
    if len(name) > 40:
        return "…" + name[-37:]
    return name
