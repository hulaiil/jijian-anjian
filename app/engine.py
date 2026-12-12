"""执行引擎：后台线程按顺序执行动作序列，通过队列把状态回传给界面。

引擎本身不碰 Tk，界面只消费事件队列，避免线程安全问题。
"""

from __future__ import annotations

import queue
import threading
import time
import traceback
from dataclasses import dataclass

from . import win_input
from .models import Action
from .storage import append_run_log
from .win_input import InputError


class ActionError(Exception):
    """动作执行失败（参数非法、坐标越界等）。"""


class ActionAborted(Exception):
    """收到停止指令，主动中断。"""


@dataclass
class RunSettings:
    global_delay_ms: int = 200
    start_delay_ms: int = 1500
    repeat: int = 1  # 0 表示无限循环
    on_error: str = "stop"  # stop | continue


# --------------------------------------------------------------------------- #
# 执行上下文
# --------------------------------------------------------------------------- #
class RunContext:
    def __init__(self, stop_event: threading.Event):
        self._stop = stop_event

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    def sleep(self, ms: int) -> bool:
        """可被立即打断的等待，返回 False 表示被停止。"""
        if ms <= 0:
            return not self.stopping
        deadline = time.perf_counter() + ms / 1000.0
        while True:
            if self._stop.is_set():
                return False
            remain = deadline - time.perf_counter()
            if remain <= 0:
                return True
            self._stop.wait(min(remain, 0.02))

    def check(self) -> None:
        if self._stop.is_set():
            raise ActionAborted()


# --------------------------------------------------------------------------- #
# 动作执行器注册表
# --------------------------------------------------------------------------- #
_EXECUTORS = {}


def register(*type_keys):
    def decorator(func):
        for key in type_keys:
            _EXECUTORS[key] = func
        return func

    return decorator


def _int(params: dict, key: str, default: int = 0) -> int:
    try:
        return int(params.get(key, default))
    except (TypeError, ValueError):
        raise ActionError(f"参数 {key} 必须是整数")


@register("mouse_click")
def _exec_mouse_click(params: dict, ctx: RunContext) -> str:
    x, y = _int(params, "x"), _int(params, "y")
    button = params.get("button", "left")
    clicks = _int(params, "clicks", 1)
    win_input.click(x, y, button, clicks)
    labels = {"left": "左键", "right": "右键", "middle": "中键"}
    return f"{labels.get(button, button)}点击 ({x}, {y}) × {clicks}"


@register("mouse_hold")
def _exec_mouse_hold(params: dict, ctx: RunContext) -> str:
    x, y = _int(params, "x"), _int(params, "y")
    button = params.get("button", "left")
    hold_ms = max(50, _int(params, "hold_ms", 1000))
    finished = win_input.mouse_hold(x, y, button, hold_ms, lambda: not ctx.stopping)
    if not finished:
        raise ActionAborted()
    labels = {"left": "左键", "right": "右键", "middle": "中键"}
    return f"按住{labels.get(button, button)} ({x}, {y}) {hold_ms} ms"


@register("mouse_move")
def _exec_mouse_move(params: dict, ctx: RunContext) -> str:
    x, y = _int(params, "x"), _int(params, "y")
    duration = max(0, _int(params, "duration_ms", 0))
    win_input.move_to(x, y, duration)
    return f"移动到 ({x}, {y})"


@register("mouse_drag")
def _exec_mouse_drag(params: dict, ctx: RunContext) -> str:
    x1, y1 = _int(params, "x1"), _int(params, "y1")
    x2, y2 = _int(params, "x2"), _int(params, "y2")
    duration = max(0, _int(params, "duration_ms", 400))
    win_input.drag(x1, y1, x2, y2, duration)
    return f"拖动 ({x1}, {y1}) → ({x2}, {y2})"


@register("mouse_wheel")
def _exec_mouse_wheel(params: dict, ctx: RunContext) -> str:
    delta = _int(params, "delta")
    if delta == 0:
        raise ActionError("滚动量为 0，动作无效果")
    win_input.wheel(delta)
    return f"滚轮 {delta:+d}"


@register("key_press")
def _exec_key_press(params: dict, ctx: RunContext) -> str:
    combo = str(params.get("combo") or "").strip()
    if not combo:
        raise ActionError("组合键为空")
    normalized = win_input.press_combo(combo)
    return f"按键 {normalized.upper()}"


@register("key_hold")
def _exec_key_hold(params: dict, ctx: RunContext) -> str:
    combo = str(params.get("combo") or "").strip()
    if not combo:
        raise ActionError("组合键为空")
    hold_ms = max(50, _int(params, "hold_ms", 1000))
    repeat_ms = max(0, _int(params, "repeat_ms", 30))
    finished = win_input.key_hold(combo, hold_ms, lambda: not ctx.stopping, repeat_ms)
    if not finished:
        raise ActionAborted()
    return f"按住 {win_input.validate_combo(combo, allow_modifier_only=True).upper()} {hold_ms} ms"


@register("text_input")
def _exec_text_input(params: dict, ctx: RunContext) -> str:
    text = str(params.get("text") or "")
    if not text:
        raise ActionError("文本内容为空")
    interval = max(0, _int(params, "interval_ms", 12))
    count = win_input.type_text(text, interval)
    preview = text.replace("\n", " ")[:16]
    suffix = "…" if len(text) > 16 else ""
    return f"输入 {count} 个字符「{preview}{suffix}」"


@register("wait")
def _exec_wait(params: dict, ctx: RunContext) -> str:
    ms = max(0, _int(params, "ms", 0))
    if not ctx.sleep(ms):
        raise ActionAborted()
    return f"等待 {ms} ms"


