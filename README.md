# Huayan Robot Arm Voice Interaction

> **ROS 2 / MoveIt 2 · Offline Wake Word · Continuous Dialogue · Assembly Voice Control · Streaming TTS · Exhibition HRI**

| 适配设备 / 平台 | 场景定位 | 关联分支 |
|---|---|---|
| **华沿机械臂（Huayan）** / Ubuntu 22.04 | 装配任务语音控制、展览连续对话终端 | [`agent/online-voice-dify`](https://github.com/NingXYS/voice_control/tree/agent/online-voice-dify)（总览基线） · [`agent/voice-online-import`](https://github.com/NingXYS/voice_control/tree/agent/voice-online-import)（单臂按摩） |

这是 `voice_control` 仓库中面向 **华沿机械臂、装配演示和展览交互** 的场景分支。

该分支从通用语音控制链路继续演进，重点解决真实展览环境中的连续对话、重复唤醒、首字吞音、环境人声、长回复延迟，以及机械臂装配动作的语音接入问题。

---

## Highlights

- 华沿机械臂语音控制适配；
- 装配任务语音控制与 dry-run 验证；
- 一次唤醒后的持续多轮会话；
- 显式“退出 / 再见”结束连续会话；
- 高置信 KWS 直通 + 低置信候选二级验证；
- 对“小西 / 小溪 / 小喜 / 小希”等 ASR 同音误识别归一化；
- 提示音 / TTS 后残留音频清理，降低自唤醒；
- 展会环境抗噪、重复唤醒与首字保留优化；
- 文本分段与流式 TTS，改善长回复首声延迟；
- 本地机器人知识、Dify 在线问答与机械臂动作路由；
- 机械臂动作 Schema 校验和执行权限开关。

---

## Voice state machine

```mermaid
stateDiagram-v2
    [*] --> WAITING_WAKE_WORD
    WAITING_WAKE_WORD --> WAITING_SPEECH: wake accepted
    WAITING_SPEECH --> RECORDING_COMMAND: speech starts
    RECORDING_COMMAND --> PROCESSING: VAD end
    PROCESSING --> SPEAKING: reply / ack
    SPEAKING --> FOLLOWUP_LISTENING: continuous session
    FOLLOWUP_LISTENING --> RECORDING_COMMAND: user speaks
    FOLLOWUP_LISTENING --> WAITING_WAKE_WORD: idle timeout / exit phrase
    WAITING_WAKE_WORD --> STOPPED: stop signal
```

与通用基线相比，本分支增加了 `FOLLOWUP_LISTENING`，使一次唤醒后可以继续多轮交流。

---

## Two-stage wake verification

唤醒链路支持两级判断：

```text
KWS candidate
├── high confidence → accept directly
└── low confidence  → second-stage verifier
                       ├── accepted → enter dialogue
                       └── rejected → reset KWS
```

目的不是单纯降低阈值，而是在展览环境中同时兼顾：

- 远距离和轻声唤醒召回率；
- 环境人声造成的误触发率；
- 重复唤醒后的状态恢复；
- TTS 尾音和回声污染。

---

## Continuous dialogue

一次成功唤醒后，系统可在设定的 session timeout 内继续监听下一句话，无需重复唤醒。

支持结束语：

```text
退出
结束对话
结束会话
再见
不用了
停止聊天
停止对话
```

如果命令 ASR 只识别到唤醒词本身，系统会回复“我在”，而不是把唤醒词错误地送入机械臂 NLU。

---

## Assembly voice control

装配能力位于：

```text
scripts/voice_assembly_controller.py
scripts/assembly_smoke_dryrun.py
tests/test_assembly_command.py
```

设计原则：

- 语音解析与真实机械臂执行解耦；
- 默认 dry-run；
- 参数必须通过本地验证；
- 只有显式开启对应功能开关后才允许进入实机执行路径；
- 机器人底层继续负责运动学、限位、碰撞和急停。

---

## Architecture

```mermaid
flowchart LR
    USER[Visitor / Operator] --> MIC[Microphone]
    MIC --> FRONT[Audio Frontend]
    FRONT --> KWS[KWS]
    KWS --> VERIFY[Optional Wake Verifier]
    VERIFY --> VAD[VAD]
    VAD --> ASR[Local ASR]
    ASR --> ROUTE[Local Intent / Dify]
    ROUTE --> VALID[Command Validation]
    VALID --> TTS[Streaming / Local TTS]
    VALID -->|optional| ROS[ROS 2 Robot Command]
    ROS --> ARM[Huayan Robot Arm]
    TTS --> USER
```

---

## Key modules

| Module | Purpose |
|---|---|
| `voice_wake_runtime.py` | continuous-session state machine |
| `voice_wake_verifier.py` | second-stage wake verification |
| `voice_wake_word.py` | KWS and candidate generation |
| `voice_command_vad.py` | command endpointing |
| `voice_text_pipeline.py` | local-first routing |
| `voice_local_knowledge.py` | robot knowledge and deterministic commands |
| `voice_dialogue_backend.py` | online dialogue / Dify |
| `voice_text_segmenter.py` | streaming text segmentation |
| `voice_tts.py` | local / streaming TTS |
| `voice_assembly_controller.py` | assembly task orchestration |

---

## Exhibition-oriented engineering

该分支不是只针对实验室安静环境调参，而是专门处理展览交互中的工程问题：

- 多人环境下的误触发；
- 用户说话距离变化；
- 唤醒后首字被截断；
- 播报声音进入麦克风；
- 用户重复说唤醒词；
- 长回复导致等待感明显；
- 一轮问答结束后还希望继续追问。

因此重点不只是模型准确率，还包括 **audio lifecycle、状态机、buffer cleanup、session timing、回归测试和现场可恢复性**。

---

## Safety

机器人动作默认应保持关闭，直到：

- 动作 JSON / 参数通过校验；
- ROS 2 控制链路正常；
- 工作空间和关节限制已确认；
- 操作者在场；
- 实体急停可用。

语音系统不承担机械臂功能安全职责。

---

## Tech stack

- ROS 2 Humble
- MoveIt 2
- Python / C++
- sherpa-onnx KWS
- Silero VAD
- Paraformer ASR
- Kokoro / Matcha / Piper TTS
- Dify Workflow / online LLM
- ALSA / PulseAudio
- pytest / unittest regression tests

---

## Quick start & diagnostics

```bash
git clone -b huayan-robot-arm https://github.com/NingXYS/voice_control.git
cd voice_control

# 1. 构建在线语音隔离环境
bash scripts/setup_voice_wake.sh

# 2. 启动前设备与环境自检
bash scripts/run_voice_wake.sh --check

# 3. 启动华沿语音交互入口
bash scripts/run_voice_wake.sh

# 4. 装配指令 dry-run 冒烟与单元测试
python3 scripts/assembly_smoke_dryrun.py
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv_online/bin/python -m pytest -q
```

---

## Key docs

- [演示话术表](docs/演示话术表.md) — 展览与装配现场交互话术
- [双运行时测试说明](docs/dual_runtime_test.md) — 在线/离线运行时验证
- [实时语音交互与展会抗噪唤醒改造方案](实时语音交互与展会抗噪唤醒改造方案.md) — 展会抗噪与连续对话设计
- [Dify 部署指南](dify.md) — Dify 1.15.0 部署参考

---

## Related branches

- [`agent/voice-online-import`](https://github.com/NingXYS/voice_control/tree/agent/voice-online-import) — massage robot, speaker verification and force-control UI
- [`agent/online-voice-dify`](https://github.com/NingXYS/voice_control/tree/agent/online-voice-dify) — common voice architecture baseline

---

## Resume summary

**Built and iterated a ROS 2 robot voice interaction stack for exhibition and assembly scenarios, including offline wake-word detection, continuous dialogue, two-stage wake verification, streaming TTS, local/LLM intent routing, and validated robot-command execution.**
