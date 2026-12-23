"""操作进度、动态 ETA 与取消。"""
from __future__ import annotations

import threading
import time

from .config import _noop


class OperationCancelled(Exception):
    """用户主动取消当前操作。"""


def check_cancel(cancel):
    if cancel is None:
        return
    if isinstance(cancel, threading.Event):
        cancelled = cancel.is_set()
    else:
        cancelled = bool(cancel)
    if cancelled:
        raise OperationCancelled("操作已取消")


def format_eta(seconds):
    if seconds is None:
        return ""
    seconds = max(0, int(round(seconds)))
    if seconds < 60:
        return f"{seconds} 秒"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} 分 {sec:02d} 秒"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} 小时 {minutes:02d} 分"


class RollingAverage:
    """最近若干次操作耗时的滚动平均（用于动态 ETA）。"""

    def __init__(self, default, window=8):
        self.default = float(default)
        self.window = max(1, int(window))
        self._samples = []

    def add(self, seconds):
        self._samples.append(max(0.0, float(seconds)))
        if len(self._samples) > self.window:
            self._samples.pop(0)

    @property
    def count(self):
        return len(self._samples)

    @property
    def value(self):
        if not self._samples:
            return self.default
        return sum(self._samples) / len(self._samples)


class ProgressReporter:
    """把阶段进度、ETA 以事件字典形式回调给 UI。"""

    def __init__(self, callback=None, log=_noop, default_add=0.6, default_delete=0.2):
        self.callback = callback
        self.log = log
        self.add_avg = RollingAverage(default_add, window=8)
        self.delete_avg = RollingAverage(default_delete, window=8)
        self.current = None
        self.started_at = time.time()

    def emit(self, stage, label, done, total, eta_seconds=None, message="", **extra):
        total = max(0, int(total))
        done = max(0, min(int(done), total)) if total else max(0, int(done))
        percent = (done / total * 100.0) if total else (100.0 if done else 0.0)
        event = {
            "stage": stage,
            "label": label,
            "done": done,
            "total": total,
            "percent": round(percent, 1),
            "eta_seconds": None if eta_seconds is None else round(max(0.0, float(eta_seconds)), 1),
            "eta_text": format_eta(eta_seconds) if eta_seconds is not None else "",
            "message": message,
            "ts": time.time(),
        }
        event.update(extra)
        self.current = event
        if self.callback:
            try:
                self.callback(event)
            except Exception:
                pass
        return event

    def elapsed(self):
        return time.time() - self.started_at
