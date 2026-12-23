"""随机全量替换（失败/取消自动回滚到原始快照）。"""
from __future__ import annotations

import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from PIL import Image

from . import bridge, config, favorites, pool as pool_mod, snapshots
from .config import _noop
from .progress import ProgressReporter, check_cancel


def rotate(pick_count=None, log=_noop, auto=False, progress=None, cancel=None, max_workers=8):
    bridge.ensure_bridge(log=log)
    settings = config.load_settings()
    reporter = progress if progress is not None else ProgressReporter(None, log=log)
    k = int(pick_count or settings.get("pick_count", 5))
    k = max(1, min(50, k))
    master = snapshots.ensure_master(log=log, cancel=cancel)
    pool_items = pool_mod.load_pool()
    if settings.get("only_animated", True):
        pool_items = [item for item in pool_items if pool_mod._record_is_sticker(item)]
    if len(pool_items) < k:
        hint = "个动画表情" if settings.get("only_animated", True) else "张"
        raise bridge.BridgeError(f"表情池只有 {len(pool_items)} {hint}，不够抽取 {k} 张；请先采集更多群/私聊里的动画表情")
    chosen = random.sample(pool_items, k)
    for item in chosen:
        try:
            with Image.open(item["path"]) as image:
                image.verify()
        except Exception as exc:
            raise bridge.BridgeError(f"表情池文件损坏 {item['md5']}: {exc}") from exc
    log("本次随机选中：" + " ".join(item["md5"][:8] for item in chosen))

    try:
        current_ids = favorites.fetch_ids(log)
        if current_ids:
            reporter.emit(
                "analyze", "准备替换", 0, len(current_ids) + k, eta_seconds=None,
                message=f"当前 {len(current_ids)} 个，将替换为 {k} 个",
            )
            favorites.delete_many(
                current_ids, max_workers=max_workers, log=log, progress=reporter, cancel=cancel,
                stage="delete", label="删除当前收藏", future_eta=k * reporter.add_avg.value,
            )

        def add_item(index, item):
            check_cancel(cancel)
            started = time.perf_counter()
            emoji_id = favorites.add_sticker(item["path"], log=log)
            return index, item, emoji_id, time.perf_counter() - started

        added = []
        if k:
            check_cancel(cancel)
            workers = max(1, min(int(max_workers), k))
            with ThreadPoolExecutor(max_workers=workers) as pool_ex:
                futures = [pool_ex.submit(add_item, i, item) for i, item in enumerate(chosen)]
                done = 0
                for future in as_completed(futures):
                    index, item, emoji_id, elapsed = future.result()
                    done += 1
                    reporter.add_avg.add(elapsed)
                    added.append({
                        "emoji_id": emoji_id,
                        "md5": item["md5"],
                        "source_type": item.get("source_type"),
                        "source_name": item.get("source_name"),
                    })
                    remaining = k - done
                    reporter.emit("add", "写入随机表情", done, k,
                                  eta_seconds=remaining * reporter.add_avg.value,
                                  message=f"写入新收藏 {done}/{k}")
                    if done % 5 == 0 or done == k:
                        log(f"写入新收藏 {done}/{k}")
        current = favorites.fetch_ids(log)
        if len(current) != k or set(current) != {item["emoji_id"] for item in added}:
            raise bridge.BridgeError("替换后收藏集合校验失败")
    except BaseException as exc:
        log(f"替换失败，尝试自动回滚到存档：{exc}")
        try:
            snapshots.restore_snapshot(master, log=log)
            log("已自动回滚到原始收藏")
        except Exception as rollback_exc:
            log(f"自动回滚失败：{rollback_exc}")
        raise

    state = config.load_state()
    now = datetime.now().isoformat(timespec="seconds")
    state["last_rotation_at"] = now
    state["last_selected"] = added
    state["last_rotation_snapshot"] = str(master)
    config.save_state(state)
    log(f"全量替换完成：{k} 个随机表情，原收藏已存档在 {master.name}")
    log("提示：若桌面 QQ 收藏面板未刷新，请关闭再打开收藏面板一次，桌面会从服务器重新同步。")
    reporter.emit("done", "替换完成", k, k, eta_seconds=0, message=f"已替换为 {k} 个随机表情")
    return {"count": k, "selected": added, "snapshot": str(master), "auto": auto, "rotated_at": now}


def random_pick(log=_noop):
    bridge.ensure_bridge(log=log)
    ids = favorites.fetch_ids(log)
    urls = favorites.fetch_urls(log)
    if not ids:
        raise bridge.BridgeError("当前收藏为空")
    url_map = {favorites.id_from_url(url): url for url in urls if favorites.id_from_url(url)}
    emoji_id = random.choice(ids)
    return {"emoji_id": emoji_id, "url": url_map.get(emoji_id, "")}
