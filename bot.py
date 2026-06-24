"""Telegram бот → Cursor Agent CLI со стримингом rich markdown."""

from __future__ import annotations

import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message
from dotenv import load_dotenv

from agent_cli import agent_diagnostics
from config import BotConfig, default_workspace, load_config, save_config, workspace_choices
from cursor_agent import stream_cursor_agent
from folder_picker import (
    browse_keyboard,
    browse_text,
    drives_keyboard,
    enter_dir,
    get_session,
    go_up,
    jump,
    jump_drive,
    selected_path,
    start_session,
)
from keyboards import model_keyboard, settings_keyboard, settings_text, workspace_keyboard
from models import fetch_models
from streamer import RichDraftStreamer
from threads import (
    detect_topics_support,
    draft_id_for,
    ensure_thread,
    session_key,
    topics_supported,
)

load_dotenv()
logging.basicConfig(level=logging.INFO)

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]

bot = Bot(token=TOKEN)
dp = Dispatcher()

sessions: dict[str, str] = {}
active: dict[str, asyncio.Task] = {}
pending_workspace: set[int] = set()
models_cache: list[tuple[str, str]] = []


def is_owner(message: Message) -> bool:
    cfg = load_config()
    return (
        message.from_user is not None
        and cfg.owner_id is not None
        and message.from_user.id == cfg.owner_id
    )


async def register_owner_if_needed(message: Message) -> tuple[BotConfig, bool]:
    cfg = load_config()
    if cfg.owner_id is not None:
        return cfg, False

    if not message.from_user:
        return cfg, False

    cfg.owner_id = message.from_user.id
    if not cfg.workspace:
        cfg.workspace = default_workspace()
    save_config(cfg)
    return cfg, True


def _thread_hint() -> str:
    if topics_supported:
        return "\n\n📂 **Thread mode**: сообщение в General → новый топик, ответ внутри него."
    return "\n\n💡 Включи **Topics** в настройках чата с ботом для thread mode."


@dp.message(CommandStart())
async def cmd_start(message: Message) -> None:
    cfg, fresh = await register_owner_if_needed(message)
    if cfg.owner_id is None or not is_owner(message):
        if cfg.owner_id is not None:
            await message.answer("Бот уже занят другим owner.")
        return

    text = (
        "Cursor Agent бот.\n\n"
        "Пиши текст — запускаю agent.\n"
        "/settings — модель и workspace\n"
        "/new — новая сессия (в текущем топике)\n"
        "/stop — отмена"
        + _thread_hint()
    )
    if fresh:
        text = f"Ты owner (id `{cfg.owner_id}`) — привязано по первому сообщению.\n\n" + text

    await message.answer(text, parse_mode="Markdown", reply_markup=settings_keyboard())


@dp.message(Command("settings"))
async def cmd_settings(message: Message) -> None:
    cfg, fresh = await register_owner_if_needed(message)
    if not is_owner(message):
        await message.answer("Бот уже занят другим owner." if cfg.owner_id else "Ошибка.")
        return

    header = f"Ты owner (id `{cfg.owner_id}`).\n\n" if fresh else ""
    await message.answer(
        header + settings_text(cfg, models_cache),
        parse_mode="Markdown",
        reply_markup=settings_keyboard(),
    )


@dp.message(Command("new"))
async def cmd_new(message: Message) -> None:
    if not is_owner(message):
        return
    key = session_key(message.chat.id, message.message_thread_id)
    sessions.pop(key, None)
    where = "в этом топике" if message.message_thread_id else "для чата"
    await message.answer(
        f"Новая сессия cursor agent {where}.",
        message_thread_id=message.message_thread_id,
    )


@dp.message(Command("stop"))
async def cmd_stop(message: Message) -> None:
    if not is_owner(message):
        return
    key = session_key(message.chat.id, message.message_thread_id)
    task = active.pop(key, None)
    if task:
        task.cancel()
        await message.answer("Отменено.", message_thread_id=message.message_thread_id)
    else:
        await message.answer(
            "Ничего не выполняется.",
            message_thread_id=message.message_thread_id,
        )


