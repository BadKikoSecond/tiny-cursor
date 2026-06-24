"""Telegram rich draft streaming (sendRichMessageDraft / sendRichMessage)."""

from __future__ import annotations

import asyncio
import logging
import time
from html import escape

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InputRichMessage
from telegramify_markdown.rich import richify

logger = logging.getLogger(__name__)


class RichDraftStreamer:
    """Стримит в личку через Bot API 10.1 rich drafts."""

    def __init__(
        self,
        bot: Bot,
        chat_id: int,
        draft_id: int,
        thread_id: int | None = None,
        interval: float = 0.35,
    ) -> None:
        self.bot = bot
        self.chat_id = chat_id
        self.draft_id = draft_id
        self.thread_id = thread_id
        self.interval = interval
        self.thinking: list[str] = []
        self.answer = ""
        self._last_payload: str | None = None
        self._last_emit = 0.0
        self._lock = asyncio.Lock()

    def _build_rich_message(self, *, for_draft: bool) -> InputRichMessage:
        """
        Draft: <tg-thinking> allowed (sendRichMessageDraft only).
        Final: thinking → blockquote, без tg-thinking (иначе RICH_MESSAGE_BLOCK_UNSUPPORTED).
        """
        parts: list[str] = []

        if self.thinking:
            body = escape("\n".join(self.thinking))
            if for_draft:
                parts.append(f"<tg-thinking>{body}</tg-thinking>")
            else:
                parts.append(f"<blockquote>{body.replace(chr(10), '<br>')}</blockquote>")

        if self.answer.strip():
            rich = richify(self.answer)
            if rich.html:
                parts.append(rich.html)
        elif for_draft and not self.thinking:
            parts.append("<tg-thinking>…</tg-thinking>")

        if not parts:
            return InputRichMessage(html="<p>…</p>")

        return InputRichMessage(html="\n".join(parts))

    async def push(
        self,
        *,
        thinking: list[str] | None = None,
        answer: str | None = None,
        force: bool = False,
    ) -> None:
        if thinking is not None:
            self.thinking = thinking
        if answer is not None:
            self.answer = answer

        now = time.monotonic()
        if not force and now - self._last_emit < self.interval:
            return

        rich = self._build_rich_message(for_draft=True)
        key = rich.html or ""
        if key == self._last_payload and not force:
            return

        async with self._lock:
            try:
                await self.bot.send_rich_message_draft(
                    chat_id=self.chat_id,
                    draft_id=self.draft_id,
                    rich_message=rich,
                    message_thread_id=self.thread_id,
                )
            except TelegramBadRequest as e:
                logger.warning("draft rejected: %s", e.message)
                return
            self._last_payload = key
            self._last_emit = time.monotonic()

    async def finalize(self) -> None:
        rich = self._build_rich_message(for_draft=False)
        try:
            await self.bot.send_rich_message(
                chat_id=self.chat_id,
                rich_message=rich,
                message_thread_id=self.thread_id,
            )
        except TelegramBadRequest as e:
            logger.warning("rich final failed (%s), fallback to text", e.message)
            await self._send_plain_final()

    async def _send_plain_final(self) -> None:
        lines: list[str] = []
        if self.thinking:
            lines.extend(f"_{line}_" for line in self.thinking)
            lines.append("")
        lines.append(self.answer.strip() or "…")
        text = "\n".join(lines)[:4096]
        await self.bot.send_message(
            chat_id=self.chat_id,
            text=text,
            message_thread_id=self.thread_id,
        )
