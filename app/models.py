"""动作数据模型与动作类型注册表。

扩展方式（三步）：
1. 在本文件用 @action_type 注册新动作（界面表单会根据 fields 自动生成）；
2. 在 engine.py 里用 @register("动作key") 注册执行函数；
3. 可选：在 mq_export.py 里补一条导出映射。

所有字段都可 JSON 序列化，便于保存/加载序列。
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

SCHEMA_VERSION = 1

BUTTON_OPTIONS = [("left", "左键"), ("right", "右键"), ("middle", "中键")]
ERROR_POLICY_OPTIONS = [("stop", "停止整个序列"), ("continue", "跳过继续执行")]


# --------------------------------------------------------------------------- #
# 字段与动作规格
# --------------------------------------------------------------------------- #
@dataclass
class FieldSpec:
    """动作参数中的一个输入项，界面会根据 kind 生成对应控件。"""

    key: str
    label: str
    kind: str = "int"  # int | text | multiline | choice | key
    default: Any = 0
    options: list = field(default_factory=list)  # choice 用：[(value, 显示文本)]
    minimum: int | None = None
    maximum: int | None = None
    hint: str = ""
    width: int = 10


@dataclass
class ActionSpec:
    key: str
    label: str
    desc: str
    fields: list[FieldSpec]
    summarize: Callable[[dict], str]
    default_delay: int = 300


ACTION_SPECS: dict[str, ActionSpec] = {}


def action_type(key, label, desc, fields, default_delay=300):
    """把「动作类型 + 参数定义 + 摘要函数」注册进全局表。"""

    def decorator(summarize):
        ACTION_SPECS[key] = ActionSpec(key, label, desc, fields, summarize, default_delay)
        return summarize

    return decorator


def _opt_label(options, value) -> str:
    for val, text in options:
        if val == value:
            return text
    return str(value)


def _short(text: str, limit: int = 20) -> str:
    text = (text or "").replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --------------------------------------------------------------------------- #
# 内置动作类型
# --------------------------------------------------------------------------- #
@action_type(
    "mouse_click",
    "鼠标点击",
    "移动到指定坐标并点击鼠标按键",
    [
        FieldSpec("x", "横坐标 X", "int", 0, minimum=-32768, maximum=32767, hint="可用「屏幕取点」获取"),
        FieldSpec("y", "纵坐标 Y", "int", 0, minimum=-32768, maximum=32767),
        FieldSpec("button", "鼠标按键", "choice", "left", options=BUTTON_OPTIONS),
        FieldSpec("clicks", "点击次数", "int", 1, minimum=1, maximum=3),
    ],
)
def _summary_click(p):
    return f"{_opt_label(BUTTON_OPTIONS, p.get('button'))}点击 ({p.get('x')}, {p.get('y')}) × {p.get('clicks')}"


@action_type(
    "mouse_hold",
    "鼠标长按",
    "在指定坐标按住鼠标键一段时间再松开",
    [
        FieldSpec("x", "横坐标 X", "int", 0, minimum=-32768, maximum=32767, hint="可用「屏幕取点」获取"),
        FieldSpec("y", "纵坐标 Y", "int", 0, minimum=-32768, maximum=32767),
        FieldSpec("button", "鼠标按键", "choice", "left", options=BUTTON_OPTIONS),
        FieldSpec("hold_ms", "按住时长(ms)", "int", 1000, minimum=50, maximum=60000),
    ],
    default_delay=200,
)
def _summary_mouse_hold(p):
    return (
        f"按住{_opt_label(BUTTON_OPTIONS, p.get('button'))} "
        f"({p.get('x')}, {p.get('y')}) {p.get('hold_ms')}ms"
    )


@action_type(
    "mouse_move",
    "鼠标移动",
    "把鼠标平滑移动到指定坐标（不点击）",
    [
        FieldSpec("x", "横坐标 X", "int", 0, minimum=-32768, maximum=32767),
        FieldSpec("y", "纵坐标 Y", "int", 0, minimum=-32768, maximum=32767),
        FieldSpec("duration_ms", "移动耗时(ms)", "int", 200, minimum=0, maximum=20000),
    ],
)
def _summary_move(p):
    return f"移动到 ({p.get('x')}, {p.get('y')})，耗时 {p.get('duration_ms')}ms"


@action_type(
    "mouse_drag",
    "鼠标拖动",
    "按住左键从起点拖到终点",
    [
        FieldSpec("x1", "起点 X", "int", 0, minimum=-32768, maximum=32767),
        FieldSpec("y1", "起点 Y", "int", 0, minimum=-32768, maximum=32767),
        FieldSpec("x2", "终点 X", "int", 0, minimum=-32768, maximum=32767),
        FieldSpec("y2", "终点 Y", "int", 0, minimum=-32768, maximum=32767),
        FieldSpec("duration_ms", "拖动耗时(ms)", "int", 400, minimum=0, maximum=20000),
    ],
)
def _summary_drag(p):
    return f"({p.get('x1')}, {p.get('y1')}) → ({p.get('x2')}, {p.get('y2')})，{p.get('duration_ms')}ms"


@action_type(
    "mouse_wheel",
    "鼠标滚轮",
    "在鼠标当前位置滚动滚轮",
    [FieldSpec("delta", "滚动量", "int", 120, minimum=-2400, maximum=2400, hint="正数向上，负数向下，120 约为一格")],
)
def _summary_wheel(p):
    delta = int(p.get("delta") or 0)
    return f"滚轮 {'向上' if delta >= 0 else '向下'} {abs(delta)}"


@action_type(
    "key_press",
    "键盘按键",
    "按下一次按键或组合键",
    [
        FieldSpec(
            "combo",
            "按键 / 组合键",
            "key",
            "ctrl+s",
            hint="示例：ctrl+shift+s、alt+f4、enter；连按写 00",
            width=22,
        )
    ],
)
def _summary_key(p):
    return f"按键 {str(p.get('combo') or '').upper()}"


@action_type(
    "key_hold",
    "按键长按",
    "按住按键或组合键一段时间再松开，可用于走路、蓄力等",
    [
        FieldSpec(
            "combo",
            "按键 / 组合键",
            "key",
            "w",
            hint="如 w、shift；多个键同时按住写 w+d",
            width=22,
        ),
        FieldSpec("hold_ms", "按住时长(ms)", "int", 1000, minimum=50, maximum=60000),
        FieldSpec(
            "repeat_ms",
            "连发间隔(ms)",
            "int",
            30,
            minimum=0,
            maximum=500,
            hint="0=只按一次；游戏识别不到按住时保持 30",
        ),
    ],
    default_delay=200,
)
def _summary_key_hold(p):
    return f"按住 {str(p.get('combo') or '').upper()} {p.get('hold_ms')}ms"


@action_type(
    "text_input",
    "输入文本",
    "逐字符输入文本（支持中文）",
    [
        FieldSpec("text", "文本内容", "multiline", "", hint="支持中文、符号与换行"),
        FieldSpec("interval_ms", "字符间隔(ms)", "int", 12, minimum=0, maximum=1000),
    ],
)
def _summary_text(p):
    return f"输入「{_short(str(p.get('text') or ''))}」"


@action_type(
    "wait",
    "等待",
    "单纯等待一段时间，可用于步骤之间的停顿",
    [FieldSpec("ms", "等待时长(ms)", "int", 500, minimum=1, maximum=600000)],
    default_delay=0,
)
def _summary_wait(p):
    return f"等待 {p.get('ms')} ms"


def spec_of(type_key: str) -> ActionSpec | None:
    return ACTION_SPECS.get(type_key)


def default_params(type_key: str) -> dict:
    spec = ACTION_SPECS.get(type_key)
    if not spec:
        return {}
    return {f.key: f.default for f in spec.fields}


# --------------------------------------------------------------------------- #
# 单条动作
# --------------------------------------------------------------------------- #
@dataclass
class Action:
    type: str
    params: dict = field(default_factory=dict)
    delay_ms: int = 300
    enabled: bool = True
    note: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    # -- 展示 ------------------------------------------------------------- #
    @property
    def spec(self) -> ActionSpec | None:
        return ACTION_SPECS.get(self.type)

    @property
    def type_label(self) -> str:
        return self.spec.label if self.spec else self.type

    def summary(self) -> str:
        text = ""
        if self.spec:
            try:
                text = self.spec.summarize(self.params)
            except Exception:
                text = str(self.params)
        else:
            text = f"未知动作（{self.type}）"
        return f"{text}  ·  {self.note}" if self.note else text

    # -- 复制/序列化 ------------------------------------------------------- #
    def clone(self) -> "Action":
        return Action(
            type=self.type,
            params=dict(self.params),
            delay_ms=self.delay_ms,
            enabled=self.enabled,
            note=self.note,
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "params": self.params,
            "delay_ms": self.delay_ms,
            "enabled": self.enabled,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Action | None":
        type_key = data.get("type")
        if type_key not in ACTION_SPECS:
            return None
        params = default_params(type_key)
        raw = data.get("params") or {}
        if isinstance(raw, dict):
            for key in list(params):
                if key in raw:
                    params[key] = raw[key]
        delay = data.get("delay_ms", ACTION_SPECS[type_key].default_delay)
        try:
            delay = max(0, int(delay))
        except (TypeError, ValueError):
            delay = ACTION_SPECS[type_key].default_delay
        return cls(
            type=type_key,
            params=params,
            delay_ms=delay,
            enabled=bool(data.get("enabled", True)),
            note=str(data.get("note") or ""),
            id=str(data.get("id") or uuid.uuid4().hex[:8]),
        )


# --------------------------------------------------------------------------- #
# 序列
# --------------------------------------------------------------------------- #
@dataclass
class Sequence:
    name: str = "未命名序列"
    actions: list[Action] = field(default_factory=list)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "name": self.name,
            "updated_at": self.updated_at,
            "actions": [a.to_dict() for a in self.actions],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Sequence":
        actions: list[Action] = []
        for item in data.get("actions") or []:
            if not isinstance(item, dict):
                continue
            act = Action.from_dict(item)
            if act:
                actions.append(act)
        return cls(
            name=str(data.get("name") or "未命名序列"),
            actions=actions,
            updated_at=float(data.get("updated_at") or time.time()),
        )

    @property
    def enabled_count(self) -> int:
        return sum(1 for a in self.actions if a.enabled)


def sample_sequence() -> Sequence:
    """首次启动时展示的示例动作，便于快速理解面板用法。"""
    return Sequence(
        name="示例序列",
        actions=[
            Action(
                type="mouse_move",
                params={"x": 600, "y": 400, "duration_ms": 300},
                delay_ms=200,
                note="先移动，避免直接点击惊到窗口",
            ),
            Action(type="mouse_click", params={"x": 600, "y": 400, "button": "left", "clicks": 1}, delay_ms=300),
            Action(type="key_press", params={"combo": "ctrl+s"}, delay_ms=300, note="保存"),
            Action(type="wait", params={"ms": 500}, delay_ms=0),
        ],
    )
