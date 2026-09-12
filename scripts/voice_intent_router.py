#!/usr/bin/env python3
"""Conservative intent router for the online voice pipeline.

Routes are mutually exclusive. Control-like text never goes to the chat LLM,
and chat/search text never goes to Dify's robot-JSON workflow.
"""
from __future__ import annotations

import re

from voice_llm_client import check_local_reply_command, check_simple_action_command
from voice_local_knowledge import normalize_text

ROUTE_LOCAL_REPLY = "local_reply"
ROUTE_LOCAL_ACTION = "local_action"
ROUTE_CHAT = "chat"
ROUTE_DIFY_ACTION = "dify_action"
ROUTE_AMBIENT = "ambient"

_CONTROL_MARKERS = (
    "左臂",
    "右臂",
    "左手",
    "右手",
    "关节",
    "厘米",
    "毫米",
    "回零",
    "归零",
    "零位",
    "回零位",
)
_CONTROL_STATUS_RE = re.compile(r"(?:查询|查看).{0,6}(?:状态|位置)")
_CHAT_HINTS = (
    "天气",
    "新闻",
    "搜索",
    "查一下",
    "查一查",
    "百科",
    "为什么",
    "怎么样",
    "多少钱",
    "股价",
    "是什么",
    "是谁",
    "讲个",
    "讲一个",
    "故事",
    "笑话",
    "聊聊",
    "今天有什么",
    "现在几点",
    "热点",
    "最新",
)
_QUESTION_TAIL_RE = re.compile(r"(?:吗|呢|什么|怎么|为何|为啥)[啊呀吧呢]?$")
_MAX_FREEFORM_CHARS = 20
_FILLERS = frozenset({
    "嗯", "啊", "哦", "呃", "额", "唔", "哈", "呵", "欸", "唉",
    "嗯嗯", "啊啊", "这个", "那个", "然后",
})


def looks_like_control(text: str) -> bool:
    norm = normalize_text(text)
    if not norm:
        return False
    if any(marker in norm for marker in _CONTROL_MARKERS):
        return True
    if _CONTROL_STATUS_RE.search(norm):
        return True
    if re.search(r"(?:\d+|[零〇一二两三四五六七八九十百千]+)(?:厘米|毫米|米|度|弧度)", norm):
        if any(token in norm for token in ("臂", "手", "关节", "向")):
            return True
    return False


def looks_like_chat(text: str) -> bool:
    if looks_like_control(text):
        return False
    norm = normalize_text(text)
    if not norm:
        return False
    if any(hint in norm for hint in _CHAT_HINTS):
        return True
    if _QUESTION_TAIL_RE.search(norm):
        return True
    return False


def is_filler(text: str) -> bool:
    norm = normalize_text(text)
    return bool(norm) and norm in _FILLERS


def is_ambient_noise(text: str) -> bool:
    """Long ASR junk or verbal fillers with neither control nor chat features."""
    if not isinstance(text, str):
        return True
    norm = normalize_text(text)
    if not norm:
        return True
    if is_filler(text):
        return True
    if looks_like_control(text) or looks_like_chat(text):
        return False
    if len(norm) > _MAX_FREEFORM_CHARS:
        return True
    if len(norm) > 12 and re.search(r"(?:吗|呢|吧).{4,}$", norm):
        return True
    return False


def resolve_intent(text: str, tracker=None) -> tuple[str, list | None]:
    """Return (route, payload). Payload is set for local reply/action hits."""
    if not isinstance(text, str) or not text.strip():
        return ROUTE_AMBIENT, None

    if is_filler(text):
        return ROUTE_AMBIENT, None

    local_reply = check_local_reply_command(text, tracker=tracker)
    if local_reply is not None:
        return ROUTE_LOCAL_REPLY, local_reply

    local_action = check_simple_action_command(text, tracker=tracker)
    if local_action is not None:
        return ROUTE_LOCAL_ACTION, local_action

    if looks_like_control(text):
        return ROUTE_DIFY_ACTION, None

    if is_ambient_noise(text):
        return ROUTE_AMBIENT, None

    if looks_like_chat(text):
        return ROUTE_CHAT, None

    # Unknown short free-form stays on Dify so injected-dialogue tests and
    # underspecified robot phrases keep their previous fallback.
    return ROUTE_DIFY_ACTION, None


def route_intent(text: str, tracker=None) -> str:
    route, _payload = resolve_intent(text, tracker=tracker)
    return route
