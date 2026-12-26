"""OS-level input driver: real SendInput mouse/keyboard (trusted events) for the
Roblox login + PerimeterX hold challenge. Coordinates are physical screen pixels.
Steps are logged to JSON so the caller can attach labels.
"""
import ctypes
import ctypes.wintypes as wt
import json
import time

user32 = ctypes.windll.user32
user32.SetProcessDPIAware()

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 2
MOUSEEVENTF_MOVE = 1
MOUSEEVENTF_LEFTDOWN = 2
MOUSEEVENTF_LEFTUP = 4
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_void_p)]

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_void_p)]

class _I(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _I)]

def _send(inp):
    return user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

def move_abs(x, y, steps=1, dur=0.15):
    sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    for i in range(1, steps + 1):
        nx = x
        ny = y
        inp = INPUT(type=INPUT_MOUSE, u=_I(mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, time=0, dwExtraInfo=None)))
        # SendInput absolute coordinates are 0..65535 normalized
        inp.u.mi.dx = int(nx * 65535 / max(1, sw - 1))
        inp.u.mi.dy = int(ny * 65535 / max(1, sh - 1))
        _send(inp)
        time.sleep(dur / max(1, steps))

def down():
    inp = INPUT(type=INPUT_MOUSE, u=_I(mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=MOUSEEVENTF_LEFTDOWN, time=0, dwExtraInfo=None)))
    _send(inp)

def up():
    inp = INPUT(type=INPUT_MOUSE, u=_I(mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=MOUSEEVENTF_LEFTUP, time=0, dwExtraInfo=None)))
    _send(inp)

def click(x, y, hold_ms=60):
    move_abs(x, y, steps=8, dur=0.12)
    time.sleep(0.05)
    down(); time.sleep(hold_ms / 1000.0); up()

def key(vk, up_flag=False):
    inp = INPUT(type=INPUT_KEYBOARD, u=_I(ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP if up_flag else 0, time=0, dwExtraInfo=None)))
    _send(inp)

def type_text(s):
    for ch in s:
        vk = user32.VkKeyScanW(ord(ch)) & 0xFF
        shift = (user32.VkKeyScanW(ord(ch)) >> 8) & 1
        if shift: key(0x10)
        key(vk); time.sleep(0.01); key(vk, True)
        if shift: key(0x10, True)
        time.sleep(0.012)

def drag_hold(x, y, hold_s, jitter=0.0):
    move_abs(x, y, steps=14, dur=0.22)
    time.sleep(0.08)
    t0 = time.time(); down()
    while time.time() - t0 < hold_s:
        time.sleep(0.03)
        if jitter:
            move_abs(x, y, steps=1, dur=0.0)
    el = int((time.time() - t0) * 1000)
    up()
    return el

if __name__ == "__main__":
    print(json.dumps({"screen": [user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)]}))
