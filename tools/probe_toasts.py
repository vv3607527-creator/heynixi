"""Print the newest toast message per watched app on the live desktop.

Uses the real wpndatabase copy path exactly like production code, so this
proves :func:`localvoice.toasts.read_recent_toasts` works on this machine.
"""
from __future__ import annotations

import time

from localvoice.toasts import read_recent_toasts

WATCH = ["WhatsApp", "Slack", "Microsoft Teams", "Telegram", "Outlook"]

start = time.perf_counter()
toasts = read_recent_toasts(WATCH, max_age_s=48 * 3600)
elapsed = (time.perf_counter() - start) * 1000

print(f"read_recent_toasts({WATCH}) -> {len(toasts)} app(s) in {elapsed:.0f} ms")
for app, info in sorted(toasts.items()):
    print("=" * 70)
    print(
        f"app={app!r} label={info.app_label!r} "
        f"at={info.at and time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(info.at))}"
    )
    print(f"channel={info.channel!r}")
    print(f"sender={info.sender!r}")
    print(f"body={info.body[:200]!r}")
