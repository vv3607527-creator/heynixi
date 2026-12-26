"""System-wide hotkeys for Nixi (LocalVoice).

The documented triggers are:

* Right Ctrl        -> toggle voice **command** capture ("open WhatsApp…")
* Right Alt         -> toggle **dictation** capture into the focused app
* Right Alt + F9    -> same dictation trigger (a held Right Alt suppresses F9)
* F9 (alone)        -> open/bring forward the **history** window

The Windows hook thread only records events; all real work happens on the Qt
main thread. Repeats and stray auto-repeat events are filtered by keeping the
physical up/down state here.

On non-Windows systems (and in unit tests) the hook is unavailable and simply
reports a reason. The pure routing logic lives in :class:`HotkeyRouter` and is
fully covered by tests.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
from dataclasses import dataclass

VK_RCONTROL = 0xA3
VK_RMENU = 0xA5
VK_MENU = 0x12
VK_F9 = 0x78
LLKHF_EXTENDED = 0x01

MODE_COMMAND = "command"
MODE_DICTATION = "dictation"
MODE_HISTORY = "history"
MODE_RELEASE = "release"
MODE_CONTINUE = "continue"

REOPEN_GUARD_SECONDS = 0.8


@dataclass
class HotkeyEvent:
    mode: str  # MODE_COMMAND / MODE_DICTATION / MODE_HISTORY
    monotonic: float = 0.0


class HotkeyRouter:
    """Turns physical key events into hotkey events.

    Rules:

    * Right Control key press -> dictation-style single "command" toggle.
    * Right Alt press -> "dictation" toggle (when ``plain_right_alt`` is on).
    * F9 press with Right Alt held -> also "dictation" (never history).
    * F9 press without Right Alt -> "history".
    * Key repeats are ignored (the caller detects them from physical state).
    * A second toggle within ``guard_seconds`` is skipped, so pressing
      Right Alt and then F9 stays one activation.
    """

    def __init__(
        self,
        *,
        plain_right_alt: bool = True,
        guard_seconds: float = REOPEN_GUARD_SECONDS,
    ):
        self.plain_right_alt = plain_right_alt
        self._right_menu_down = False
        self._guard_seconds = guard_seconds
        self._last_event_at = -1e9
        self._held = {}
        self._last_tap = -1e9

    @property
    def right_menu_down(self) -> bool:
        return self._right_menu_down

    def push(
        self,
        vk_code: int,
        *,
        is_down: bool,
        extended: bool = False,
        is_repeat: bool = False,
        at: float | None = None,
    ) -> list[HotkeyEvent]:
        if is_repeat:
            return []
        now = at if at is not None else time.monotonic()
        events: list[HotkeyEvent] = []
        right_menu = vk_code == VK_RMENU or (vk_code == VK_MENU and extended)

        if is_down:
            if right_menu:
                self._right_menu_down = True
                if self.plain_right_alt and not self._guarded(now):
                    self._last_event_at = now
                    events.append(HotkeyEvent(MODE_DICTATION, now))
            elif vk_code == VK_RCONTROL:
                if now - self._last_tap < .38:
                    self._last_tap = -1e9
                    self._last_event_at = now
                    events.append(HotkeyEvent(MODE_CONTINUE, now))
                elif not self._guarded(now):
                    self._last_event_at = now
                    events.append(HotkeyEvent(MODE_COMMAND, now))
            elif vk_code == VK_F9:
                if self._right_menu_down:
                    # Right Alt + F9: the plain Right Alt press already acted.
                    self._last_event_at = now
                elif not self._guarded(now):
                    # F9 moments after a Right Alt activation is the tail of
                    # that same combo, not a fresh history request.
                    self._last_event_at = now
                    events.append(HotkeyEvent(MODE_HISTORY, now))
            if events and events[0].mode in (MODE_COMMAND, MODE_DICTATION):
                self._held[vk_code] = now
        else:
            if right_menu:
                self._right_menu_down = False
            started = self._held.pop(vk_code, None)
            if started is not None:
                if now - started >= .4:
                    events.append(HotkeyEvent(MODE_RELEASE, now))
                    self._last_event_at = -1e9
                elif vk_code == VK_RCONTROL:
                    self._last_tap = started
        return events

    def _guarded(self, now: float) -> bool:
        return (now - self._last_event_at) < self._guard_seconds


class HotkeyFeed:
    """Thread-safe queue of hotkey events produced by the hook thread."""

    def __init__(self) -> None:
        self._queue: queue.Queue[HotkeyEvent] = queue.Queue()
        self._down_keys: set[int] = set()

    def put(self, event: HotkeyEvent) -> None:
        self._queue.put(event)

    def drain(self) -> list[HotkeyEvent]:
        events: list[HotkeyEvent] = []
        while True:
            try:
                events.append(self._queue.get_nowait())
            except queue.Empty:
                return events

    def offer_key(
        self, vk_code: int, *, is_down: bool, extended: bool, **kwargs: object
    ) -> list[HotkeyEvent]:
        """Feed one physical key event, filtering auto-repeats.

        The physical state lives here so repeats are detected even though the
        low-level hook does not mark them.
        """
        if is_down:
            if vk_code in self._down_keys:
                return []  # auto-repeat
            self._down_keys.add(vk_code)
        else:
            self._down_keys.discard(vk_code)
        return self._router_push(
            vk_code, is_down=is_down, extended=extended, **kwargs
        )

    def attach(self, router: HotkeyRouter) -> None:
        self._router = router

    def _router_push(
        self, vk_code: int, *, is_down: bool, extended: bool, **kwargs: object
    ) -> list[HotkeyEvent]:
        router = getattr(self, "_router", None)
        if router is None:
            return []
        return router.push(
            vk_code, is_down=is_down, extended=extended, **kwargs
        )


class _LowLevelHookThread(threading.Thread):
    """Windows WH_KEYBOARD_LL hook with a small message pump."""

    def __init__(self, feed: HotkeyFeed, router: HotkeyRouter):
        super().__init__(daemon=True, name="localvoice-hotkeys")
        self.feed = feed
        self.router = router
        self.stop_requested = threading.Event()

    def run(self) -> None:  # pragma: no cover - needs a real desktop session
        import ctypes
        import ctypes.wintypes as wt

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class KbdStruct(ctypes.Structure):
            _fields_ = [
                ("vkCode", ctypes.c_uint),
                ("scanCode", ctypes.c_uint),
                ("flags", ctypes.c_uint),
                ("time", ctypes.c_uint),
                ("dwExtraInfo", ctypes.c_size_t),
            ]

        LRESULT = ctypes.c_ssize_t
        hook_proc = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
        feed = self.feed

        # Exact 64-bit prototypes: hook/instance handles are pointer-sized;
        # default c_int restypes would truncate them on x64.
        kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int, hook_proc, ctypes.c_void_p, ctypes.c_uint
        ]
        user32.UnhookWindowsHookEx.restype = ctypes.c_int
        user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        user32.CallNextHookEx.restype = LRESULT
        user32.CallNextHookEx.argtypes = [
            ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM
        ]
        user32.GetMessageW.restype = ctypes.c_int
        user32.GetMessageW.argtypes = [
            ctypes.POINTER(wt.MSG), ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint
        ]

        def handle_event(vk: int, extended: bool, is_down: bool) -> None:
            for event in feed.offer_key(
                vk, is_down=is_down, extended=extended
            ):
                feed.put(event)

        @hook_proc
        def _callback(code: int, wparam: int, lparam: int) -> LRESULT:
            try:
                if code >= 0:
                    message = wparam & 0xFFFFFFFF
                    if message in (0x0100, 0x0104):  # WM_KEYDOWN / WM_SYSKEYDOWN
                        struct = ctypes.cast(
                            lparam, ctypes.POINTER(KbdStruct)
                        ).contents
                        extended = bool(struct.flags & LLKHF_EXTENDED)
                        handle_event(
                            struct.vkCode & 0x1FF, extended, True
                        )
                    elif message in (0x0101, 0x0105):  # WM_KEYUP / WM_SYSKEYUP
                        struct = ctypes.cast(
                            lparam, ctypes.POINTER(KbdStruct)
                        ).contents
                        extended = bool(struct.flags & LLKHF_EXTENDED)
                        handle_event(
                            struct.vkCode & 0x1FF, extended, False
                        )
            except Exception:
                pass  # never break the user's keystrokes because of our hook
            return user32.CallNextHookEx(None, code, wparam, lparam)

        module_handle = kernel32.GetModuleHandleW(None)
        hook_handle = user32.SetWindowsHookExW(13, _callback, module_handle, 0)
        if not hook_handle:  # WH_KEYBOARD_LL refused; degrade gracefully
            return

        try:
            msg = wt.MSG()
            while not self.stop_requested.is_set():
                # GetMessage blocks; dinner from the waiting thread is fine
                # because stop_requested is checked after each wake-up.
                result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if result <= 0:
                    break
                if msg.message == 0x0016:  # custom wake signal
                    continue
        finally:
            user32.UnhookWindowsHookEx(hook_handle)


def _has_input_desktop() -> bool:  # pragma: no cover - real desktop only
    """True only when an interactive input desktop is attached.

    Services, SSH sessions, and offscreen CI have no input desktop; installing
    a keyboard hook there is useless at best.
    """
    try:
        import ctypes

        user32 = ctypes.windll.user32
        DESKTOP_READOBJECTS = 0x1
        # The export is ``OpenInputDesktop`` only (it takes no strings, so
        # there is no W variant; calling a bogus name raises AttributeError).
        getter = getattr(user32, "OpenInputDesktop", None)
        if getter is None:
            getter = getattr(user32, "OpenInputDesktopW", None)
        if getter is None:
            return False
        desktop = getter(0, False, DESKTOP_READOBJECTS)
        if not desktop:
            return False
        user32.CloseDesktop(desktop)
        return True
    except Exception:
        return False


class HotkeyListener:
    """Owns the hook thread lifecycle for a session."""

    def __init__(self, config: object | None = None):
        self.router = HotkeyRouter()
        self.feed = HotkeyFeed()
        self.feed.attach(self.router)
        self.thread: _LowLevelHookThread | None = None
        self.detail = "Hotkeys were not started."

    @property
    def available(self) -> bool:
        return self.thread is not None

    def start(
        self,
        *,
        enabled: bool = True,
        plain_right_alt: bool = True,
    ) -> "HotkeyFeed":
        self.router.plain_right_alt = plain_right_alt
        if not enabled:
            self.detail = "Global hotkeys are disabled in Settings."
            return self.feed
        if os.environ.get("LOCALVOICE_DISABLE_HOTKEYS", "").strip() not in ("", "0"):
            self.detail = (
                "Global hotkeys are disabled in this environment "
                "(LOCALVOICE_DISABLE_HOTKEYS); in-app shortcuts remain."
            )
            return self.feed
        if sys.platform != "win32":
            self.detail = (
                "Global hotkeys work on Windows only. In-app shortcuts keep working."
            )
            return self.feed
        if not _has_input_desktop():
            self.detail = (
                "No interactive desktop is attached, so global hotkeys stay off "
                "here. They will work in your normal desktop session."
            )
            return self.feed
        try:
            self.thread = _LowLevelHookThread(self.feed, self.router)
            self.thread.start()
            self.detail = (
                "Global hotkeys are active: Right Ctrl = command voice, "
                "Right Alt (+ F9) = dictation, F9 = history."
            )
        except Exception as exc:  # pragma: no cover - desktop-injection edge
            self.thread = None
            self.detail = f"Global hotkeys could not start: {exc}"
        return self.feed

    def set_plain_right_alt(self, enabled: bool) -> None:
        self.router.plain_right_alt = enabled

    def stop(self) -> None:
        thread = self.thread
        self.thread = None
        if thread is not None:  # pragma: no cover - real desktop only
            thread.stop_requested.set()
            # Post WM_QUIT through the user32 (best effort). The thread is a
            # daemon, so the process exit is never blocked either way.
            try:
                import ctypes

                ctypes.windll.user32.PostThreadMessageW(
                    thread.ident, 0x0012, 0, 0  # WM_QUIT
                )
            except Exception:
                pass


__all__ = [
    "HotkeyEvent",
    "HotkeyFeed",
    "HotkeyListener",
    "HotkeyRouter",
    "MODE_COMMAND",
    "MODE_DICTATION",
    "MODE_HISTORY",
    "VK_F9",
    "VK_MENU",
    "VK_RCONTROL",
    "VK_RMENU",
]
