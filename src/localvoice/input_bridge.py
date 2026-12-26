"""Typed-text delivery into the application the user already focused.

Dictation ("write into whatever app I have open") uses:

1. Clipboard write of the transcript (``CF_UNICODETEXT``), then
2. ``SendInput`` of a Ctrl, V key sequence (paste), and optionally
3. A single Enter keypress when the user enabled auto-send.

This is indirect on purpose: the code never types arbitrary synthetic
characters, only a paste of locally produced text into the app the user is
already working in. Every Win32 call is wrapped so a missing desktop access
degrades to a helpful error instead of a crash.
"""

from __future__ import annotations

import sys
import time


class BridgeError(RuntimeError):
    """Raised when typed-text delivery cannot be performed safely."""


class TextInputBridge:
    """Abstract bridge; tests plug in fakes."""

    def focused_title(self) -> str:  # pragma: no cover - interface
        return ""

    def is_fake(self) -> bool:  # pragma: no cover - interface
        return False

    def paste_text(self, text: str) -> str:  # pragma: no cover - interface
        raise BridgeError("Text input is not available on this platform.")

    def press_enter(self) -> None:  # pragma: no cover - interface
        raise BridgeError("Text input is not available on this platform.")

    def focus_window(self, title_contains: str) -> bool:  # pragma: no cover
        return False

    def type_and_send(self, text: str, *, auto_enter: bool) -> str:
        """Paste ``text`` at the caret and optionally press Enter."""
        if not (text or "").strip():
            raise BridgeError("There was nothing to type.")
        title = self.paste_text(text)
        if auto_enter:
            self.press_enter()
        return title


class FakeBridge(TextInputBridge):
    """In-memory bridge used by tests and unavailable environments."""

    def __init__(self, *, focused: str = "Untitled - Notepad", fail: bool = False):
        self.focused = focused
        self.fail = fail
        self.paste_calls: list[str] = []
        self.enter_calls: list[int] = []
        self.focus_calls: list[str] = []

    def is_fake(self) -> bool:
        return True

    def focused_title(self) -> str:
        return self.focused

    def paste_text(self, text: str) -> str:
        if self.fail:
            raise BridgeError("Simulated paste failure for testing.")
        self.paste_calls.append(text)
        return self.focused

    def press_enter(self) -> None:
        self.enter_calls.append(time.monotonic())

    def focus_window(self, title_contains: str) -> bool:
        self.focus_calls.append(title_contains)
        return True


