"""配置、路径与持久化。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent
APP_DIR = CORE_DIR.parent
WORKSPACE = APP_DIR.parent
VERSION = "2.1.0"
MAX_IMAGE_BYTES = 25 * 1024 * 1024
# 早期闭环测试生成的渐变图，不应进入正式表情池。
EXCLUDED_POOL_MD5 = {"5a01c97483ddfb79bd702788d5d41eb7"}

DEFAULT_SETTINGS = {
    "interval_days": 3,
    "pick_count": 5,
    "auto_enabled": False,
    "history_count": 200,
    "selected_sources": [],
    "only_animated": True,
    "incremental_collect": False,
    "snowluma_dir": "",
}

FORMAT_EXT = {"JPEG": "jpg", "PNG": "png", "GIF": "gif", "WEBP": "webp", "BMP": "bmp"}

DATA_DIR = Path(os.environ.get("QQRM_DATA_DIR") or (APP_DIR / "data"))
SNAPSHOT_DIR = DATA_DIR / "snapshots"
POOL_DIR = DATA_DIR / "pool"
POOL_IMAGES = POOL_DIR / "images"
POOL_EXCLUDED_IMAGES = POOL_DIR / "excluded_images"
POOL_INDEX = POOL_DIR / "index.json"
SOURCE_STATE_FILE = POOL_DIR / "sources_state.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
STATE_FILE = DATA_DIR / "state.json"
OPS_DIR = DATA_DIR / "ops"


def set_data_dir(path):
    """切换数据目录（单元测试用）。"""
    global DATA_DIR, SNAPSHOT_DIR, POOL_DIR, POOL_IMAGES, POOL_EXCLUDED_IMAGES, POOL_INDEX
    global SOURCE_STATE_FILE, SETTINGS_FILE, STATE_FILE, OPS_DIR
    DATA_DIR = Path(path)
    SNAPSHOT_DIR = DATA_DIR / "snapshots"
    POOL_DIR = DATA_DIR / "pool"
    POOL_IMAGES = POOL_DIR / "images"
    POOL_EXCLUDED_IMAGES = POOL_DIR / "excluded_images"
    POOL_INDEX = POOL_DIR / "index.json"
    SOURCE_STATE_FILE = POOL_DIR / "sources_state.json"
    SETTINGS_FILE = DATA_DIR / "settings.json"
    STATE_FILE = DATA_DIR / "state.json"
    OPS_DIR = DATA_DIR / "ops"
    _ensure_dirs()


def _noop(_message):
    pass


def _ensure_dirs():
    for path in (DATA_DIR, SNAPSHOT_DIR, POOL_DIR, POOL_IMAGES, OPS_DIR):
        path.mkdir(parents=True, exist_ok=True)


def _atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def load_settings():
    _ensure_dirs()
    settings = dict(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        try:
            loaded = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                settings.update(loaded)
        except Exception:
            pass
    return settings


def save_settings(settings):
    _ensure_dirs()
    merged = dict(DEFAULT_SETTINGS)
    merged.update(settings or {})
    _atomic_json(SETTINGS_FILE, merged)
    return merged


def load_state():
    _ensure_dirs()
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_state(state):
    _ensure_dirs()
    _atomic_json(STATE_FILE, state)


def slug(text):
    text = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "_", str(text).strip())
    return text[:40] or "snapshot"


_slug = slug
