# tiny-cursor — Telegram бот для Cursor Agent (Python)

Минимальный бот на **Python**: сообщение в Telegram → `agent -p --output-format stream-json --stream-partial-output` → стрим в Telegram через **rich markdown drafts**.

## Python-библиотеки с новыми фичами Telegram

| Библиотека | Bot API | Стриминг drafts | Rich markdown |
|------------|---------|-----------------|---------------|
| **[aiogram](https://docs.aiogram.dev/) 3.29+** | 10.1 | `send_message_draft`, `send_rich_message_draft` | `send_rich_message`, `<tg-thinking>` |
| **[telegramify-markdown](https://pypi.org/project/telegramify-markdown/) 1.2+** | 10.1 | `DraftStream` (обёртка над drafts) | `richify()`, rich markdown |
| **python-telegram-bot 22.6+** | 9.3–10.0 | `send_message_draft` | rich messages в PR/22.x частично |
| **telegraf** (Node) | — | нет готового stream-плагина | — |
| **grammY + @grammyjs/stream** (Node) | 10.1 | `replyWithMarkdownStream` | да |

Этот проект: **aiogram** (бот) + **telegramify-markdown** (конвертация markdown → rich HTML).

## Thinking

- **Telegram**: блок `<tg-thinking>` в `sendRichMessageDraft` — вторичный «Thinking…» UI
- **Cursor CLI**: в `--print` режиме `thinking` events **не отдаются** ([docs](https://cursor.com/docs/cli/reference/output-format))
- Бот показывает tool calls (`read`, `write`, `shell`) внутри `<tg-thinking>`

## Установка

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
agent login
python bot.py
```

## Env

- `TELEGRAM_BOT_TOKEN` — @BotFather
- `WORKSPACES` — опционально, папки для кнопок (`D:\a;D:\b`)
- `CURSOR_WORKSPACE` — опциональный стартовый workspace
- `CURSOR_AGENT_PATH` — если `agent` не в PATH

Owner определяется **автоматически** по первому сообщению. Модель и workspace — `/settings` или кнопки после первого `/start`.

## Команды

- `/start`, `/new`, `/stop`
- Любой текст — запрос к Cursor Agent

Стриминг только в **private chat** (ограничение Telegram).

## Thread mode (Topics)

Bot API 9.3+: в личке с ботом можно включить **Topics** (Telegram → чат с ботом → ⋯ → Topics).

- Сообщение в **General** → бот создаёт **новый топик** (название = начало промпта) и стримит ответ туда
- Сообщение **внутри топика** → продолжение сессии agent для этого топика (`/new` сбрасывает только текущий топик)
