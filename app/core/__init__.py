"""QQ 随机收藏表情核心后端包。

模块：
- config      路径、设置、状态
- progress    进度事件、动态 ETA、取消
- bridge      SnowLuma 检测/HTTP/公共工具
- favorites   收藏读写、差量计划、最小移动、journal
- pool        历史分页/增量采集、下载去重
- snapshots   并发存档、差量恢复
- rotate      随机替换与回滚
- schedule    定时轮换
"""
from __future__ import annotations

from . import bridge, config, favorites, pool, progress, schedule, snapshots
from .config import (
    APP_DIR, WORKSPACE, DATA_DIR, SNAPSHOT_DIR, POOL_DIR, POOL_IMAGES, POOL_EXCLUDED_IMAGES,
    POOL_INDEX, SOURCE_STATE_FILE, SETTINGS_FILE, STATE_FILE, OPS_DIR, VERSION,
    MAX_IMAGE_BYTES, EXCLUDED_POOL_MD5, DEFAULT_SETTINGS, FORMAT_EXT,
    _noop, _ensure_dirs, _atomic_json, _slug, slug,
    load_settings, save_settings, load_state, save_state,
)
from .bridge import (
    BridgeError, api_call, bridge_status, ensure_bridge, download_bytes, download_with_retry,
    inspect_image, md5_bytes, md5_file, copy_locked_file, find_local_emoji,
    _load_token, _port_open, _account_emoji_dirs, _account_db_dir,
    candidate_snowluma_dirs, detect_snowluma_dir, snowluma_dir,
)
from .progress import (
    OperationCancelled, ProgressReporter, RollingAverage, check_cancel, format_eta,
)
from .favorites import (
    ID_FROM_URL, id_from_url, emoji_md5, ids_md5, fetch_ids, fetch_urls,
    add_sticker, _add_sticker, delete_sticker, delete_many, delete_all_favorites,
    move_sticker, apply_order, plan_restore_diff, minimal_move_suffix,
    create_journal, save_journal, finish_journal, find_incomplete_journal, list_incomplete_ops,
)
from .pool import (
    STICKER_SEGMENT_TYPES, STICKER_SUMMARY, HISTORY_PAGE_SIZE,
    _safe_int, _is_sticker_image, _record_is_sticker, _extract_image_candidates,
    _load_pool_index, load_pool, _prune_non_sticker_items, get_sources,
    fetch_source_messages, collect_pool, _load_sources_state,
)
from .snapshots import (
    create_snapshot, _snapshot_dirs, list_snapshots, ensure_master,
    prepare_snapshot_stickers, _prepare_snapshot_stickers, restore_snapshot,
)
from .rotate import rotate, random_pick
from .schedule import next_rotation_time, rotation_due


def summary(log=_noop):
    status = bridge.ensure_bridge(log=log)
    ids = favorites.fetch_ids(log)
    pool_items = pool.load_pool()
    snapshots_list = snapshots.list_snapshots()
    settings = config.load_settings()
    state = config.load_state()
    due, next_time = schedule.rotation_due()
    return {
        "account": status,
        "favorites": len(ids),
        "pool": len(pool_items),
        "snapshots": len(snapshots_list),
        "master_snapshot": state.get("master_snapshot"),
        "settings": settings,
        "next_rotation": next_time.isoformat(timespec="seconds") if next_time else None,
        "due": due,
        "last_rotation_at": state.get("last_rotation_at"),
        "incomplete_ops": len(favorites.list_incomplete_ops()),
    }
