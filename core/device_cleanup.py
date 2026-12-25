"""Windows PnP and HmBridge cleanup utilities for virtual Joy-Con 1 nodes."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import subprocess
import sys
import tempfile
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_OWN_PIDS_REGEX = r"VID_057E&PID_(2006|2007)"

_DIGCF_PRESENT = 0x00000002
_DIGCF_ALLCLASSES = 0x00000004


class _SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("ClassGuid", ctypes.c_byte * 16),
        ("DevInst", wintypes.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


def _count_own_devices_setupapi() -> int:
    """Fast zero-subprocess PnP enumeration via Windows SetupAPI (~6ms)."""
    if sys.platform != "win32":
        return 0
    setupapi = ctypes.windll.setupapi
    setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setupapi.SetupDiGetClassDevsW.argtypes = [
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        wintypes.HWND,
        wintypes.DWORD,
    ]
    setupapi.SetupDiEnumDeviceInfo.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_SP_DEVINFO_DATA),
    ]
    setupapi.SetupDiEnumDeviceInfo.restype = wintypes.BOOL
    setupapi.SetupDiGetDeviceInstanceIdW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_SP_DEVINFO_DATA),
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    setupapi.SetupDiGetDeviceInstanceIdW.restype = wintypes.BOOL
    setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

    handle = setupapi.SetupDiGetClassDevsW(None, None, None, _DIGCF_PRESENT | _DIGCF_ALLCLASSES)
    invalid = ctypes.c_void_p(-1).value
    if not handle or handle == invalid:
        return -1

    cnt = 0
    try:
        dev = _SP_DEVINFO_DATA()
        dev.cbSize = ctypes.sizeof(_SP_DEVINFO_DATA)
        buf = ctypes.create_unicode_buffer(512)
        idx = 0
        while setupapi.SetupDiEnumDeviceInfo(handle, idx, ctypes.byref(dev)):
            idx += 1
            if setupapi.SetupDiGetDeviceInstanceIdW(handle, ctypes.byref(dev), buf, 512, None):
                s = buf.value.upper()
                if "VID_057E&PID_2006" in s or "VID_057E&PID_2007" in s:
                    cnt += 1
        return cnt
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(handle)


def is_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _run_hidden(args: list[str], timeout: float = 20.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )


def kill_hmbridge_processes() -> None:
    """Terminate lingering HmBridge.exe or dotnet.exe processes hosting HmBridge.dll."""
    if sys.platform != "win32":
        return
    try:
        _run_hidden(["taskkill", "/F", "/IM", "HmBridge.exe"], timeout=5)
    except Exception:
        pass
    try:
        ps = (
            "Get-CimInstance Win32_Process -Filter \"Name='dotnet.exe'\" -ErrorAction SilentlyContinue | "
            "Where-Object { $_.CommandLine -match 'HmBridge\\.dll' } | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
        )
        _run_hidden(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=8)
    except Exception:
        pass


def count_own_devices() -> int:
    if sys.platform != "win32":
        return 0
    try:
        cnt = _count_own_devices_setupapi()
        if cnt >= 0:
            return cnt
    except Exception:
        pass
    try:
        ps = (
            "Get-PnpDevice -ErrorAction SilentlyContinue | "
            f"Where-Object {{ $_.InstanceId -match '{_OWN_PIDS_REGEX}' }} | "
            "Measure-Object | Select-Object -ExpandProperty Count"
        )
        r = _run_hidden(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=12)
        out = (r.stdout or "").strip()
        return int(out) if out.isdigit() else 0
    except Exception:
        return 0


def remove_own_devices() -> int:
    """Remove all VID_057E&PID_2006/2007 virtual Joy-Con 1 PnP nodes. Returns remaining count."""
    if sys.platform != "win32":
        return 0
    if count_own_devices() == 0:
        return 0

    script = (
        "Get-PnpDevice -ErrorAction SilentlyContinue | "
        f"Where-Object {{ $_.InstanceId -match '{_OWN_PIDS_REGEX}' }} | "
        "ForEach-Object { pnputil /remove-device $_.InstanceId 2>$null | Out-Null }"
    )
    if is_admin():
        try:
            _run_hidden(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=30)
        except Exception:
            pass
        return count_own_devices()

    fd, path = tempfile.mkstemp(suffix=".ps1", text=True)
    try:
        os.close(fd)
        Path(path).write_text(script, encoding="utf-8-sig")
        _run_hidden(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                (
                    "Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden "
                    f"-ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','{path}'"
                ),
            ],
            timeout=60,
        )
        return count_own_devices()
    except Exception:
        return -1
    finally:
        try:
            os.remove(path)
        except Exception:
            pass


def cleanup_joycon1_devices() -> int:
    """Kill HmBridge processes and remove virtual Joy-Con 1 PnP device nodes."""
    kill_hmbridge_processes()
    return remove_own_devices()
