"""收藏快照与恢复：并发存档、MD5 差量恢复、最小排序、journal 续跑。"""
from __future__ import annotations

import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from . import bridge, config, favorites
from .config import _noop
from .progress import OperationCancelled, ProgressReporter, RollingAverage, check_cancel

DEFAULT_ADD_SECONDS = 0.6
DEFAULT_DELETE_SECONDS = 0.2
DEFAULT_ORDER_SECONDS = 0.4


def _snapshot_dirs():
    if not config.SNAPSHOT_DIR.exists():
        return []
    return [p for p in config.SNAPSHOT_DIR.iterdir() if p.is_dir() and (p / "favorites.json").exists()]


def list_snapshots():
    state = config.load_state()
    master = state.get("master_snapshot")
    result = []
    for path in _snapshot_dirs():
        try:
            favorites_data = json.loads((path / "favorites.json").read_text(encoding="utf-8"))
            meta = {}
            if (path / "meta.json").exists():
                meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
            missing = sum(
                1 for item in favorites_data.get("stickers", [])
                if not item.get("file") or not (path / item["file"]).exists()
            )
            result.append({
                "path": str(path),
                "name": path.name,
                "label": meta.get("label") or path.name,
                "created_at": favorites_data.get("created_at") or "",
                "count": len(favorites_data.get("ids", [])),
                "missing_files": missing,
                "is_master": os.path.normcase(str(path)) == os.path.normcase(str(master or "")),
            })
        except Exception:
            continue
    result.sort(key=lambda item: item["created_at"], reverse=True)
    return result


_slug = config.slug


