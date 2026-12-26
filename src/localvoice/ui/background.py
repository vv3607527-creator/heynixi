"""Run cancellable work without retaining references to destroyed Qt objects."""

from queue import Empty, SimpleQueue
from threading import Event, Thread
from PySide6.QtCore import QObject, QTimer, Signal


class Background(QObject):
    success = Signal(object)
    failure = Signal(str)
    progress = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.timer = QTimer(self, interval=90)
        self.timer.timeout.connect(self._check)
        self.abort = Event()

    @property
    def active(self):
        return self.timer.isActive()

    def cancel(self):
        self.abort.set()
        self.timer.stop()

    def start(self, fn):
        self.cancel()
        self.queue = q = SimpleQueue()
        self.abort = event = Event()

        def work():
            try:
                result = fn(lambda t: q.put(("progress", str(t))), event)
                q.put(("success", result))
            except Exception as exc:
                q.put(("failure", str(exc)))

        Thread(target=work, daemon=True).start()
        self.timer.start()

    def _check(self):
        last = None
        while True:
            try:
                kind, result = self.queue.get_nowait()
            except Empty:
                if last is not None:
                    self.progress.emit(last)
                return
            if kind == "progress":
                last = result
            else:
                self.timer.stop()
                getattr(self, kind).emit(result)
                return
