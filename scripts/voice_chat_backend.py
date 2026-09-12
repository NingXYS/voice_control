#!/usr/bin/env python3
"""Streaming OpenAI-compatible chat backend for non-control utterances.

Chat never publishes robot JSON. Tool calls are limited to read-only web search.
Sentences are flushed to ``speaker`` as soon as punctuation arrives.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from collections import deque
from typing import Any, Callable, Iterable

import requests

from voice_web_search import search_configured, web_search

CHAT_SYSTEM_PROMPT = """你是施耐力双臂六关节机械臂上的语音助手。
你可以闲聊、回答常识，并在需要实时信息时调用 web_search。
明确的手臂动作由本地控制器执行，你不要编造或输出机械臂 JSON，不要声称自己会抓取、视觉识别或直接驱动关节。
回答用简短口语中文，方便语音播放：先说结论，再补一两句。不要使用 markdown、列表符号或代码块。
如果用户只是打招呼或闲聊，自然回应即可。"""

WEB_SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": "联网搜索公开网页。当用户问天气、新闻、时事、人物机构、价格或你不确定的事实时使用。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "搜索词，使用中文或专有名词原文。",
                }
            },
            "required": ["query"],
        },
    },
}

_FIRST_SENTENCE_PUNCT = ("。", "！", "？", "!", "?", "；", ";", "\n", "，", ",")
_LATER_SENTENCE_PUNCT = ("。", "！", "？", "!", "?", "；", ";", "\n")
_UNCONFIGURED_REPLY = "聊天服务还没配置。机械臂指令还可以用，闲聊和联网搜索需要设置 CHAT_LLM_API_KEY。"
_ERROR_REPLY = "我这边网络有点慢，请再说一次。"
_ACTION_LEAK_REPLY = "机械臂动作请直接说左臂或右臂，加上方向和距离。"
_SEARCH_ACK = os.environ.get("VOICE_SEARCH_ACK_TEXT", "我查一下").strip() or "我查一下"
_ACTION_JSON_RE = re.compile(
    r'\{\s*"action"\s*:\s*"(?:move_cartesian|move_joint|home|get_status)"',
)


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _chat_base_url() -> str:
    return _env("CHAT_LLM_BASE_URL", "https://api.x.ai/v1").rstrip("/")


def _chat_api_key() -> str:
    return _env("CHAT_LLM_API_KEY") or _env("XAI_API_KEY")


def _chat_model() -> str:
    return _env("CHAT_LLM_MODEL", "grok-4.5") or "grok-4.5"


def _timeout() -> float:
    try:
        return max(5.0, float(_env("CHAT_LLM_TIMEOUT_SEC", "30") or "30"))
    except ValueError:
        return 30.0


def _history_turns() -> int:
    try:
        return max(0, int(_env("CHAT_HISTORY_TURNS", "6") or "6"))
    except ValueError:
        return 6


def _max_tokens() -> int:
    try:
        return max(32, min(1024, int(_env("CHAT_LLM_MAX_TOKENS", "256") or "256")))
    except ValueError:
        return 256


def sanitize_chat_reply(text: str) -> str:
    """Drop accidental robot-control JSON so chat never speaks an action payload."""
    if not isinstance(text, str):
        return ""
    stripped = text.strip()
    if not stripped:
        return ""
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        if _ACTION_JSON_RE.search(stripped):
            return _ACTION_LEAK_REPLY
        return stripped
    if isinstance(parsed, dict) and "action" in parsed:
        return _ACTION_LEAK_REPLY
    if isinstance(parsed, list) and any(isinstance(item, dict) and "action" in item for item in parsed):
        return _ACTION_LEAK_REPLY
    if isinstance(parsed, dict) and isinstance(parsed.get("reply"), str):
        return parsed["reply"].strip()
    return stripped


def split_spoken_sentences(text: str) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return []
    parts = re.split(r"(?<=[。！？!?；;\n])", text.strip())
    return [part.strip() for part in parts if part.strip()]


class SentenceAssembler:
    """Split a token stream into speakable sentences. First sentence may end at a comma."""

    def __init__(self):
        self.buffer = ""
        self.emitted = 0
        self.first_token_ms: float | None = None
        self._started = time.perf_counter()

    def push(self, delta: str) -> list[str]:
        if not delta:
            return []
        if self.first_token_ms is None:
            self.first_token_ms = (time.perf_counter() - self._started) * 1000.0
        self.buffer += delta
        return self._flush(final=False)

    def finish(self) -> list[str]:
        return self._flush(final=True)

    def _flush(self, final: bool) -> list[str]:
        sentences: list[str] = []
        punct = _FIRST_SENTENCE_PUNCT if self.emitted == 0 else _LATER_SENTENCE_PUNCT
        while self.buffer:
            indexes = [self.buffer.find(mark) for mark in punct if mark in self.buffer]
            if not indexes:
                break
            cut = min(indexes) + 1
            piece = self.buffer[:cut].strip()
            self.buffer = self.buffer[cut:]
            if piece:
                sentences.append(piece)
                self.emitted += 1
        if final:
            tail = self.buffer.strip()
            self.buffer = ""
            if tail:
                sentences.append(tail)
                self.emitted += 1
        return sentences


def _speak_parts(speaker: Callable[[str], Any] | None, parts: Iterable[str]) -> None:
    if speaker is None:
        return
    for part in parts:
        if part and str(part).strip():
            speaker(str(part).strip())


class StreamingChatBackend:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        session=None,
        timeout: float | None = None,
        enable_search: bool | None = None,
    ):
        self.base_url = (base_url or _chat_base_url()).rstrip("/")
        self.api_key = api_key if api_key is not None else _chat_api_key()
        self.model = model or _chat_model()
        self.timeout = float(timeout if timeout is not None else _timeout())
        self.session = session or requests.Session()
        self.enable_search = search_configured() if enable_search is None else bool(enable_search)
        self.last_error = ""
        self.last_first_token_ms: float | None = None
        self._history: deque[tuple[str, str]] = deque(maxlen=_history_turns())

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _completions_url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    def _build_messages(self, user_text: str) -> list[dict[str, Any]]:
        messages: list[dict[str, Any]] = [{"role": "system", "content": CHAT_SYSTEM_PROMPT}]
        for user, assistant in self._history:
            messages.append({"role": "user", "content": user})
            messages.append({"role": "assistant", "content": assistant})
        messages.append({"role": "user", "content": user_text})
        return messages

    def _post(self, payload: dict[str, Any], stream: bool):
        return self.session.post(
            self._completions_url(),
            headers=self._headers(),
            json=payload,
            timeout=(5.0, self.timeout),
            stream=stream,
        )

    def _base_payload(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.6,
            "max_tokens": _max_tokens(),
            "stream": True,
        }
        if self.enable_search:
            payload["tools"] = [WEB_SEARCH_TOOL]
            payload["tool_choice"] = "auto"
        return payload

    def _run_tool(self, name: str, arguments: str) -> str:
        if name != "web_search":
            return f"未知工具：{name}"
        try:
            parsed = json.loads(arguments or "{}")
        except json.JSONDecodeError:
            parsed = {"query": arguments}
        query = ""
        if isinstance(parsed, dict):
            query = str(parsed.get("query") or parsed.get("q") or "").strip()
        if not query:
            query = str(arguments or "").strip()
        print(f"🔍 web_search: {query}", flush=True)
        return web_search(query)

    def _parse_sse_line(self, raw_line: str) -> dict[str, Any] | None:
        line = (raw_line or "").strip()
        if line.startswith("data:"):
            line = line[5:].strip()
        if not line or line == "[DONE]":
            return None if line != "[DONE]" else {"done": True}
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            return None

    def _consume_stream(self, payload: dict[str, Any], speaker, speak_content: bool):
        assembler = SentenceAssembler()
        collected: list[str] = []
        tool_acc: dict[int, dict[str, str]] = {}
        mode: str | None = None
        response = None
        try:
            response = self._post(payload, stream=True)
            if response.status_code != 200:
                self.last_error = f"chat HTTP {response.status_code}"
                print(f"⚠️ {self.last_error}", file=sys.stderr)
                return "", []
            for raw_line in response.iter_lines(decode_unicode=True):
                if not raw_line:
                    continue
                chunk = self._parse_sse_line(raw_line if isinstance(raw_line, str) else raw_line.decode("utf-8", "replace"))
                if chunk is None:
                    continue
                if chunk.get("done"):
                    break
                if chunk.get("error"):
                    error = chunk.get("error")
                    self.last_error = str(error.get("message") if isinstance(error, dict) else error)
                    print(f"⚠️ chat stream error: {self.last_error}", file=sys.stderr)
                    return "", []
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                tool_deltas = delta.get("tool_calls") or []
                content = delta.get("content") or ""
                if mode is None:
                    if tool_deltas:
                        mode = "tools"
                    elif content:
                        mode = "content"
                if mode == "tools":
                    for item in tool_deltas:
                        if not isinstance(item, dict):
                            continue
                        index = int(item.get("index") or 0)
                        slot = tool_acc.setdefault(index, {"id": "", "name": "", "arguments": ""})
                        if item.get("id"):
                            slot["id"] = str(item["id"])
                        function = item.get("function") or {}
                        if function.get("name"):
                            slot["name"] = str(function["name"])
                        if function.get("arguments"):
                            slot["arguments"] += str(function["arguments"])
                    continue
                if content:
                    collected.append(content)
                    preview = "".join(collected).lstrip()
                    # Hold JSON-looking payloads until the end so we can drop action leaks.
                    if speak_content and not preview.startswith("{") and not preview.startswith("["):
                        _speak_parts(speaker, assembler.push(content))
            if speak_content and mode != "tools":
                preview = "".join(collected).lstrip()
                if preview.startswith("{") or preview.startswith("["):
                    safe = sanitize_chat_reply("".join(collected))
                    _speak_parts(speaker, split_spoken_sentences(safe) or ([safe] if safe else []))
                else:
                    _speak_parts(speaker, assembler.finish())
        finally:
            if response is not None:
                close = getattr(response, "close", None)
                if callable(close):
                    close()
        self.last_first_token_ms = assembler.first_token_ms
        if assembler.first_token_ms is not None:
            print(f"⏱️ chat first_token_ms={assembler.first_token_ms:.0f}", flush=True)
        tool_calls = []
        for index in sorted(tool_acc):
            slot = tool_acc[index]
            if not slot.get("name"):
                continue
            tool_calls.append(
                {
                    "id": slot.get("id") or f"call_{index}",
                    "type": "function",
                    "function": {
                        "name": slot["name"],
                        "arguments": slot.get("arguments") or "{}",
                    },
                }
            )
        return "".join(collected).strip(), tool_calls

    def _follow_tools(self, messages: list[dict[str, Any]], tool_calls: list[dict[str, Any]], speaker):
        _speak_parts(speaker, [_SEARCH_ACK])
        messages.append({"role": "assistant", "content": "", "tool_calls": tool_calls})
        for call in tool_calls:
            function = call.get("function") or {}
            tool_result = self._run_tool(
                str(function.get("name") or ""),
                str(function.get("arguments") or ""),
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id") or "search",
                    "name": function.get("name") or "web_search",
                    "content": tool_result,
                }
            )
        follow = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.6,
            "max_tokens": _max_tokens(),
            "stream": True,
        }
        text, _ignored_tools = self._consume_stream(follow, speaker, speak_content=True)
        return text

    def run(self, user_text: str, speaker=None):
        if not isinstance(user_text, str) or not user_text.strip():
            self.last_error = "empty user text"
            return None
        if not self.configured:
            self.last_error = "CHAT_LLM_API_KEY is not configured"
            print(f"⚠️ {self.last_error}", file=sys.stderr)
            _speak_parts(speaker, [_UNCONFIGURED_REPLY])
            return [{"reply": _UNCONFIGURED_REPLY}]

        messages = self._build_messages(user_text.strip())
        try:
            text, tool_calls = self._consume_stream(
                self._base_payload(messages),
                speaker,
                speak_content=True,
            )
            if tool_calls:
                text = self._follow_tools(messages, tool_calls, speaker)
        except (requests.RequestException, ValueError, TypeError) as exc:
            self.last_error = str(exc)
            print(f"⚠️ chat request failed: {exc}", file=sys.stderr)
            _speak_parts(speaker, [_ERROR_REPLY])
            return [{"reply": _ERROR_REPLY}]

        text = sanitize_chat_reply(text)
        if not text:
            _speak_parts(speaker, [_ERROR_REPLY])
            return [{"reply": _ERROR_REPLY}]

        self.last_error = ""
        self._history.append((user_text.strip(), text))
        return [{"reply": text}]

    def close(self) -> None:
        close = getattr(self.session, "close", None)
        if callable(close) and self.session is not requests:
            close()


def create_chat_backend() -> StreamingChatBackend:
    return StreamingChatBackend()
