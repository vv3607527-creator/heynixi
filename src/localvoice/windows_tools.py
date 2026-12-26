"""Optional Windows integrations. No eager device access or system changes."""

import ctypes as ct
from ctypes import wintypes as wt
import sys


def foreground():
    if sys.platform != "win32":
        return None
    user = ct.windll.user32
    user.GetForegroundWindow.restype = wt.HWND
    hwnd = user.GetForegroundWindow()
    pid = wt.DWORD()
    user.GetWindowThreadProcessId(wt.HWND(hwnd), ct.byref(pid))
    import os

    return hwnd if pid.value and pid.value != os.getpid() else None


def brightness(value=None):
    if sys.platform != "win32":
        return None
    try:
        from comtypes.client import CreateObject

        locator = CreateObject("WbemScripting.SWbemLocator", dynamic=True)
        service = locator.ConnectServer(".", r"root\WMI")
        if value is None:
            for d in service.ExecQuery(
                "SELECT CurrentBrightness FROM WmiMonitorBrightness WHERE Active=TRUE"
            ):
                return int(d.CurrentBrightness)
        elif 1 <= value <= 100:
            for d in service.ExecQuery("SELECT * FROM WmiMonitorBrightnessMethods WHERE Active=TRUE"):
                d.WmiSetBrightness(0, value)
                return True
    except Exception:
        pass
    return None


class VoiceOutput:
    def __init__(self):
        self.speaker = None
        self.channels = []

    def stop(self):
        if sys.platform != "win32":
            return
        try:
            if self.speaker:
                self.speaker.Speak("", 19)
            if getattr(self, "wav", False):
                import winsound

                winsound.PlaySound(None, 0)
                self.wav = False
        except Exception:
            pass

    def say(self, style, text, root, success=True):
        if sys.platform != "win32" or style == "Silent":
            return
        if style == "Recorded voice":
            import winsound

            path = root / ("done.wav" if success else "error.wav")
            if path.is_file():
                winsound.PlaySound(
                    str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
                )
                self.wav = True
            return
        from comtypes.client import CreateObject

        if self.speaker is None:
            self.speaker = CreateObject("SAPI.SpVoice", dynamic=True)
        # Asynchronous, purge queued speech, literal plain text (no XML).
        self.speaker.Speak(str(text)[:280], 19)

    def duck(self):
        self.restore()
        if sys.platform != "win32":
            return
        try:
            from pycaw.pycaw import AudioUtilities

            for session in AudioUtilities.GetAllSessions():
                if session.ProcessId and session.State == 1:
                    channel = session.SimpleAudioVolume
                    value = channel.GetMasterVolume()
                    if value > 0.08:
                        channel.SetMasterVolume(value * 0.3, None)
                        self.channels.append((channel, value))
        except Exception:
            self.restore()

    def restore(self):
        for channel, level in self.channels:
            try:
                if abs(channel.GetMasterVolume() - level * 0.3) < 0.001:
                    channel.SetMasterVolume(level, None)
            except Exception:
                pass
        self.channels.clear()


class Power(ct.Structure):
    _fields_ = [
        ("ac", ct.c_ubyte),
        ("flags", ct.c_ubyte),
        ("percent", ct.c_ubyte),
        ("system", ct.c_ubyte),
        ("remaining", wt.DWORD),
        ("full", wt.DWORD),
    ]


def system_status():
    if sys.platform != "win32":
        return {}
    user = ct.windll.user32
    power = Power()
    values = {"Caps Lock": "On" if user.GetKeyState(0x14) & 1 else "Off"}
    if ct.windll.kernel32.GetSystemPowerStatus(ct.byref(power)) and power.ac < 2:
        values["Power"] = "Plugged in" if power.ac else "On battery"
    thread = user.GetWindowThreadProcessId(user.GetForegroundWindow(), None)
    lang = user.GetKeyboardLayout(thread) & 0xFFFF
    lang_name = ct.create_unicode_buffer(90)
    if ct.windll.kernel32.LCIDToLocaleName(lang, lang_name, 90, 0):
        values["Keyboard"] = lang_name.value
    try:
        from pycaw.pycaw import AudioUtilities

        device = AudioUtilities.GetSpeakers()
        values["Audio"] = device.FriendlyName
        endpoint = device.EndpointVolume
        values["Volume"] = (
            "Muted" if endpoint.GetMute() else f"{round(endpoint.GetMasterVolumeLevelScalar() * 100)}%"
        )
    except Exception:
        pass
    return values


def navigate(action, bridge):
    if sys.platform != "win32" or not hasattr(bridge, "_press") or not bridge.focused_title():
        raise ValueError("Focus the target window first.")
    combos = {
        "scroll all the way down": [0x11, 0x23],
        "scroll all the way up": [0x11, 0x24],
        "scroll down": [0x22],
        "scroll up": [0x21],
        "click the search box": [0x11, 0x46],
    }
    codes = combos[action]
    if action == "click the search box":
        # Prefer an actual accessible search field to the app's Find shortcut.
        try:
            from comtypes.client import CreateObject

            api = CreateObject("UIAutomationClient.CUIAutomation")
            target = api.ElementFromHandle(ct.windll.user32.GetForegroundWindow())
            fields = target.FindAll(4, api.CreatePropertyCondition(30003, 50004))
            for i in range(min(100, fields.Length)):
                field = fields.GetElement(i)
                if not field.CurrentIsOffscreen and "search" in field.CurrentName.lower():
                    field.SetFocus()
                    return "Focused search"
        except Exception:
            pass
    bridge._press([(k, False) for k in codes] + [(k, True) for k in reversed(codes)])
    return "Opened Find" if action == "click the search box" else "Scrolled"


def close_window(app):
    """Locate an exact executable match. Ask Windows to close it normally, never kill it."""
    from pathlib import Path

    if sys.platform != "win32":
        return None
    user, kernel = ct.windll.user32, ct.windll.kernel32
    kernel.OpenProcess.restype = wt.HANDLE
    matches = []

    @ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def check(id, _):
        hwnd = wt.HWND(id)
        if not user.IsWindowVisible(hwnd):
            return True
        pid = wt.DWORD()
        user.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return True
        path = ct.create_unicode_buffer(4096)
        size = wt.DWORD(len(path))
        try:
            if kernel.QueryFullProcessImageNameW(wt.HANDLE(handle), 0, path, ct.byref(size)):
                expected = Path(app.executable)
                match = (
                    Path(path.value) == expected
                    if expected.is_absolute()
                    else Path(path.value).name.lower() == expected.name.lower()
                )
                if match and user.GetWindowTextLengthW(hwnd):
                    matches.append((hwnd, pid.value))
        finally:
            kernel.CloseHandle(wt.HANDLE(handle))
        return not matches

    user.EnumWindows(check, 0)
    return matches[0] if matches else None


def request_close(target):
    hwnd, expected = target
    pid = wt.DWORD()
    user = ct.windll.user32
    user.GetWindowThreadProcessId(hwnd, ct.byref(pid))
    if pid.value != expected or not user.PostMessageW(hwnd, 0x10, 0, 0):
        raise ValueError("Could not request closing this window.")


def closed(target):
    pid = wt.DWORD()
    ct.windll.user32.GetWindowThreadProcessId(target[0], ct.byref(pid))
    return pid.value != target[1]