class WindowsBridge(TextInputBridge):  # pragma: no cover - real desktop only
    """Win32 focus/clipboard implementation via ctypes (no pywin32 needed)."""

    def focused_title(self) -> str:
        try:
            import ctypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return ""
            length = user32.GetWindowTextLengthW(hwnd)
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            return buffer.value or ""
        except Exception:
            return ""

    def paste_text(self, text: str) -> str:
        import ctypes

        if not (text or "").strip():
            raise BridgeError("There was nothing to paste.")
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        # Exact 64-bit prototypes: default return types are 32-bit c_int,
        # which would truncate clipboard pointers/handles and corrupt the
        # paste on x64 (GlobalLock returns a 64-bit pointer!).
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = ctypes.c_int
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.restype = ctypes.c_void_p
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]

        title = self.focused_title()
        CF_UNICODETEXT = 13
        GMEM_MOVEABLE = 0x0002
        size = (len(text) + 1) * 2

        for attempt in (0, 1):
            if user32.OpenClipboard(None):
                break
            time.sleep(0.05 * (attempt + 1))
        else:
            raise BridgeError(
                "The clipboard is locked by another application; try again."
            )
        allocated = None
        try:
            user32.EmptyClipboard()
            allocated = kernel32.GlobalAlloc(GMEM_MOVEABLE, ctypes.c_size_t(size))
            if not allocated:
                raise BridgeError("Could not allocate clipboard memory.")
            target = kernel32.GlobalLock(allocated)
            if not target:
                kernel32.GlobalFree(allocated)
                allocated = None
                raise BridgeError("Could not lock clipboard memory.")
            try:
                buffer = ctypes.create_unicode_buffer(text)
                ctypes.memmove(target, buffer, size)
            finally:
                kernel32.GlobalUnlock(allocated)
            if not user32.SetClipboardData(CF_UNICODETEXT, allocated):
                kernel32.GlobalFree(allocated)
                allocated = None
                raise BridgeError("Could not hand the text to Windows.")
            allocated = None  # The system owns the data now.
        finally:
            if allocated:
                kernel32.GlobalFree(allocated)
            user32.CloseClipboard()

        self._press([
            (0x11, False), (0x56, False), (0x56, True), (0x11, True),
        ])
        return title

    def press_enter(self) -> None:
        self._press([(0x0D, False), (0x0D, True)])

    def focus_window(self, title_contains: str) -> bool:
        import ctypes

        try:
            user32 = ctypes.windll.user32
            needle = (title_contains or "").casefold()
            if not needle:
                return False

            found: list[int] = []

            enum_proc = ctypes.WINFUNCTYPE(
                ctypes.c_ssize_t, ctypes.c_ssize_t, ctypes.c_ssize_t
            )

            @enum_proc
            def callback(hwnd: int, _lparam: int) -> bool:
                if user32.IsWindowVisible(hwnd) and not found:
                    length = user32.GetWindowTextLengthW(hwnd)
                    buff = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buff, length + 1)
                    if needle in buff.value.casefold():
                        found.append(hwnd)
                        return False
                return True

            user32.EnumWindows(callback, 0)
            if not found:
                return False
            hwnd = found[0]
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                time.sleep(0.06)
            # A brief ALT tap lets the process legitimately become foreground.
            self._press([(0x12, False), (0x12, True)])
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.08)
            return user32.GetForegroundWindow() == hwnd
        except Exception:
            return False

    def _press(self, strokes: list[tuple[int, bool]]) -> None:
        """Send an exact list of (vk, up) keyboard events in order."""
        import ctypes

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [
                ("wVk", ctypes.c_ushort),
                ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_uint),
                ("time", ctypes.c_uint),
                ("dwExtraInfo", ctypes.c_size_t),
            ]

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [
                ("dx", ctypes.c_long),
                ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_uint),
                ("dwFlags", ctypes.c_uint),
                ("time", ctypes.c_uint),
                ("dwExtraInfo", ctypes.c_size_t),
            ]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [
                ("uMsg", ctypes.c_uint),
                ("wParamL", ctypes.c_ushort),
                ("wParamH", ctypes.c_ushort),
            ]

        class INPUTUNION(ctypes.Union):
            _fields_ = [
                ("ki", KEYBDINPUT),
                ("mi", MOUSEINPUT),
                ("hi", HARDWAREINPUT),
            ]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", ctypes.c_uint), ("u", INPUTUNION)]

        def key_input(vk: int, up: bool) -> INPUT:
            packed = INPUT()
            packed.type = 1  # INPUT_KEYBOARD
            packed.u.ki = KEYBDINPUT(
                wVk=vk,
                wScan=0,
                dwFlags=2 if up else 0,  # KEYEVENTF_KEYUP
                time=0,
                dwExtraInfo=0,
            )
            return packed

        array = (INPUT * len(strokes))(*(key_input(vk, up) for vk, up in strokes))
        user32 = ctypes.windll.user32
        if user32.SendInput(len(strokes), array, ctypes.sizeof(INPUT)) == 0:
            raise BridgeError("Windows refused the paste keystroke.")


def default_bridge() -> TextInputBridge:
    """The bridge for the running platform; Windows gets the real one."""
    if sys.platform == "win32":
        try:
            return WindowsBridge()
        except Exception:
            return FakeBridge(fail=True)
    return FakeBridge()


__all__ = [
    "BridgeError",
    "FakeBridge",
    "TextInputBridge",
    "WindowsBridge",
    "default_bridge",
]
