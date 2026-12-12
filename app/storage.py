"""本地持久化：序列文件、全局设置、运行日志。

所有路径都锚定在程序所在目录，不写入项目外目录。
源码运行时是项目根目录（app 的上一级）；打包成 exe 后是 exe 所在目录，
避免写进 PyInstaller 的临时解压目录导致数据丢失。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from .models import Sequence


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = _base_dir()
CONFIG_DIR = BASE_DIR / "config"
SEQ_DIR = CONFIG_DIR / "sequences"
LOG_DIR = BASE_DIR / "logs"
EXPORT_DIR = BASE_DIR / "exports"
SETTINGS_FILE = CONFIG_DIR / "settings.json"

DEFAULT_SETTINGS = {
    "global_delay_ms": 200,
    "start_delay_ms": 1500,
    "repeat": 1,
    "on_error": "stop",
    "last_sequence": "",
    "minimize_on_run": False,
    "hotkey_f12": True,
}

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

MAX_LOG_BYTES = 2 * 1024 * 1024   # 单个日志超过 2MB 就轮转一份
LOG_KEEP_DAYS = 14                # 只保留最近 14 天的运行日志


def _prune_logs() -> None:
    """启动时清掉过期日志，避免日志目录无限增长。"""
    cutoff = time.time() - LOG_KEEP_DAYS * 86400
    try:
        for file in LOG_DIR.glob("*.log"):
            if file.name == "crash.log":
                continue
            if file.stat().st_mtime < cutoff:
                file.unlink()
    except OSError:
        pass


def ensure_dirs() -> None:
    for folder in (CONFIG_DIR, SEQ_DIR, LOG_DIR, EXPORT_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    _prune_logs()


def safe_name(name: str) -> str:
    cleaned = _INVALID_CHARS.sub("_", (name or "").strip())
    cleaned = cleaned.strip(" .")
    return (cleaned or "未命名序列")[:60]


def path_for(name: str) -> Path:
    return SEQ_DIR / f"{safe_name(name)}.json"


def list_sequences() -> list[str]:
    ensure_dirs()
    names = []
    for file in SEQ_DIR.glob("*.json"):
        names.append(file.stem)
    return sorted(names, key=lambda item: item.lower())


def save_sequence(sequence: Sequence) -> Path:
    ensure_dirs()
    sequence.name = safe_name(sequence.name)
    sequence.updated_at = time.time()
    target = path_for(sequence.name)
    tmp = target.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(sequence.to_dict(), handle, ensure_ascii=False, indent=2)
    os.replace(tmp, target)
    return target


def load_sequence(name: str) -> Sequence:
    target = path_for(name)
    if not target.exists():
        raise FileNotFoundError(f"找不到序列文件：{target.name}")
    with open(target, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("序列文件格式不正确")
    sequence = Sequence.from_dict(data)
    if not sequence.name:
        sequence.name = target.stem
    return sequence


def delete_sequence(name: str) -> None:
    target = path_for(name)
    if target.exists():
        target.unlink()


def load_settings() -> dict:
    settings = dict(DEFAULT_SETTINGS)
    try:
        if SETTINGS_FILE.exists():
            with open(SETTINGS_FILE, "r", encoding="utf-8") as handle:
                stored = json.load(handle)
            if isinstance(stored, dict):
                for key, value in stored.items():
                    if key in settings:
                        settings[key] = value
    except Exception:
        pass
    return settings


def save_settings(settings: dict) -> None:
    ensure_dirs()
    merged = dict(DEFAULT_SETTINGS)
    merged.update({k: v for k, v in settings.items() if k in DEFAULT_SETTINGS})
    tmp = SETTINGS_FILE.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(merged, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, SETTINGS_FILE)


def append_run_log(lines: list[str]) -> None:
    if not lines:
        return
    ensure_dirs()
    log_file = LOG_DIR / f"run-{time.strftime('%Y%m%d')}.log"
    # 单日日志过大时轮转一份，避免长跑序列把文件撑得过大
    try:
        if log_file.exists() and log_file.stat().st_size >= MAX_LOG_BYTES:
            os.replace(log_file, log_file.with_name(f"{log_file.stem}.1.log"))
    except OSError:
        pass
    with open(log_file, "a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n\n")


# --------------------------------------------------------------------------- #
# 缓存清理：只动运行日志与临时解压残留，不碰序列 / 设置 / 导出脚本
# --------------------------------------------------------------------------- #
def _run_logs() -> list[Path]:
    return sorted(LOG_DIR.glob("run-*.log")) if LOG_DIR.exists() else []


def _leftover_temp_dirs() -> list[Path]:
    """单文件 exe 解压到 %TEMP%\\_MEIxxxx 的残留目录（跳过当前进程自己的）。"""
    root = Path(tempfile.gettempdir())
    if not root.exists():
        return []
    current = getattr(sys, "_MEIPASS", None)
    current_path = Path(current).resolve() if current else None
    leftovers: list[Path] = []
    for item in root.glob("_MEI*"):
        try:
            if not item.is_dir():
                continue
            if current_path and item.resolve() == current_path:
                continue
            leftovers.append(item)
        except OSError:
            continue
    return leftovers


def cache_stats() -> dict[str, tuple[int, int]]:
    """可清理内容的 (项数, 字节数)。"""
    stats = {"logs": (0, 0), "temp": (0, 0)}
    for file in _run_logs():
        try:
            stats["logs"] = (stats["logs"][0] + 1, stats["logs"][1] + file.stat().st_size)
        except OSError:
            pass
    for folder in _leftover_temp_dirs():
        size = 0
        try:
            for path in folder.rglob("*"):
                if path.is_file():
                    size += path.stat().st_size
        except OSError:
            pass
        stats["temp"] = (stats["temp"][0] + 1, stats["temp"][1] + size)
    return stats


def clean_cache() -> tuple[int, int]:
    """清理运行日志与临时残留，返回 (释放字节数, 清理项数)。"""
    freed = 0
    removed = 0
    for file in _run_logs():
        try:
            size = file.stat().st_size
            file.unlink()
            freed += size
            removed += 1
        except OSError:
            continue
    for folder in _leftover_temp_dirs():
        size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
        try:
            shutil.rmtree(folder, ignore_errors=False)
            freed += size
            removed += 1
        except OSError:
            continue
    return freed, removed
