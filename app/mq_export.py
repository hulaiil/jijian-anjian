"""把桌面动作序列导出为「按键精灵移动版 MQ（Q语法）」脚本。

说明：桌面坐标与手机分辨率不同，导出的脚本只作为骨架，
导入手机端后需要按设备分辨率重新取点。
"""

from __future__ import annotations

import time
from pathlib import Path

from .models import Sequence
from .win_input import InputError, parse_combo

_NAME_TO_MQ = {
    "ctrl": "ctrlleft",
    "shift": "shiftleft",
    "alt": "altleft",
    "enter": "enter",
    "esc": "esc",
    "escape": "esc",
    "tab": "tab",
    "space": "space",
    "backspace": "backspace",
    "back": "backspace",
    "delete": "del",
    "del": "del",
    "home": "home",
    "end": "end",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "pageup": "pageup",
    "pgup": "pageup",
    "pagedown": "pagedown",
    "pgdn": "pagedown",
    "insert": "insert",
    "ins": "insert",
}

_UNSUPPORTED = {"win", "meta", "cmd", "printscreen", "prtsc", "pause", "numlock", "scrolllock", "apps", "menu"}


def mq_string(text: str) -> str:
    escaped = (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    if escaped.endswith("\\\\"):
        # 结尾反斜杠不能用 \\ 收尾，改用 Chr(92) 拼接
        return f'"{escaped[:-2]}" & Chr(92)'
    return f'"{escaped}"'


def _key_lines(combo: str) -> list[str]:
    strokes = parse_combo(combo)
    mods = [s for s in strokes if s.is_modifier]
    keys = [s for s in strokes if not s.is_modifier]
    for stroke in strokes:
        if stroke.name in _UNSUPPORTED:
            raise InputError(f"移动端不支持 {stroke.name.upper()} 键")

    names = []
    for stroke in strokes:
        name = _NAME_TO_MQ.get(stroke.name, stroke.name)
        if name is None:
            raise InputError(f"无法映射按键 {stroke.name}")
        names.append(name)

    lines: list[str] = []
    for mod in mods:
        lines.append(f'KeyDown "{_NAME_TO_MQ.get(mod.name, mod.name)}"')
    for key in keys:
        lines.append(f'KeyPress "{_NAME_TO_MQ.get(key.name, key.name)}"')
    for mod in reversed(mods):
        lines.append(f'KeyUp "{_NAME_TO_MQ.get(mod.name, mod.name)}"')
    return lines


def _hold_key_lines(combo: str, hold_ms: int) -> list[str]:
    strokes = parse_combo(combo, allow_modifier_only=True)
    mods = [s for s in strokes if s.is_modifier]
    keys = [s for s in strokes if not s.is_modifier]
    for stroke in strokes:
        if stroke.name in _UNSUPPORTED:
            raise InputError(f"移动端不支持 {stroke.name.upper()} 键")
        if stroke.name not in _NAME_TO_MQ and len(stroke.name) != 1:
            raise InputError(f"无法映射按键 {stroke.name}")

    lines: list[str] = []
    for mod in mods:
        lines.append(f'KeyDown "{_NAME_TO_MQ.get(mod.name, mod.name)}"')
    for key in keys:
        lines.append(f'KeyDown "{_NAME_TO_MQ.get(key.name, key.name)}"')
    lines.append(f"Delay {hold_ms}")
    for key in reversed(keys):
        lines.append(f'KeyUp "{_NAME_TO_MQ.get(key.name, key.name)}"')
    for mod in reversed(mods):
        lines.append(f'KeyUp "{_NAME_TO_MQ.get(mod.name, mod.name)}"')
    return lines


def build_script(sequence: Sequence, global_delay_ms: int = 200, repeat: int = 1) -> tuple[str, list[str]]:
    warnings: list[str] = []
    actions = [a for a in sequence.actions if a.enabled]
    if not actions:
        raise ValueError("序列中没有启用中的动作")

    if repeat <= 0:
        warnings.append("原序列为无限循环，导出脚本按 1 轮执行")
        repeat = 1

    header = [
        f"// 功能：{sequence.name} —— 由「按键序列工具（桌面版）」导出的动作序列",
        "// 说明：1) 坐标来自桌面取点，导入手机端后需按设备分辨率重新取点",
        "//       2) 每步都校验了屏幕范围，越界会打印日志并终止脚本",
        f"// 导出时间：{time.strftime('%Y-%m-%d %H:%M:%S')}    循环轮数：{repeat}",
        "",
        "Dim intScreenW, intScreenH, intPass, intRc",
        "",
        "intScreenW = GetScreenX()",
        "intScreenH = GetScreenY()",
        "If intScreenW <= 0 Or intScreenH <= 0 Then",
        '    TracePrint "读取屏幕分辨率失败，脚本终止"',
        "    ExitScript",
        "End If",
        "",
        "// 点击前校验坐标是否在当前屏幕内",
        "Function SafeTap(intX, intY, intW, intH, strTag)",
        "    If intX < 0 Or intX >= intW Or intY < 0 Or intY >= intH Then",
        '        TracePrint strTag & " 坐标越界：" & intX & "," & intY',
        "        SafeTap = False",
        "        Exit Function",
        "    End If",
        "    Tap(intX, intY)",
        "    SafeTap = True",
        "End Function",
        "",
        "// 滑动前校验起点与终点",
        "Function SafeSwipe(intX1, intY1, intX2, intY2, intTime, intW, intH, strTag)",
        "    If intX1 < 0 Or intX1 >= intW Or intY1 < 0 Or intY1 >= intH Then",
        '        TracePrint strTag & " 起点越界：" & intX1 & "," & intY1',
        "        SafeSwipe = False",
        "        Exit Function",
        "    End If",
        "    If intX2 < 0 Or intX2 >= intW Or intY2 < 0 Or intY2 >= intH Then",
        '        TracePrint strTag & " 终点越界：" & intX2 & "," & intY2',
        "        SafeSwipe = False",
        "        Exit Function",
        "    End If",
        "    Swipe(intX1, intY1, intX2, intY2, intTime)",
        "    SafeSwipe = True",
        "End Function",
        "",
        f"For intPass = 1 To {repeat}",
    ]

    body: list[str] = []
    for index, action in enumerate(actions, start=1):
        params = action.params
        tag = f"步骤{index}"
        try:
            if action.type == "mouse_click":
                x, y = int(params.get("x", 0)), int(params.get("y", 0))
                clicks = max(1, min(3, int(params.get("clicks", 1) or 1)))
                button = params.get("button", "left")
                note = "" if button == "left" else "（移动端仅有点按语义，按点击处理）"
                body.append(f"    ' {tag}：{action.type_label} ({x}, {y}) × {clicks}{note}")
                if clicks == 1:
                    body.append(f'    intRc = SafeTap({x}, {y}, intScreenW, intScreenH, "{tag}")')
                    body.append("    If intRc = False Then")
                    body.append("        ExitScript")
                    body.append("    End If")
                else:
                    for _ in range(clicks):
                        body.append(f'    intRc = SafeTap({x}, {y}, intScreenW, intScreenH, "{tag}")')
                        body.append("    If intRc = False Then")
                        body.append("        ExitScript")
                        body.append("    End If")
                        body.append("    Delay 80")

            elif action.type == "mouse_drag":
                x1, y1 = int(params.get("x1", 0)), int(params.get("y1", 0))
                x2, y2 = int(params.get("x2", 0)), int(params.get("y2", 0))
                duration = max(1, int(params.get("duration_ms", 400) or 400))
                body.append(f"    ' {tag}：{action.type_label} ({x1}, {y1}) → ({x2}, {y2})")
                body.append(
                    f'    intRc = SafeSwipe({x1}, {y1}, {x2}, {y2}, {duration}, intScreenW, intScreenH, "{tag}")'
                )
                body.append("    If intRc = False Then")
                body.append("        ExitScript")
                body.append("    End If")

            elif action.type == "key_press":
                combo = str(params.get("combo") or "")
                lines = _key_lines(combo)
                body.append(f"    ' {tag}：{action.type_label} {combo.upper()}")
                body.append(f'    TracePrint "{tag}：按键 {combo.upper()}"')
                body.extend(f"    {line}" for line in lines)

            elif action.type == "mouse_hold":
                x, y = int(params.get("x", 0)), int(params.get("y", 0))
                hold = max(50, int(params.get("hold_ms", 1000) or 1000))
                button = params.get("button", "left")
                note = "" if button == "left" else "（移动端无按键区分，按点按处理）"
                body.append(f"    ' {tag}：{action.type_label} ({x}, {y}) 按住 {hold}ms{note}")
                body.append(f'    TracePrint "{tag}：长按 {x},{y} {hold}ms"')
                body.append(f"    If {x} < 0 Or {x} >= intScreenW Or {y} < 0 Or {y} >= intScreenH Then")
                body.append(f'        TracePrint "{tag} 坐标越界：{x},{y}"')
                body.append("        ExitScript")
                body.append("    End If")
                body.append(f"    TouchDown({x}, {y})")
                body.append(f"    Delay {hold}")
                body.append("    TouchUp()")

            elif action.type == "key_hold":
                combo = str(params.get("combo") or "")
                hold = max(50, int(params.get("hold_ms", 1000) or 1000))
                lines = _hold_key_lines(combo, hold)
                body.append(f"    ' {tag}：{action.type_label} {combo.upper()} 按住 {hold}ms")
                body.append(f'    TracePrint "{tag}：按住 {combo.upper()} {hold}ms"')
                body.extend(f"    {line}" for line in lines)

            elif action.type == "text_input":
                text = str(params.get("text") or "")
                if not text:
                    raise InputError("文本为空")
                body.append(f"    ' {tag}：输入文本")
                body.append(f'    TracePrint "{tag}：输入文本"')
                body.append(f"    InputText {mq_string(text)}")

            elif action.type == "wait":
                ms = max(1, int(params.get("ms", 0) or 1))
                body.append(f"    ' {tag}：等待 {ms} ms")
                body.append(f"    Delay {ms}")

            elif action.type == "mouse_move":
                warnings.append(f"{tag}（鼠标移动）移动端无对应命令，已跳过")
                body.append(f"    ' {tag}：鼠标移动 —— 移动端无对应命令，已跳过")
            elif action.type == "mouse_wheel":
                warnings.append(f"{tag}（鼠标滚轮）移动端无对应命令，已跳过")
                body.append(f"    ' {tag}：鼠标滚轮 —— 移动端无对应命令，已跳过")
            else:
                warnings.append(f"{tag} 动作类型 {action.type} 无法导出，已跳过")
                body.append(f"    ' {tag}：{action.type} 暂不支持导出，已跳过")
                continue
        except InputError as exc:
            warnings.append(f"{tag} 导出失败：{exc}")
            body.append(f"    ' {tag}：{action.type_label} 无法导出（{exc}），已跳过")
            continue

        wait_ms = max(0, int(action.delay_ms)) + max(0, int(global_delay_ms))
        if wait_ms:
            body.append(f"    Delay {wait_ms}")
        body.append("")

    footer = [
        "Next",
        "",
        'TracePrint "序列执行完成"',
        "",
    ]

    text = "\n".join(header + body + footer)
    return text, warnings


def export_script(sequence: Sequence, target_dir: Path, global_delay_ms: int = 200, repeat: int = 1) -> tuple[Path, list[str]]:
    from .storage import safe_name

    text, warnings = build_script(sequence, global_delay_ms, repeat)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{safe_name(sequence.name)}.mq"
    path.write_text(text, encoding="gbk", errors="replace")
    return path, warnings
