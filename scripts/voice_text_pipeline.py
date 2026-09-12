#!/usr/bin/env python3
import os as _os

from voice_command_validation import validate_command_batch
from voice_dialogue_backend import run_dialogue
from voice_intent_router import (
    ROUTE_AMBIENT,
    ROUTE_CHAT,
    ROUTE_DIFY_ACTION,
    ROUTE_LOCAL_ACTION,
    ROUTE_LOCAL_REPLY,
    is_ambient_noise,
    resolve_intent,
)
from voice_llm_client import check_local_reply_command  # re-exported for tests
from voice_local_knowledge import repair_asr_text


# Short default keeps TTS generate time down on weak devices; override if needed.
ACTION_EXECUTION_REPLY = _os.environ.get(
    "VOICE_ACTION_ACK_TEXT",
    "好的，正在执行",
).strip() or "好的，正在执行"
ACKNOWLEDGED_ACTIONS = {"move_cartesian", "move_joint", "home"}
_AMBIENT_REJECT_REPLY = "刚才没有听清有效指令，请靠近麦克风后简短再说一次。"


def _run_dialogue(dialogue, text):
    if dialogue is None:
        return run_dialogue(text)
    if callable(dialogue):
        return dialogue(text)
    return dialogue.run(text)


def _execute(executor, command) -> bool:
    if executor is None:
        return False
    result = executor(command) if callable(executor) else executor.execute(command)
    return result is not False


def is_plausible_utterance(text: str) -> bool:
    """过滤明显像环境人声/长段闲聊的 ASR 结果。聊天/搜索问句由路由放行。"""
    return not is_ambient_noise(text)


def _dispatch_commands(checked, executor, speaker):
    actions = [command for command in checked if "reply" not in command]
    has_acknowledged_action = any(
        command.get("action") in ACKNOWLEDGED_ACTIONS for command in actions
    )

    if actions and executor is None:
        print("ℹ️ 已解析有效机械臂指令；机器人执行未启用，仅显示不执行", flush=True)
    else:
        for command in actions:
            if not _execute(executor, command):
                return None

    if has_acknowledged_action and speaker is not None:
        speaker(ACTION_EXECUTION_REPLY)

    for command in checked:
        if "reply" in command and speaker is not None:
            speaker(command["reply"])
    return checked


def process_text(
    text,
    executor=None,
    speaker=None,
    dialogue=None,
    runtime=None,
    reply_speaker=None,
    tracker=None,
    chat=None,
):
    if not isinstance(text, str) or not text.strip():
        return None

    # Fold duplicated first syllables from ASR (你有你有 / 左臂左臂 / 左左臂).
    text = repair_asr_text(text)
    if not text:
        return None

    if runtime is not None:
        executor = executor if executor is not None else getattr(runtime, "executor", None)
        dialogue = dialogue if dialogue is not None else getattr(runtime, "dialogue_backend", None)
        chat = chat if chat is not None else getattr(runtime, "chat_backend", None)
        speaker = reply_speaker or speaker or getattr(runtime, "speak", None)
    else:
        speaker = reply_speaker or speaker

    route, payload = resolve_intent(text, tracker=tracker)
    if tracker is not None:
        tracker.set_meta("route", route)
        tracker.set_meta("dify_used", False)
        tracker.set_meta("local_action_parser_hit", route == ROUTE_LOCAL_ACTION)

    if route == ROUTE_LOCAL_REPLY:
        checked = validate_command_batch(payload)
        if checked is None:
            return None
        print("⚡ 本地知识库命中，跳过 Dify")
        return _dispatch_commands(checked, executor=None, speaker=speaker)

    if route == ROUTE_LOCAL_ACTION:
        checked = validate_command_batch(payload)
        if checked is None:
            return None
        print("⚡ 本地动作解析命中，跳过 Dify")
        if tracker is not None:
            tracker.set_meta("local_action_parser_hit", True)
        return _dispatch_commands(checked, executor, speaker)

    if route == ROUTE_AMBIENT:
        print("⚠️ 识别结果过长且无控制特征，疑似环境人声，已忽略", flush=True)
        reject = [{"reply": _AMBIENT_REJECT_REPLY}]
        if speaker is not None:
            speaker(_AMBIENT_REJECT_REPLY)
        return reject

    if route == ROUTE_CHAT:
        chat_backend = chat
        if chat_backend is None:
            try:
                from voice_chat_backend import StreamingChatBackend
                chat_backend = StreamingChatBackend()
            except Exception as exc:
                print(f"⚠️ chat backend unavailable: {exc}", flush=True)
                return None
        print("💬 闲聊/搜索路径，跳过 Dify")
        if tracker is not None:
            tracker.set_meta("chat_used", True)
        try:
            result = chat_backend.run(text, speaker)
        except Exception as exc:
            print(f"⚠️ chat path failed: {exc}", flush=True)
            if speaker is not None:
                speaker("我这边网络有点慢，请再说一次。")
            return [{"reply": "我这边网络有点慢，请再说一次。"}]
        if not result:
            if speaker is not None:
                speaker("我这边网络有点慢，请再说一次。")
            return [{"reply": "我这边网络有点慢，请再说一次。"}]
        replies = []
        for command in result:
            if not isinstance(command, dict):
                continue
            if "action" in command:
                print("⚠️ 聊天路径丢弃非法 action 字段", flush=True)
                continue
            if "reply" in command:
                replies.append({"reply": command["reply"]})
        if not replies:
            return None
        return replies

    commands = _run_dialogue(dialogue, text)
    if commands is None:
        return None
    checked = validate_command_batch(commands)
    if checked is None:
        return None
    if tracker is not None:
        tracker.set_meta("dify_used", True)
        tracker.set_meta("route", ROUTE_DIFY_ACTION)
    return _dispatch_commands(checked, executor, speaker)