def execute_action(action: Action, ctx: RunContext) -> str:
    handler = _EXECUTORS.get(action.type)
    if handler is None:
        raise ActionError(f"动作类型「{action.type}」尚未实现执行逻辑")
    return handler(action.params, ctx) or ""


# --------------------------------------------------------------------------- #
# 运行器
# --------------------------------------------------------------------------- #
class Runner:
    """一个序列的一次运行。事件格式见 _emit 调用处。"""

    def __init__(self, actions: list[Action], settings: RunSettings, events: queue.Queue):
        self.actions = list(actions)
        self.settings = settings
        self.events = events
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._records: list[str] = []

    # -- 生命周期 --------------------------------------------------------- #
    @property
    def alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="action-runner", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    # -- 事件 ------------------------------------------------------------- #
    def _emit(self, kind: str, *payload) -> None:
        self.events.put((kind, *payload))

    def _log(self, level: str, text: str) -> None:
        self._records.append(f"[{time.strftime('%H:%M:%S')}] {level.upper():5s} {text}")
        self._emit("log", level, text)

    # -- 主流程 ----------------------------------------------------------- #
    def _run(self) -> None:
        settings = self.settings
        actions = [a for a in self.actions if a.enabled]
        total = len(actions) * (settings.repeat if settings.repeat > 0 else 1)
        ctx = RunContext(self._stop)

        if not actions:
            self._log("error", "没有可执行的动作（列表为空或全部被禁用）")
            self._emit("state", "error", "没有可执行的动作")
            return

        self._emit("state", "running", f"共 {len(actions)} 个动作")
        self._log("info", f"开始执行：{len(actions)} 个动作，全局间隔 {settings.global_delay_ms} ms")

        if settings.start_delay_ms > 0:
            self._log("info", f"启动延迟 {settings.start_delay_ms} ms，请切换到目标窗口")
            if not ctx.sleep(settings.start_delay_ms):
                self._finish_aborted()

        if not ctx.stopping and any(a.type in ("key_press", "key_hold", "text_input") for a in actions):
            try:
                title = win_input.get_foreground_title()
                if title:
                    self._log("info", f"键盘按键将发送到当前前台窗口：{title}")
            except Exception:
                pass

        if not ctx.stopping and settings.repeat > 0:
            self._log("info", f"循环轮数：{settings.repeat}")

        started = time.perf_counter()
        done = 0
        pass_no = 0
        failed = False

        try:
            while not ctx.stopping:
                pass_no += 1
                if settings.repeat > 0:
                    self._log("step", f"—— 第 {pass_no}/{settings.repeat} 轮 ——")
                else:
                    self._log("step", f"—— 第 {pass_no} 轮（无限循环，按 F12 停止）——")

                for action in actions:
                    ctx.check()
                    self._emit("step", action.id, "running")
                    step_started = time.perf_counter()

                    try:
                        detail = execute_action(action, ctx)
                    except ActionAborted:
                        raise
                    except InputError as exc:
                        failed = True
                        self._emit("step", action.id, "error")
                        self._log("error", f"{action.type_label}失败：{exc}")
                        if settings.on_error == "stop":
                            raise ActionError(f"{action.type_label}失败：{exc}") from exc
                        self._log("warn", "已跳过该动作，继续执行")
                        detail = "已跳过"
                    except ActionError as exc:
                        failed = True
                        self._emit("step", action.id, "error")
                        self._log("error", str(exc))
                        if settings.on_error == "stop":
                            raise
                        self._log("warn", "已跳过该动作，继续执行")
                        detail = "已跳过"
                    except Exception as exc:  # 兜底，避免线程静默死掉
                        failed = True
                        self._emit("step", action.id, "error")
                        self._log("error", f"未预期错误：{exc}")
                        self._records.append(traceback.format_exc())
                        if settings.on_error == "stop":
                            raise ActionError(f"未预期错误：{exc}") from exc
                        detail = "已跳过"

                    cost = (time.perf_counter() - step_started) * 1000
                    self._emit("step", action.id, "error" if detail == "已跳过" else "ok")
                    if detail:
                        self._log("ok", f"{detail}（{cost:.0f} ms）")

                    done += 1
                    self._emit("progress", done, total, pass_no)

                    wait_ms = max(0, action.delay_ms) + max(0, settings.global_delay_ms)
                    if wait_ms and not ctx.sleep(wait_ms):
                        raise ActionAborted()

                if settings.repeat > 0 and pass_no >= settings.repeat:
                    break

        except ActionAborted:
            self._finish_aborted()
            return
        except ActionError as exc:
            elapsed = time.perf_counter() - started
            self._log("error", f"执行中止：{exc}")
            self._emit("state", "error", str(exc))
            self._emit("finish", "error", elapsed)
            self._save_records()
            return

        elapsed = time.perf_counter() - started
        if failed:
            self._log("warn", f"执行结束（存在失败步骤），总耗时 {elapsed:.2f} 秒")
            self._emit("state", "warning", f"完成，但有步骤失败 · {elapsed:.2f}s")
        else:
            self._log("ok", f"执行完成，共 {done} 步，总耗时 {elapsed:.2f} 秒")
            self._emit("state", "done", f"执行完成 · {elapsed:.2f}s")
        self._emit("finish", "done", elapsed)
        self._save_records()

    def _finish_aborted(self) -> None:
        self._log("warn", "已停止执行")
        self._emit("state", "stopped", "已手动停止")
        self._emit("finish", "stopped", 0.0)
        self._save_records()

    def _save_records(self) -> None:
        try:
            append_run_log(self._records)
        except Exception:
            pass
