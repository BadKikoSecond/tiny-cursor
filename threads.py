"""Telegram private-chat forum topics (Bot API 9.3+)."""

from __future__ import annotations

import re
from datetime import datetime

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

topics_supported = False


def session_key(chat_id: int, thread_id: int | None) -> str:
    return f"{chat_id}:{thread_id or 0}"


def draft_id_for(chat_id: int, thread_id: int | None) -> int:
    base = abs(chat_id) * 10_000 + (thread_id or 0)
    return base if base != 0 else 1


def topic_name_from_prompt(text: str) -> str:
    line = re.sub(r"\s+", " ", text.strip())
    if not line:
        return datetime.now().strftime("%d.%m %H:%M")
    if len(line) > 128:
        return line[:125] + "..."
    return line


async def ensure_thread(
    bot: Bot,
    chat_id: int,
    prompt: str,
    thread_id: int | None,
) -> int | None:
    """
    General chat → create new topic.
    Already in topic → keep thread_id.
    Topics disabled → None.
    """
    if not topics_supported:
        return thread_id

    if thread_id is not None:
        return thread_id

    try:
        topic = await bot.create_forum_topic(
            chat_id=chat_id,
            name=topic_name_from_prompt(prompt),
        )
        return topic.message_thread_id
    except TelegramAPIError as e:
        raise RuntimeError(
            "Не удалось создать топик. Включи Topics в настройках чата с ботом "
            "(Telegram → чат с ботом → ⋯ → Topics)."
        ) from e


async def detect_topics_support(bot: Bot) -> bool:
    me = await bot.get_me()
    return bool(me.has_topics_enabled)
