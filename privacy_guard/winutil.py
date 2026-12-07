"""Windows 相关的小工具：DPI、多显示器、开机自启、提示音。"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from ctypes import wintypes
from pathlib import Path

from .paths import HOME

log = logging.getLogger(__name__)

# psapi 的 argtypes/restype 必须显式声明：64 位下默认按 c_int 处理句柄会导致调用失败或读到 0
_psapi = ctypes.WinDLL("psapi.dll")
_psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
_psapi.GetProcessMemoryInfo.restype = wintypes.BOOL

# GetSystemMetrics 索引
_SM_CXSCREEN = 0
_SM_CYSCREEN = 1
_SM_XVIRTUALSCREEN = 76
_SM_YVIRTUALSCREEN = 77
_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_VALUE = "PrivacyGuard"


def make_dpi_aware() -> None:
    """让 Tk 窗口使用物理像素坐标（必须在创建 Tk 之前调用）。"""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
    except Exception:
        log.debug("设置 DPI 感知失败，继续使用默认坐标", exc_info=True)


def virtual_screen() -> tuple[int, int, int, int]:
    """返回所有显示器合并后的矩形 (x, y, width, height)，单位物理像素。"""
    user32 = ctypes.windll.user32
    try:
        x = int(user32.GetSystemMetrics(_SM_XVIRTUALSCREEN))
        y = int(user32.GetSystemMetrics(_SM_YVIRTUALSCREEN))
        w = int(user32.GetSystemMetrics(_SM_CXVIRTUALSCREEN))
        h = int(user32.GetSystemMetrics(_SM_CYVIRTUALSCREEN))
    except Exception:
        x = y = 0
        w = h = 0
    if w <= 0 or h <= 0:
        x = y = 0
        w = int(user32.GetSystemMetrics(_SM_CXSCREEN)) or 1280
        h = int(user32.GetSystemMetrics(_SM_CYSCREEN)) or 720
    return x, y, w, h


def primary_screen() -> tuple[int, int]:
    """主显示器尺寸 (width, height)。"""
    user32 = ctypes.windll.user32
    return int(user32.GetSystemMetrics(_SM_CXSCREEN)), int(user32.GetSystemMetrics(_SM_CYSCREEN))


def message_beep() -> None:
    """异步播放系统提示音，不阻塞调用方。"""
    try:
        import winsound

        winsound.MessageBeep(winsound.MB_ICONHAND)
    except Exception:
        log.debug("播放提示音失败", exc_info=True)


def _pythonw() -> Path:
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe":
        candidate = exe.with_name("pythonw.exe")
        if candidate.exists():
            return candidate
    return exe


def startup_command() -> str:
    """开机自启要写入注册表的命令行。"""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    launcher = _pythonw()
    script = HOME / "run.pyw"
    return f'"{launcher}" "{script}"'


def set_startup(enabled: bool) -> bool:
    """写入/删除 HKCU\\...\\Run 项。返回是否成功。"""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, _RUN_VALUE, 0, winreg.REG_SZ, startup_command())
            else:
                try:
                    winreg.DeleteValue(key, _RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        log.exception("设置开机自启失败")
        return False


def startup_enabled() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ) as key:
            try:
                winreg.QueryValueEx(key, _RUN_VALUE)
                return True
            except FileNotFoundError:
                return False
    except Exception:
        return False


def open_path(path: Path) -> None:
    """用系统默认程序打开文件或目录。"""
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
    except Exception:
        log.exception("打开 %s 失败", path)


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", wintypes.BYTE),
        ("BatteryFlag", wintypes.BYTE),
        ("BatteryLifePercent", wintypes.BYTE),
        ("SystemStatusFlag", wintypes.BYTE),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


class _PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


def on_battery() -> bool:
    """当前是否靠电池供电（无电池/台式机返回 False）。"""
    try:
        status = _SYSTEM_POWER_STATUS()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return False
        return int(status.ACLineStatus) == 0
    except Exception:
        return False


def process_private_mb() -> float:
    """本进程私有内存（MB），用于日志与状态提示。"""
    try:
        counters = _PROCESS_MEMORY_COUNTERS_EX()
        counters.cb = ctypes.sizeof(counters)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        if not _psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return 0.0
        return round(counters.PrivateUsage / (1024 * 1024), 1)
    except Exception:
        return 0.0


def trim_working_set() -> bool:
    """把本进程已释放的内存还给系统，减少对 ComfyUI 等大内存程序的挤压。"""
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.SetProcessWorkingSetSize.argtypes = [wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t]
        kernel32.SetProcessWorkingSetSize.restype = wintypes.BOOL
        handle = kernel32.GetCurrentProcess()
        # (-1, -1) 是 Windows 文档里“尽量释放”的约定
        ok = kernel32.SetProcessWorkingSetSize(handle, ctypes.c_size_t(-1), ctypes.c_size_t(-1))
        return bool(ok)
    except Exception:
        return False
