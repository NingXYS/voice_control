#!/usr/bin/env python3
"""Read-only web search tool for the chat path.

Providers match the Xiaozhi server plugin set: Tavily or Metaso.
This module never executes robot commands or shell.
"""
from __future__ import annotations

import json
import os
from typing import Any

import requests

_DEFAULT_TIMEOUT = 12.0
_MAX_RESULTS = 5
_MAX_SNIPPET_CHARS = 400


class SearchNotConfiguredError(RuntimeError):
    pass


def search_provider() -> str:
    return os.environ.get("WEB_SEARCH_PROVIDER", "tavily").strip().lower() or "tavily"


def search_configured() -> bool:
    provider = search_provider()
    if provider == "metaso":
        return bool(os.environ.get("METASO_API_KEY", "").strip())
    return bool(os.environ.get("TAVILY_API_KEY", "").strip())


def _trim(text: Any, limit: int = _MAX_SNIPPET_CHARS) -> str:
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return value
    return value[: limit - 1] + "…"


def _format_results(items: list[dict[str, str]]) -> str:
    if not items:
        return "没有找到可用的公开资料。"
    lines = []
    for index, item in enumerate(items, start=1):
        title = item.get("title") or "未命名"
        snippet = item.get("snippet") or ""
        url = item.get("url") or ""
        line = f"{index}. {title}：{snippet}"
        if url:
            line += f" 来源：{url}"
        lines.append(line)
    return "\n".join(lines)


def _search_tavily(query: str, timeout: float) -> list[dict[str, str]]:
    api_key = os.environ.get("TAVILY_API_KEY", "").strip()
    if not api_key:
        raise SearchNotConfiguredError("TAVILY_API_KEY is not configured")
    response = requests.post(
        "https://api.tavily.com/search",
        json={
            "api_key": api_key,
            "query": query,
            "max_results": _MAX_RESULTS,
            "search_depth": "basic",
            "include_answer": True,
        },
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    items: list[dict[str, str]] = []
    answer = payload.get("answer")
    if isinstance(answer, str) and answer.strip():
        items.append({"title": "摘要", "snippet": _trim(answer, 600), "url": ""})
    for row in payload.get("results") or []:
        if not isinstance(row, dict):
            continue
        items.append(
            {
                "title": _trim(row.get("title") or "", 80),
                "snippet": _trim(row.get("content") or row.get("snippet") or ""),
                "url": str(row.get("url") or ""),
            }
        )
        if len(items) >= _MAX_RESULTS + 1:
            break
    return items


def _search_metaso(query: str, timeout: float) -> list[dict[str, str]]:
    api_key = os.environ.get("METASO_API_KEY", "").strip()
    if not api_key:
        raise SearchNotConfiguredError("METASO_API_KEY is not configured")
    response = requests.post(
        "https://metaso.cn/api/v1/search",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        json={
            "q": query,
            "scope": "webpage",
            "includeSummary": True,
            "size": _MAX_RESULTS,
        },
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    items: list[dict[str, str]] = []
    summary = payload.get("summary") or payload.get("answer")
    if isinstance(summary, str) and summary.strip():
        items.append({"title": "摘要", "snippet": _trim(summary, 600), "url": ""})
    webpages = payload.get("webpages") or payload.get("data") or payload.get("results") or []
    if isinstance(webpages, dict):
        webpages = webpages.get("list") or webpages.get("results") or []
    for row in webpages:
        if not isinstance(row, dict):
            continue
        items.append(
            {
                "title": _trim(row.get("title") or row.get("name") or "", 80),
                "snippet": _trim(row.get("snippet") or row.get("summary") or row.get("content") or ""),
                "url": str(row.get("url") or row.get("link") or ""),
            }
        )
        if len(items) >= _MAX_RESULTS + 1:
            break
    return items


def web_search(query: str, timeout: float | None = None) -> str:
    """Return a short, speakable summary. Never raises to the LLM loop."""
    cleaned = " ".join(str(query or "").split())
    if not cleaned:
        return "搜索词为空。"
    if len(cleaned) > 200:
        cleaned = cleaned[:200]
    timeout = float(timeout if timeout is not None else os.environ.get("WEB_SEARCH_TIMEOUT_SEC", _DEFAULT_TIMEOUT))
    provider = search_provider()
    try:
        if provider == "metaso":
            items = _search_metaso(cleaned, timeout)
        else:
            items = _search_tavily(cleaned, timeout)
        return _format_results(items)
    except SearchNotConfiguredError:
        return "联网搜索还没配置，只能根据已有知识回答。"
    except (requests.RequestException, ValueError, TypeError, json.JSONDecodeError):
        return "搜索服务暂时不可用，请稍后再问。"
