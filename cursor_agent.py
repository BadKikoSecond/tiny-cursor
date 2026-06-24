"""Cursor Agent CLI → NDJSON stream."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from agent_cli import create_agent_process


@dataclass
class AgentChunk:
    thinking: list[str] = field(default_factory=list)
    answer: str = ""
    session_id: str | None = None
    done: bool = False
    error: str | None = None


async def stream_cursor_agent(
    prompt: str,
    *,
    workspace: str | None = None,
    model: str | None = None,
    session_id: str | None = None,
) -> AsyncIterator[AgentChunk]:
    args = [
        "-p",
        "--trust",
        "--approve-mcps",
        "--output-format",
        "stream-json",
        "--stream-partial-output",
    ]
    if workspace:
        args.extend(["--workspace", workspace])
    if model:
        args.extend(["--model", model])
    if session_id:
        args.extend(["--resume", session_id])
    args.append(prompt)

    proc = await create_agent_process(
        *args,
        cwd=workspace or None,
        env=os.environ.copy(),
    )

    thinking: list[str] = []
    answer = ""
    session: str | None = session_id
    stderr_chunks: list[str] = []

    async def read_stderr() -> None:
        assert proc.stderr is not None
        async for raw in proc.stderr:
            stderr_chunks.append(raw.decode(errors="replace"))

    stderr_task = asyncio.create_task(read_stderr())

    try:
        assert proc.stdout is not None
        while True:
            line = await proc.stdout.readline()
            if not line:
                break

            text = line.decode(errors="replace").strip()
            if not text:
                continue

            try:
                event = json.loads(text)
            except json.JSONDecodeError:
                continue

            if event.get("session_id"):
                session = event["session_id"]

            etype = event.get("type")

            if etype == "thinking":
                t = _extract_thinking(event)
                if t:
                    thinking.append(t)
                    yield AgentChunk(thinking=list(thinking), answer=answer, session_id=session)
                continue

            if etype == "tool_call" and event.get("subtype") == "started":
                line_desc = _describe_tool(event.get("tool_call") or {})
                if line_desc:
                    thinking.append(line_desc)
                    yield AgentChunk(thinking=list(thinking), answer=answer, session_id=session)
                continue

            if etype == "assistant":
                if event.get("timestamp_ms") is None or event.get("model_call_id") is not None:
                    continue
                delta = _text_from_message(event.get("message"))
                if not delta:
                    continue
                answer += delta
                yield AgentChunk(thinking=list(thinking), answer=answer, session_id=session)
                continue

            if etype == "result":
                if event.get("subtype") == "success" and event.get("result") is not None:
                    answer = event["result"]
                yield AgentChunk(
                    thinking=list(thinking),
                    answer=answer,
                    session_id=session,
                    done=True,
                    error=None if event.get("subtype") == "success" else "agent error",
                )
    finally:
        await proc.wait()
        await stderr_task

        if proc.returncode != 0 and not answer:
            err = "".join(stderr_chunks).strip() or f"exit code {proc.returncode}"
            yield AgentChunk(
                thinking=list(thinking),
                answer=answer or "Ошибка cursor agent.",
                session_id=session,
                done=True,
                error=err,
            )


def _text_from_message(message: dict | None) -> str:
    if not message:
        return ""
    parts = []
    for block in message.get("content") or []:
        if block.get("type") == "text" and block.get("text"):
            parts.append(block["text"])
    return "".join(parts)


def _extract_thinking(event: dict) -> str | None:
    text = _text_from_message(event.get("message"))
    return text or None


def _describe_tool(tool_call: dict) -> str | None:
    if read := tool_call.get("readToolCall"):
        path = (read.get("args") or {}).get("path")
        return f"read {path}" if path else "read"
    if write := tool_call.get("writeToolCall"):
        path = (write.get("args") or {}).get("path")
        return f"write {path}" if path else "write"
    if shell := tool_call.get("shellToolCall"):
        cmd = (shell.get("args") or {}).get("command", "")
        cmd = " ".join(cmd.split())[:120]
        return f"shell: {cmd}" if cmd else "shell"
    if fn := tool_call.get("function"):
        return fn.get("name")
    key = next(iter(tool_call), None)
    return key.replace("ToolCall", "") if key else None
