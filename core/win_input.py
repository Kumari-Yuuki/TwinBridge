"""Lightweight pure-ctypes Win32 SendInput helper for optical mouse, scroll, and shortcuts."""

from __future__ import annotations

import ctypes
import sys
import threading

_IS_WIN = sys.platform == "win32"

VK_F12 = 0x7B

_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1

_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040
_MOUSEEVENTF_WHEEL = 0x0800

_KEYEVENTF_KEYUP = 0x0002
_WHEEL_DELTA = 120

if _IS_WIN:
    from ctypes import wintypes

    ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [
            ("type", wintypes.DWORD),
            ("u", _INPUT_UNION),
        ]

    _SendInput = ctypes.windll.user32.SendInput
    _SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    _SendInput.restype = wintypes.UINT


class WinInputInjector:
    """Thread-safe Win32 mouse & shortcut injector with sub-pixel / sub-notch accumulation."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = bool(enabled) and _IS_WIN
        self._lock = threading.Lock()
        self._res_x = 0.0
        self._res_y = 0.0
        self._wheel_acc = 0.0
        self._mouse_down = {"left": False, "right": False, "middle": False}

    def reset(self) -> None:
        with self._lock:
            self._res_x = 0.0
            self._res_y = 0.0
            self._wheel_acc = 0.0
            to_release = [btn for btn in ("left", "right", "middle") if self._mouse_down[btn]]
            for btn in to_release:
                self._mouse_down[btn] = False
        for btn in to_release:
            self._emit_mouse_button(btn, False)

    def _emit_mouse_button(self, btn: str, pressed: bool) -> None:
        if not self.enabled:
            return
        flag_map = {
            ("left", True): _MOUSEEVENTF_LEFTDOWN,
            ("left", False): _MOUSEEVENTF_LEFTUP,
            ("right", True): _MOUSEEVENTF_RIGHTDOWN,
            ("right", False): _MOUSEEVENTF_RIGHTUP,
            ("middle", True): _MOUSEEVENTF_MIDDLEDOWN,
            ("middle", False): _MOUSEEVENTF_MIDDLEUP,
        }
        flag = flag_map.get((btn, pressed))
        if flag:
            inp = INPUT()
            inp.type = _INPUT_MOUSE
            inp.mi = MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=flag, time=0, dwExtraInfo=0)
            _SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def move_mouse_rel(self, dx_float: float, dy_float: float) -> tuple[int, int]:
        with self._lock:
            self._res_x += float(dx_float)
            self._res_y += float(dy_float)
            ix = int(self._res_x)
            iy = int(self._res_y)
            self._res_x -= ix
            self._res_y -= iy
        if (ix != 0 or iy != 0) and self.enabled:
            inp = INPUT()
            inp.type = _INPUT_MOUSE
            inp.mi = MOUSEINPUT(dx=ix, dy=iy, mouseData=0, dwFlags=_MOUSEEVENTF_MOVE, time=0, dwExtraInfo=0)
            _SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        return ix, iy

    def set_mouse_button(self, btn: str, pressed: bool) -> None:
        pressed = bool(pressed)
        with self._lock:
            if self._mouse_down.get(btn, False) == pressed:
                return
            self._mouse_down[btn] = pressed
        self._emit_mouse_button(btn, pressed)

    def scroll_wheel(self, notch_delta: float) -> int:
        with self._lock:
            self._wheel_acc += float(notch_delta) * _WHEEL_DELTA
            ticks = int(self._wheel_acc)
            if abs(ticks) < 12:
                return 0
            self._wheel_acc -= ticks
        if self.enabled:
            inp = INPUT()
            inp.type = _INPUT_MOUSE
            inp.mi = MOUSEINPUT(
                dx=0,
                dy=0,
                mouseData=ticks & 0xFFFFFFFF,
                dwFlags=_MOUSEEVENTF_WHEEL,
                time=0,
                dwExtraInfo=0,
            )
            _SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        return ticks

    def tap_vk(self, vk_code: int) -> None:
        if not self.enabled:
            return
        arr = (INPUT * 2)()
        arr[0].type = _INPUT_KEYBOARD
        arr[0].ki = KEYBDINPUT(wVk=vk_code, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
        arr[1].type = _INPUT_KEYBOARD
        arr[1].ki = KEYBDINPUT(wVk=vk_code, wScan=0, dwFlags=_KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
        _SendInput(2, arr, ctypes.sizeof(INPUT))