@dp.callback_query(F.data == "pick:back")
async def cb_back(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return
    cfg = load_config()
    await call.message.edit_text(
        settings_text(cfg, models_cache),
        parse_mode="Markdown",
        reply_markup=settings_keyboard(),
    )
    await call.answer()


@dp.callback_query(F.data == "pick:model")
async def cb_pick_model(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return

    global models_cache
    if len(models_cache) <= 1:
        models_cache = await fetch_models(force=True)

    await call.message.edit_text(
        f"Выбери модель ({len(models_cache) - 1} доступно):",
        reply_markup=model_keyboard(models_cache),
    )
    await call.answer()


@dp.callback_query(F.data.startswith("page:model:"))
async def cb_model_page(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return
    page = int(call.data.split(":")[-1])
    await call.message.edit_reply_markup(reply_markup=model_keyboard(models_cache, page=page))
    await call.answer()


@dp.callback_query(F.data.startswith("set:model:"))
async def cb_set_model(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return

    key = call.data.removeprefix("set:model:")
    cfg = load_config()
    cfg.model = None if key == "__default__" else key
    save_config(cfg)

    await call.message.edit_text(
        settings_text(cfg, models_cache),
        parse_mode="Markdown",
        reply_markup=settings_keyboard(),
    )
    await call.answer("Модель сохранена")


@dp.callback_query(F.data == "pick:workspace")
async def cb_pick_workspace(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return
    await call.message.edit_text(
        "Workspace — выбери папку проекта:",
        reply_markup=workspace_keyboard(),
    )
    await call.answer()


async def _show_browse(call: CallbackQuery) -> None:
    session = start_session(call.from_user.id)
    await call.message.edit_text(
        browse_text(session),
        parse_mode="Markdown",
        reply_markup=browse_keyboard(session),
    )


@dp.callback_query(F.data == "wsb:open")
async def cb_browse_open(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return
    await _show_browse(call)
    await call.answer()


@dp.callback_query(F.data == "wsb:up")
async def cb_browse_up(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return
    session = get_session(call.from_user.id)
    if not session:
        await _show_browse(call)
        await call.answer()
        return
    go_up(session)
    await call.message.edit_text(
        browse_text(session),
        parse_mode="Markdown",
        reply_markup=browse_keyboard(session),
    )
    await call.answer()


@dp.callback_query(F.data == "wsb:sel")
async def cb_browse_select(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return
    session = get_session(call.from_user.id)
    if not session:
        await call.answer("Сессия истекла", show_alert=True)
        return

    cfg = load_config()
    cfg.workspace = selected_path(session)
    save_config(cfg)

    await call.message.edit_text(
        settings_text(cfg, models_cache),
        parse_mode="Markdown",
        reply_markup=settings_keyboard(),
    )
    await call.answer("Workspace сохранён")


@dp.callback_query(F.data.startswith("wsb:i:"))
async def cb_browse_enter(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return
    session = get_session(call.from_user.id)
    if not session:
        await _show_browse(call)
        await call.answer()
        return

    index = int(call.data.split(":")[-1])
    if not enter_dir(session, index):
        await call.answer("Папка недоступна", show_alert=True)
        return

    await call.message.edit_text(
        browse_text(session),
        parse_mode="Markdown",
        reply_markup=browse_keyboard(session),
    )
    await call.answer()


@dp.callback_query(F.data.startswith("wsb:p:"))
async def cb_browse_page(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return
    session = get_session(call.from_user.id)
    if not session:
        await _show_browse(call)
        await call.answer()
        return

    session.page = int(call.data.split(":")[-1])
    await call.message.edit_text(
        browse_text(session),
        parse_mode="Markdown",
        reply_markup=browse_keyboard(session),
    )
    await call.answer()


@dp.callback_query(F.data == "wsb:drv")
async def cb_browse_drives(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return
    await call.message.edit_text("Выбери диск:", reply_markup=drives_keyboard())
    await call.answer()


@dp.callback_query(F.data.startswith("wsb:d:"))
async def cb_browse_drive(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return
    session = get_session(call.from_user.id) or start_session(call.from_user.id)
    jump_drive(session, call.data.split(":")[-1])
    await call.message.edit_text(
        browse_text(session),
        parse_mode="Markdown",
        reply_markup=browse_keyboard(session),
    )
    await call.answer()


@dp.callback_query(F.data.startswith("wsb:jump:"))
async def cb_browse_jump(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return
    session = get_session(call.from_user.id) or start_session(call.from_user.id)
    jump(session, call.data.split(":")[-1])
    await call.message.edit_text(
        browse_text(session),
        parse_mode="Markdown",
        reply_markup=browse_keyboard(session),
    )
    await call.answer()


@dp.callback_query(F.data.startswith("set:ws:"))
async def cb_set_workspace(call: CallbackQuery) -> None:
    if not call.from_user or load_config().owner_id != call.from_user.id:
        await call.answer("Нет доступа", show_alert=True)
        return

    key = call.data.removeprefix("set:ws:")
    if key == "custom":
        pending_workspace.add(call.from_user.id)
        await call.message.edit_text(
            "Отправь абсолютный путь к папке проекта,\n"
            "например: D:\\Work\\my-project"
        )
        await call.answer()
        return

    idx = int(key)
    choices = workspace_choices()
    if idx >= len(choices):
        await call.answer("Папка не найдена", show_alert=True)
        return

    cfg = load_config()
    cfg.workspace = choices[idx]
    save_config(cfg)

    await call.message.edit_text(
        settings_text(cfg, models_cache),
        parse_mode="Markdown",
        reply_markup=settings_keyboard(),
    )
    await call.answer("Workspace сохранён")


@dp.message(F.forum_topic_created)
async def ignore_topic_created(_message: Message) -> None:
    """Service message после createForumTopic — не обрабатываем."""


@dp.message(F.text)
async def on_text(message: Message) -> None:
    cfg, _fresh = await register_owner_if_needed(message)

    if cfg.owner_id is not None and not is_owner(message):
        await message.answer("Бот уже занят другим owner.")
        return

    if not is_owner(message):
        return

    if message.chat.type != "private":
        await message.answer("Rich draft streaming только в личке с ботом.")
        return

    text = (message.text or "").strip()
    if not text or text.startswith("/"):
        return

    if message.from_user and message.from_user.id in pending_workspace:
        pending_workspace.discard(message.from_user.id)
        path = os.path.abspath(os.path.expanduser(text))
        if not os.path.isdir(path):
            await message.answer(f"Папка не найдена: `{path}`", parse_mode="Markdown")
            return
        cfg = load_config()
        cfg.workspace = path
        save_config(cfg)
        await message.answer(
            settings_text(cfg, models_cache),
            parse_mode="Markdown",
            reply_markup=settings_keyboard(),
        )
        return

    chat_id = message.chat.id
    thread_id = message.message_thread_id

    try:
        thread_id = await ensure_thread(bot, chat_id, text, thread_id)
    except RuntimeError as e:
        await message.answer(str(e))
        return

    key = session_key(chat_id, thread_id)

    prev = active.pop(key, None)
    if prev:
        prev.cancel()

    task = asyncio.create_task(run_agent(chat_id, thread_id, text))
    active[key] = task

    try:
        await task
    except asyncio.CancelledError:
        pass
    except OSError as e:
        logging.exception("agent spawn failed")
        await bot.send_message(
            chat_id=chat_id,
            text=f"Не удалось запустить cursor agent:\n`{e}`",
            parse_mode="Markdown",
            message_thread_id=thread_id,
        )
    except TelegramBadRequest as e:
        logging.exception("telegram error")
        await bot.send_message(
            chat_id=chat_id,
            text=f"Telegram отклонил сообщение:\n`{e.message}`",
            parse_mode="Markdown",
            message_thread_id=thread_id,
        )
    finally:
        active.pop(key, None)


async def run_agent(chat_id: int, thread_id: int | None, prompt: str) -> None:
    cfg = load_config()
    key = session_key(chat_id, thread_id)
    streamer = RichDraftStreamer(
        bot,
        chat_id,
        draft_id=draft_id_for(chat_id, thread_id),
        thread_id=thread_id,
    )
    workspace = cfg.workspace or default_workspace()

    await streamer.push(thinking=[], answer="", force=True)

    async for chunk in stream_cursor_agent(
        prompt=prompt,
        workspace=workspace,
        model=cfg.model,
        session_id=sessions.get(key),
    ):
        if chunk.session_id:
            sessions[key] = chunk.session_id

        await streamer.push(thinking=chunk.thinking, answer=chunk.answer)

        if chunk.error:
            logging.error("cursor agent: %s", chunk.error)

    await streamer.push(thinking=streamer.thinking, answer=streamer.answer, force=True)
    await streamer.finalize()


async def main() -> None:
    global models_cache
    import threads as threads_mod

    threads_mod.topics_supported = await detect_topics_support(bot)
    models_cache = await fetch_models(force=True)
    cfg = load_config()
    logging.info(
        "Agent: %s | Topics: %s | Owner: %s | Model: %s | Workspace: %s | Models: %d",
        agent_diagnostics(),
        threads_mod.topics_supported,
        cfg.owner_id or "(first message)",
        cfg.model or "agent (default)",
        cfg.workspace or default_workspace(),
        max(0, len(models_cache) - 1),
    )
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
