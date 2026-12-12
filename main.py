"""按键序列工具入口。

直接用带 tkinter 的 Python 3 运行本文件，或双击「启动工具.bat」；
打包后则直接运行「按键序列工具.exe」。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

IS_FROZEN = bool(getattr(sys, "frozen", False))
BASE_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent
if not IS_FROZEN:
    sys.path.insert(0, str(BASE_DIR))


def _python_candidates() -> list[list[str]]:
    """当前解释器缺少 tkinter 时，尝试其他常见的 Python 安装。"""
    candidates: list[list[str]] = []
    local_appdata = os.environ.get("LOCALAPPDATA", "")
    if local_appdata:
        for version in ("Python313", "Python312", "Python311", "Python310"):
            exe = Path(local_appdata) / "Programs" / "Python" / version / "python.exe"
            if exe.exists():
                candidates.append([str(exe)])
    for root in (r"C:\Python313", r"C:\Python312", r"C:\Python311", r"C:\Python310"):
        exe = Path(root) / "python.exe"
        if exe.exists():
            candidates.append([str(exe)])
    if shutil.which("py"):
        candidates.append(["py", "-3.12"])
        candidates.append(["py", "-3"])
    return candidates


def _ensure_tkinter() -> bool:
    if IS_FROZEN:  # 打包后 tkinter 已随 exe 一起分发
        return True
    try:
        import tkinter  # noqa: F401

        return True
    except Exception:
        pass

    if os.environ.get("ANJIAN_RELAUNCHED") != "1":
        for command in _python_candidates():
            try:
                probe = subprocess.run(
                    command + ["-c", "import tkinter"],
                    capture_output=True,
                    timeout=15,
                )
                if probe.returncode != 0:
                    continue
                env = dict(os.environ, ANJIAN_RELAUNCHED="1")
                subprocess.Popen(command + [str(Path(__file__).resolve())], env=env)
                return False
            except Exception:
                continue

    message = (
        "当前 Python 环境缺少 tkinter，无法启动图形界面。\n\n"
        "请安装 Python 3.10+（安装时勾选 tcl/tk），或双击项目里的「启动工具.bat」。"
    )
    print(message, file=sys.stderr)
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, message, "按键序列工具", 0x10)
    except Exception:
        pass
    return False


def _write_crash(exc: BaseException) -> Path | None:
    try:
        logs = BASE_DIR / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        path = logs / "crash.log"
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
            handle.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
        return path
    except Exception:
        return None


_MUTEX_HANDLE = None


def _acquire_single_instance() -> bool:
    """用命名互斥体防止重复打开；返回 False 表示已有实例在运行。"""
    global _MUTEX_HANDLE
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, "Local\\AnjianSequenceTool")
        return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return True  # 拿不到互斥体时不阻塞启动


def _notify(title: str, message: str) -> None:
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, message, title, 0x40)
    except Exception:
        print(message, file=sys.stderr)


def main() -> int:
    if not _ensure_tkinter():
        return 1

    if not _acquire_single_instance():
        _notify("按键序列工具", "工具已经在运行了，请查看任务栏窗口。")
        return 0

    try:
        from app.win_input import enable_dpi_awareness

        enable_dpi_awareness()

        from app.ui.main_window import run_app

        run_app()
        return 0
    except Exception as exc:  # 兜底：记录崩溃日志并弹窗
        path = _write_crash(exc)
        detail = f"程序启动失败：{exc}\n\n崩溃日志：{path}" if path else f"程序启动失败：{exc}"
        try:
            from tkinter import messagebox

            messagebox.showerror("按键序列工具", detail)
        except Exception:
            _notify("按键序列工具", detail)
        return 1


if __name__ == "__main__":
    sys.exit(main())