def _write_file_atomic(path, data):
    tmp = path.with_name(path.name + f".part{os.getpid()}_{time.time_ns()}")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def create_snapshot(label="存档", make_master=False, log=_noop, progress=None, cancel=None, max_workers=8):
    status = bridge.ensure_bridge(log=log)
    reporter = progress if progress is not None else ProgressReporter(None, log=log)
    ids = favorites.fetch_ids(log)
    urls = favorites.fetch_urls(log)
    if len(ids) != len(urls):
        raise bridge.BridgeError("收藏 ID 数量与图片 URL 数量不一致")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = config.SNAPSHOT_DIR / f"{stamp}_{_slug(label)}"
    suffix = 2
    while target.exists():
        target = config.SNAPSHOT_DIR / f"{stamp}_{_slug(label)}_{suffix}"
        suffix += 1
    stickers_dir = target / "stickers"
    stickers_dir.mkdir(parents=True)

    total = len(ids)
    reporter.emit("fetch", "读取收藏列表", 1, 1, eta_seconds=None, message=f"共 {total} 个收藏")
    user_id = status.get("user_id")

    def prepare(index, emoji_id, url):
        check_cancel(cancel)
        parts = emoji_id.split("_")
        expected_md5 = parts[4].lower() if len(parts) > 4 else ""
        local_errors = []
        data = None
        source = ""
        local = bridge.find_local_emoji(expected_md5, user_id) if expected_md5 else None
        if local:
            try:
                data = local.read_bytes()
                source = "local_cache"
            except Exception as exc:
                local_errors.append(f"本地缓存读取失败 {emoji_id}: {exc}")
        if data is None and url:
            try:
                data = bridge.download_with_retry(url, retries=2, log=log)
                source = "url"
            except Exception as exc:
                local_errors.append(f"图片下载失败 {emoji_id}: {exc}")
        if data is None:
            local_errors.append(f"缺少图片 {emoji_id}")
            return index, {"emoji_id": emoji_id, "md5": expected_md5, "url": url, "file": "", "source": ""}, local_errors
        try:
            info = bridge.inspect_image(data)
        except Exception as exc:
            local_errors.append(f"图片校验失败 {emoji_id}: {exc}")
            return index, {"emoji_id": emoji_id, "md5": expected_md5, "url": url, "file": "", "source": ""}, local_errors
        md5 = bridge.md5_bytes(data)
        rel_file = f"stickers/{md5}.{info['ext']}"
        file_path = target / rel_file
        try:
            if not file_path.exists():
                _write_file_atomic(file_path, data)
        except Exception as exc:
            local_errors.append(f"写入快照图片失败 {emoji_id}: {exc}")
            return index, {"emoji_id": emoji_id, "md5": md5, "url": url, "file": "", "source": source}, local_errors
        sticker = {
            "emoji_id": emoji_id,
            "md5": md5,
            "url": url,
            "file": rel_file,
            "source": source,
            "width": info["width"],
            "height": info["height"],
            "format": info["format"],
        }
        return index, sticker, local_errors

    results = [None] * total
    warnings = []
    image_avg = RollingAverage(0.25, window=12)
    try:
        if total:
            workers = max(1, min(int(max_workers), total))
            with ThreadPoolExecutor(max_workers=workers) as pool_ex:
                futures = [
                    pool_ex.submit(prepare, index, emoji_id, url)
                    for index, (emoji_id, url) in enumerate(zip(ids, urls))
                ]
                done = 0
                for future in as_completed(futures):
                    check_cancel(cancel)
                    index, sticker, local_errors = future.result()
                    done += 1
                    results[index] = sticker
                    warnings.extend(local_errors)
                    remaining = total - done
                    reporter.emit("images", "存档收藏图片", done, total,
                                  eta_seconds=remaining * image_avg.value,
                                  message=f"存档图片 {done}/{total}")
                    if done % 10 == 0 or done == total:
                        log(f"存档图片 {done}/{total}")
                    image_avg.add(0.0)
    except OperationCancelled:
        shutil.rmtree(target, ignore_errors=True)
        raise
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise

    stickers = [item for item in results if item is not None]
    favorites_data = {
        "version": 2,
        "app_version": config.VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "label": label,
        "account": status,
        "ids": ids,
        "urls": urls,
        "stickers": stickers,
        "warnings": warnings,
    }
    config._atomic_json(target / "favorites.json", favorites_data)

    hashes = {}
    nt_dir = target / "nt_db"
    nt_dir.mkdir()
    db_dir = bridge._account_db_dir(user_id)
    for name in ("emoji.db", "emoji.db-wal"):
        src = db_dir / name if db_dir else None
        if not src or not src.exists():
            warnings.append(f"本地缓存不存在：{name}")
            continue
        try:
            copied = bridge.copy_locked_file(src, nt_dir / name)
            hashes[name] = bridge.md5_file(copied)
        except Exception as exc:
            warnings.append(f"数据库复制失败 {name}: {exc}")
    meta = {
        "label": label,
        "count": len(ids),
        "missing_images": sum(1 for item in stickers if not item.get("file")),
        "warnings": warnings,
        "hashes": hashes,
    }
    config._atomic_json(target / "meta.json", meta)
    state = config.load_state()
    if make_master or not state.get("master_snapshot") or not Path(state.get("master_snapshot", "")).exists():
        state["master_snapshot"] = str(target)
        config.save_state(state)
    log(f"收藏快照完成：{len(ids)} 个，缺失图片 {meta['missing_images']}，目录 {target}")
    reporter.emit("done", "存档完成", 1, 1, eta_seconds=0, message="存档完成")
    return {"path": str(target), "count": len(ids), "missing_images": meta["missing_images"], "warnings": warnings}


def ensure_master(log=_noop, progress=None, cancel=None):
    state = config.load_state()
    path = Path(state.get("master_snapshot", ""))
    if path.exists() and (path / "favorites.json").exists():
        return path
    result = create_snapshot("原始收藏", make_master=True, log=log, progress=progress, cancel=cancel)
    return Path(result["path"])


