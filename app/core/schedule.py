"""定时轮换判断。"""
from __future__ import annotations

from datetime import datetime, timedelta

from . import config


def next_rotation_time():
    settings = config.load_settings()
    if not settings.get("auto_enabled"):
        return None
    state = config.load_state()
    last = state.get("last_rotation_at")
    interval = max(1, int(settings.get("interval_days", 3)))
    if last:
        try:
            return datetime.fromisoformat(last) + timedelta(days=interval)
        except Exception:
            pass
    return datetime.now()


def rotation_due():
    next_time = next_rotation_time()
    if next_time is None:
        return False, None
    return datetime.now() >= next_time, next_time
