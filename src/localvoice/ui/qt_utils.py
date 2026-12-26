"""Small Qt helper utilities shared across the UI.

``WeakShot`` exists because ``QTimer.singleShot(ms, bound_method)`` keeps the
receiver object alive until the timer fires — and if the receiver is a
top-level, Python-owned widget (like MainWindow), the window outlives its
``del``/``close()`` and is then destroyed around QApplication teardown, which
crashes the process nondeterministically (0xC0000409 / 0xC0000005).

Holding a *weak* reference means a closed window is deleted on schedule and
any pending single-shot simply becomes a no-op.
"""

from __future__ import annotations

import weakref
from typing import Any


class WeakShot:
    """singleShot callback that does not keep the target Qt object alive."""

    __slots__ = ("_ref", "_name", "_args")

    def __init__(self, obj: Any, name: str, *args: Any) -> None:
        self._ref = weakref.ref(obj)
        self._name = name
        self._args = args

    def __call__(self) -> None:
        obj = self._ref()
        if obj is None:
            return
        getattr(obj, self._name)(*self._args)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        obj = self._ref()
        state = "dead" if obj is None else "alive"
        return f"WeakShot({state}, {self._name})"


__all__ = ["WeakShot"]