def prepare_snapshot_stickers(snapshot_dir, favorites_data, log=_noop, cancel=None, progress=None):
    prepared = []
    changed = False
    items = favorites_data.get("stickers", [])
    total = len(items)
    for index, item in enumerate(items, 1):
        check_cancel(cancel)
        rel = item.get("file") or ""
        path = snapshot_dir / rel if rel else None
        if path and path.exists():
            prepared.append((item, path))
            continue
        url = item.get("url")
        data = None
        if url:
            try:
                data = bridge.download_with_retry(url, retries=2, log=log)
                info = bridge.inspect_image(data)
                actual_md5 = bridge.md5_bytes(data)
                rel = f"stickers/{actual_md5}.{info['ext']}"
                path = snapshot_dir / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    _write_file_atomic(path, data)
                item["file"] = rel
                item["md5"] = actual_md5
                changed = True
                log(f"补下载快照图片 {actual_md5[:8]}")
            except Exception as exc:
                log(f"补下载失败 {item.get('emoji_id')}: {exc}")
        if path and path.exists():
            prepared.append((item, path))
        else:
            raise bridge.BridgeError("快照缺少图片文件且无法补下载：" + str(item.get("emoji_id")))
        if progress is not None and total:
            progress.emit("prepare", "准备快照图片", index, total, eta_seconds=None,
                          message=f"准备快照图片 {index}/{total}")
    if changed:
        config._atomic_json(snapshot_dir / "favorites.json", favorites_data)
    return prepared


_prepare_snapshot_stickers = prepare_snapshot_stickers


def restore_snapshot(snapshot_dir, log=_noop, progress=None, cancel=None, max_delete_workers=8):
    """恢复快照：删除多余 → 按顺序串行补缺 → 校验；只有顺序不一致时才做最小移动。"""
    snapshot_dir = Path(snapshot_dir)
    favorites_path = snapshot_dir / "favorites.json"
    if not favorites_path.exists():
        raise bridge.BridgeError("快照不存在：" + str(snapshot_dir))
    reporter = progress if progress is not None else ProgressReporter(None, log=log)
    data = json.loads(favorites_path.read_text(encoding="utf-8"))
    bridge.ensure_bridge(log=log)
    prepared = prepare_snapshot_stickers(snapshot_dir, data, log=log, cancel=cancel, progress=reporter)

    target_md5 = []
    file_by_md5 = {}
    seen = set()
    for item, path in prepared:
        md5 = str(item.get("md5") or "").upper() or bridge.md5_file(path).upper()
        if md5 in seen:
            raise bridge.BridgeError("快照内存在重复 MD5：" + md5)
        seen.add(md5)
        target_md5.append(md5)
        file_by_md5[md5] = (item, path)

    journal = favorites.find_incomplete_journal("restore", snapshot_dir)
    resumed = journal is not None
    if resumed:
        journal["resumed_at"] = datetime.now().isoformat(timespec="seconds")
        log(f"检测到未完成的恢复任务（{journal.get('id')}），继续补全 ...")
    else:
        journal = favorites.create_journal(
            "restore", snapshot=str(snapshot_dir), target_count=len(target_md5),
            phase="analyze", deleted=0, added=0, moves=0,
        )

    try:
        current_ids = favorites.fetch_ids(log)
        current_md5 = favorites.ids_md5(current_ids)
        extras_ids, missing_md5 = favorites.plan_restore_diff(current_ids, target_md5)
        log(f"开始恢复快照 {snapshot_dir.name}：目标 {len(target_md5)} 个；需删除多余 {len(extras_ids)} 个、补回 {len(missing_md5)} 个")
        reporter.emit(
            "analyze", "分析差量", 1, 1, eta_seconds=None,
            message=f"需删除 {len(extras_ids)} 个、补回 {len(missing_md5)} 个",
            extras=len(extras_ids), missing=len(missing_md5),
        )
        journal.update(phase="delete", total=len(target_md5), extras=len(extras_ids), missing=len(missing_md5))
        favorites.save_journal(journal)

        # 1) 并发删除多余收藏
        if extras_ids:
            delete_future_eta = len(extras_ids) * reporter.delete_avg.value + len(missing_md5) * reporter.add_avg.value
            favorites.delete_many(
                extras_ids, max_workers=max_delete_workers, log=log, progress=reporter,
                cancel=cancel, stage="delete", label="删除多余收藏",
                future_eta=len(missing_md5) * reporter.add_avg.value,
            )
            journal["deleted"] = len(extras_ids)
            favorites.save_journal(journal)

        # 2) 按快照顺序串行补回缺失（保持顺序 = 最终顺序，无需排序）
        added_ids = []
        if missing_md5:
            journal["phase"] = "add"
            favorites.save_journal(journal)
            total_add = len(missing_md5)
            for index, md5 in enumerate(missing_md5, 1):
                check_cancel(cancel)
                item, path = file_by_md5[md5]
                started = time.perf_counter()
                emoji_id = favorites.add_sticker(path, log=log)
                elapsed = time.perf_counter() - started
                reporter.add_avg.add(elapsed)
                added_ids.append(emoji_id)
                remaining = total_add - index
                eta = remaining * reporter.add_avg.value + DEFAULT_ORDER_SECONDS
                reporter.emit("add", "补回缺失收藏", index, total_add, eta_seconds=eta,
                              message=f"补回 {index}/{total_add}（{md5[:8]}）")
                if index % 10 == 0 or index == total_add:
                    log(f"补回收藏 {index}/{total_add}")
                journal["added"] = index
                favorites.save_journal(journal)

        # 3) 校验集合并按需最小移动修顺序
        current_ids = favorites.fetch_ids(log)
        current_md5 = favorites.ids_md5(current_ids)
        if sorted(current_md5) != sorted(target_md5):
            raise bridge.BridgeError(
                f"恢复后收藏集合不一致：期望 {len(target_md5)} 个，实际 {len(current_ids)} 个"
            )
        moves = 0
        if current_md5 != target_md5:
            suffix, kept = favorites.minimal_move_suffix(target_md5, current_md5)
            log(f"顺序不一致：保留 {kept} 个，需要移动 {len(suffix)} 个收藏重建顺序")
            journal["phase"] = "order"
            journal["order_total"] = len(suffix)
            favorites.save_journal(journal)
            id_by_md5 = {favorites.emoji_md5(eid): eid for eid in current_ids}
            total_moves = len(suffix)
            for index, md5 in enumerate(suffix, 1):
                check_cancel(cancel)
                emoji_id = id_by_md5.get(md5)
                if not emoji_id:
                    raise bridge.BridgeError("排序时找不到收藏：" + md5)
                favorites.move_sticker(emoji_id)
                moves += 1
                remaining = total_moves - index
                reporter.emit("order", "调整收藏顺序", index, total_moves,
                              eta_seconds=remaining * DEFAULT_ORDER_SECONDS,
                              message=f"调整顺序 {index}/{total_moves}")
                journal["moves"] = moves
                favorites.save_journal(journal)
            current_ids = favorites.fetch_ids(log)
            current_md5 = favorites.ids_md5(current_ids)
            if current_md5 != target_md5:
                raise bridge.BridgeError("恢复后顺序校验失败")

        state = config.load_state()
        now = datetime.now().isoformat(timespec="seconds")
        state["last_restore_at"] = now
        state["last_restore_snapshot"] = str(snapshot_dir)
        state["last_rotation_at"] = now
        config.save_state(state)
        favorites.finish_journal(journal, "completed")
        elapsed_total = reporter.elapsed()
        log(f"恢复完成：{len(current_ids)} 个，删除 {len(extras_ids)}、补回 {len(missing_md5)}、移动 {moves} 个，耗时 {elapsed_total:.1f}s")
        log("提示：若桌面 QQ 收藏面板未刷新，请关闭再打开收藏面板一次，桌面会从服务器重新同步。")
        reporter.emit("done", "恢复完成", 1, 1, eta_seconds=0,
                      message=f"完成：{len(current_ids)} 个（耗时 {elapsed_total:.1f}s）",
                      moves=moves, elapsed=round(elapsed_total, 1))
        return {
            "count": len(current_ids),
            "snapshot": str(snapshot_dir),
            "ids": current_ids,
            "deleted": len(extras_ids),
            "added": len(missing_md5),
            "moves": moves,
            "resumed": resumed,
            "elapsed": round(elapsed_total, 3),
        }
    except OperationCancelled as exc:
        favorites.finish_journal(journal, "cancelled", error=str(exc))
        log("恢复已取消；进度已保存，下次恢复同一快照会继续补全。")
        raise
    except Exception as exc:
        favorites.finish_journal(journal, "failed", error=str(exc))
        raise
