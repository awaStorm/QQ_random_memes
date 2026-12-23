"""表情池采集：群/私聊历史分页与增量扫描、动画表情筛选、并发下载去重。"""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from . import bridge, config
from .config import _noop
from .progress import OperationCancelled, ProgressReporter, RollingAverage, check_cancel

STICKER_SEGMENT_TYPES = {"mface", "marketface"}
STICKER_SUMMARY = "[动画表情]"
HISTORY_PAGE_SIZE = 200        # QQ 服务端单次历史消息上限（实测 200）
INCREMENTAL_MAX_PAGES = 5      # 增量扫描最多翻 5 页（1000 条新消息）


def _safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_sticker_image(data):
    """QQ 聊天里的「动画表情」：image + sub_type=1 或 summary=[动画表情]。"""
    if _safe_int(data.get("sub_type"), 0) == 1:
        return True
    return str(data.get("summary") or "") == STICKER_SUMMARY


def _record_is_sticker(record):
    if isinstance(record, dict) and "is_animated" in record:
        return bool(record.get("is_animated"))
    return _is_sticker_image(record or {})


def _extract_image_candidates(messages, source, only_animated=True):
    candidates = []
    skipped_images = 0
    seen = set()
    for message in messages or []:
        segments = message.get("message") if isinstance(message, dict) else None
        if not isinstance(segments, list):
            continue
        for segment in segments:
            if not isinstance(segment, dict):
                continue
            seg_type = segment.get("type")
            if seg_type != "image" and seg_type not in STICKER_SEGMENT_TYPES:
                continue
            data = segment.get("data") or {}
            url = data.get("url")
            if not url:
                continue
            is_sticker = seg_type in STICKER_SEGMENT_TYPES or _is_sticker_image(data)
            if only_animated and not is_sticker:
                skipped_images += 1
                continue
            file_name = data.get("file") or data.get("emoji_id") or ""
            key = file_name or url
            if key in seen:
                continue
            seen.add(key)
            candidates.append({
                "url": url,
                "file_name": file_name,
                "sub_type": 1 if is_sticker else _safe_int(data.get("sub_type"), 0),
                "summary": data.get("summary") or (STICKER_SUMMARY if is_sticker else "[图片]"),
                "is_animated": bool(is_sticker),
                "source": source,
            })
    return candidates, skipped_images


# ---------- 表情池索引 ----------

def _load_pool_index():
    config._ensure_dirs()
    if config.POOL_INDEX.exists():
        try:
            data = json.loads(config.POOL_INDEX.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), dict):
                return data
        except Exception:
            pass
    return {"version": 1, "items": {}}


def load_pool():
    index = _load_pool_index()
    items = []
    for md5, info in index.get("items", {}).items():
        path = config.POOL_IMAGES / info.get("file", "")
        if path.exists():
            item = dict(info)
            item["md5"] = md5
            item["path"] = str(path)
            items.append(item)
    return items


def _prune_non_sticker_items(items, log=_noop):
    """把池里的普通图片移出索引并挪到 excluded_images，避免被随机抽中。"""
    removed = 0
    for md5 in list(items.keys()):
        record = items.get(md5) or {}
        if not _record_is_sticker(record):
            filename = record.get("file") or ""
            if filename:
                src = config.POOL_IMAGES / filename
                if src.exists():
                    try:
                        config.POOL_EXCLUDED_IMAGES.mkdir(parents=True, exist_ok=True)
                        dst = config.POOL_EXCLUDED_IMAGES / filename
                        if dst.exists():
                            src.unlink()
                        else:
                            os.replace(src, dst)
                    except Exception as exc:
                        log(f"移出普通图片失败 {filename}：{exc}")
            items.pop(md5, None)
            removed += 1
            continue
        if "is_animated" not in record or not record.get("is_animated"):
            record["is_animated"] = True
            record["kind"] = "sticker"
    return removed


def _load_sources_state():
    if config.SOURCE_STATE_FILE.exists():
        try:
            data = json.loads(config.SOURCE_STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("sources"), dict):
                return data
        except Exception:
            pass
    return {"version": 1, "sources": {}}


def _save_sources_state(state):
    config._atomic_json(config.SOURCE_STATE_FILE, state)


# ---------- 来源 ----------

def get_sources(log=_noop):
    status = bridge.ensure_bridge(log=log)
    groups = bridge.api_call("get_group_list", {}) or []
    friends = bridge.api_call("get_friend_list", {}) or []
    result_groups = []
    for item in groups:
        result_groups.append({
            "key": f"group:{item.get('group_id')}",
            "type": "group",
            "id": str(item.get("group_id")),
            "name": str(item.get("group_name") or item.get("group_id")),
            "extra": f"{item.get('member_count', '?')} 人",
        })
    result_friends = []
    for item in friends:
        uid = str(item.get("user_id"))
        if uid == status["user_id"]:
            continue
        display = item.get("remark") or item.get("nickname") or uid
        result_friends.append({
            "key": f"friend:{uid}",
            "type": "friend",
            "id": uid,
            "name": f"{display} ({uid})",
            "extra": "私聊",
        })
    log(f"可用来源：{len(result_groups)} 个群，{len(result_friends)} 个好友")
    return {"groups": result_groups, "friends": result_friends, "account": status}


# ---------- 历史消息（分页 / 增量） ----------

def _message_id(message):
    if not isinstance(message, dict):
        return None
    value = message.get("message_id")
    if value is None:
        value = message.get("real_id")
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _message_key(message):
    mid = _message_id(message)
    if mid is not None:
        return ("id", mid)
    if isinstance(message, dict):
        sender = message.get("sender") or {}
        uid = sender.get("user_id") if isinstance(sender, dict) else ""
        return ("t", message.get("time"), message.get("message_seq"), uid)
    return ("raw", id(message))


def _sort_key(message):
    if not isinstance(message, dict):
        return (0, 0)
    return (_safe_int(message.get("time"), 0), _safe_int(message.get("message_seq"), 0))


def _oldest_message(messages):
    return min(messages, key=_sort_key) if messages else None


def _newest_message(messages):
    return max(messages, key=_sort_key) if messages else None


def _history_call(source, count, message_id=0, reverse_order=None, timeout=60):
    if source["type"] == "group":
        action = "get_group_msg_history"
        params = {"group_id": int(source["id"])}
    else:
        action = "get_friend_msg_history"
        params = {"user_id": int(source["id"])}
    params["message_id"] = int(message_id or 0)
    params["count"] = int(count)
    if params["message_id"] != 0 and reverse_order is not None:
        params["reverse_order"] = bool(reverse_order)
    result = bridge.api_call(action, params, timeout=timeout)
    messages = result.get("messages", []) if isinstance(result, dict) else []
    return messages if isinstance(messages, list) else []


def fetch_source_messages(source, depth, log=_noop, cancel=None, incremental=False, sources_state=None):
    """按深度读取一个来源的聊天消息。

    - 全量：message_id=0 取最新一批，再用最旧消息 message_id + reverse_order=True 往更早翻页；
    - 增量：用上次保存的最新 message_id + reverse_order=False 取更新的消息（最多 5 页）。
    返回 (messages, meta)。
    """
    depth = max(1, int(depth))
    if incremental:
        state = (sources_state or {}).get("sources", {}).get(source["key"]) or {}
        anchor = state.get("last_message_id")
        last_time = state.get("last_time")
        if anchor is not None:
            collected = []
            seen = set()
            pages = 0
            current_anchor = anchor
            max_pages = max(1, min(INCREMENTAL_MAX_PAGES, (depth + HISTORY_PAGE_SIZE - 1) // HISTORY_PAGE_SIZE))
            while pages < max_pages:
                check_cancel(cancel)
                messages = _history_call(source, HISTORY_PAGE_SIZE, message_id=current_anchor, reverse_order=False)
                pages += 1
                if not messages:
                    break
                added = 0
                for message in messages:
                    key = _message_key(message)
                    if key in seen:
                        continue
                    seen.add(key)
                    collected.append(message)
                    added += 1
                if len(messages) < HISTORY_PAGE_SIZE or not added:
                    break
                newest = _newest_message(messages)
                newest_id = _message_id(newest)
                if newest_id is None or newest_id == current_anchor:
                    break
                current_anchor = newest_id
            newest = _newest_message(collected) if collected else None
            meta = {
                "mode": "incremental",
                "pages": pages,
                "anchor_before": anchor,
                "newest_id": (_message_id(newest) if newest else anchor),
                "newest_time": (newest.get("time") if newest else last_time),
                "oldest_id": (_message_id(_oldest_message(collected)) if collected else anchor),
            }
            return collected, meta
        log(f"{source['name']} 还没有增量锚点，改为全量扫描")

    collected = []
    seen = set()
    pages = 0
    anchor_id = 0
    # 锚点页可能把锚点本身算进 count（实测如此），因此多留 1 条并允许多翻几页
    max_pages = (depth + HISTORY_PAGE_SIZE - 2) // max(1, HISTORY_PAGE_SIZE - 1) + 2
    while len(collected) < depth and pages < max_pages:
        check_cancel(cancel)
        remaining = depth - len(collected)
        page_size = min(HISTORY_PAGE_SIZE, remaining + (1 if anchor_id else 0))
        messages = _history_call(source, page_size, message_id=anchor_id, reverse_order=True)
        pages += 1
        if not messages:
            break
        added = 0
        for message in messages:
            key = _message_key(message)
            if key in seen:
                continue
            seen.add(key)
            collected.append(message)
            added += 1
        oldest = _oldest_message(messages)
        oldest_id = _message_id(oldest)
        if len(messages) < page_size or not added:
            break
        if anchor_id != 0 and oldest_id == anchor_id:
            break
        if oldest_id is None or oldest_id == 0:
            break
        anchor_id = oldest_id
    collected = collected[:depth]
    newest = _newest_message(collected) if collected else None
    oldest = _oldest_message(collected) if collected else None
    meta = {
        "mode": "full",
        "pages": pages,
        "newest_id": _message_id(newest) if newest else None,
        "newest_time": newest.get("time") if newest else None,
        "oldest_id": _message_id(oldest) if oldest else None,
    }
    return collected, meta


# ---------- 采集主流程 ----------

def collect_pool(selected_sources=None, history_count=None, log=_noop, progress=None,
                 cancel=None, incremental=None, max_source_workers=4, max_download_workers=8):
    bridge.ensure_bridge(log=log)
    settings = config.load_settings()
    if history_count is None:
        history_count = int(settings.get("history_count", 200))
    history_count = max(1, int(history_count))
    only_animated = bool(settings.get("only_animated", True))
    if incremental is None:
        incremental = bool(settings.get("incremental_collect", False))
    reporter = progress if progress is not None else ProgressReporter(None, log=log)

    sources = get_sources(log=log)
    all_sources = sources["groups"] + sources["friends"]
    selected = set(selected_sources or settings.get("selected_sources") or [])
    active = [item for item in all_sources if not selected or item["key"] in selected]
    if not active:
        active = all_sources

    sources_state = _load_sources_state()
    candidates = []
    skipped_images_total = 0
    scanned = 0
    total_pages = 0
    total_messages = 0
    total_sources = len(active)

    def scan_one(source):
        try:
            messages, meta = fetch_source_messages(
                source, history_count, log=log, cancel=cancel, incremental=incremental,
                sources_state=sources_state,
            )
            found, skipped = _extract_image_candidates(messages, source, only_animated=only_animated)
            return source, messages, meta, found, skipped, None
        except Exception as exc:
            return source, [], None, [], 0, exc

    workers = max(1, min(int(max_source_workers), total_sources))
    if workers == 1:
        results_iter = [scan_one(active[0])] if active else []
    else:
        results_iter = None

    def handle_result(result):
        nonlocal skipped_images_total, scanned, total_pages, total_messages
        source, messages, meta, found, skipped, error = result
        if error is not None:
            if isinstance(error, OperationCancelled):
                raise error
            log(f"跳过来源 {source['name']}：{error}")
            return
        candidates.extend(found)
        skipped_images_total += skipped
        scanned += 1
        total_pages += int((meta or {}).get("pages") or 0)
        total_messages += len(messages)
        mode_text = "增量" if (meta or {}).get("mode") == "incremental" else "全量"
        label = "动画表情" if only_animated else "图片/表情"
        extra = f"，跳过普通图片 {skipped} 张" if only_animated and skipped else ""
        log(f"扫描 {source['name']}（{mode_text} {len(messages)} 条/{meta.get('pages', 0)} 页）：{label} {len(found)} 个{extra}")
        if meta and meta.get("newest_id") is not None:
            sources_state["sources"][source["key"]] = {
                "last_message_id": meta.get("newest_id"),
                "last_time": meta.get("newest_time"),
                "last_scan_at": datetime.now().isoformat(timespec="seconds"),
                "last_mode": meta.get("mode"),
                "name": source["name"],
            }
        reporter.emit("sources", "扫描聊天记录", scanned, total_sources, eta_seconds=None,
                      message=f"已扫描 {scanned}/{total_sources} 个来源")

    if results_iter is not None:
        for item in results_iter:
            handle_result(item)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool_ex:
            futures = [pool_ex.submit(scan_one, source) for source in active]
            for future in as_completed(futures):
                handle_result(future.result())

    # 不同来源可能有相同表情，先按 file_name/url 去重再下载
    unique_candidates = []
    seen_keys = set()
    for candidate in candidates:
        key = candidate["file_name"] or candidate["url"]
        if key in seen_keys:
            continue
        seen_keys.add(key)
        unique_candidates.append(candidate)
    candidates = unique_candidates
    candidates.sort(key=lambda item: (item["is_animated"], bool(item["file_name"])), reverse=True)
    if only_animated:
        log(f"共发现 {len(candidates)} 个动画表情候选，跳过普通图片 {skipped_images_total} 张，开始下载并去重 ...")
    else:
        log(f"共发现 {len(candidates)} 个候选图片，开始下载并去重 ...")

    index = _load_pool_index()
    items = index["items"]
    if only_animated:
        removed = _prune_non_sticker_items(items, log=log)
        if removed:
            log(f"已从表情池移除 {removed} 张普通图片，仅保留动画表情")

    stats = {
        "new": 0, "existing": 0, "failed": 0, "excluded": 0,
        "sources": scanned, "candidates": len(candidates),
        "skipped_images": skipped_images_total, "messages": total_messages,
        "pages": total_pages, "incremental": bool(incremental),
    }

    def download(candidate):
        started = time.perf_counter()
        try:
            data = bridge.download_with_retry(candidate["url"], retries=2, log=log)
            return candidate, data, None, time.perf_counter() - started
        except Exception as exc:
            return candidate, None, str(exc), time.perf_counter() - started

    if candidates:
        check_cancel(cancel)
    total_downloads = len(candidates)
    download_avg = RollingAverage(0.5, window=8)
    processed = 0
    with ThreadPoolExecutor(max_workers=max(1, min(int(max_download_workers), max(1, total_downloads)))) as pool_ex:
        futures = [pool_ex.submit(download, candidate) for candidate in candidates]
        for future in as_completed(futures):
            check_cancel(cancel)
            candidate, data, error, elapsed = future.result()
            processed += 1
            if error:
                stats["failed"] += 1
                must_skip = "404" in error or "expired" in error.lower()
                if not must_skip:
                    log(f"下载失败：{candidate['file_name'] or candidate['url'][:60]} -> {error}")
            else:
                try:
                    info = bridge.inspect_image(data)
                except Exception as exc:
                    stats["failed"] += 1
                    log(f"忽略非图片内容：{candidate['file_name']} -> {exc}")
                    info = None
                    data = None
                if data is not None:
                    md5 = bridge.md5_bytes(data)
                    filename = f"{md5}.{info['ext']}"
                    file_path = config.POOL_IMAGES / filename
                    now = datetime.now().isoformat(timespec="seconds")
                    if md5 in config.EXCLUDED_POOL_MD5:
                        items.pop(md5, None)
                        if file_path.exists():
                            file_path.unlink()
                        stats["excluded"] += 1
                    else:
                        is_new = md5 not in items or not file_path.exists()
                        if is_new:
                            file_path.write_bytes(data)
                            stats["new"] += 1
                        else:
                            stats["existing"] += 1
                        source = candidate["source"]
                        record = {
                            "file": filename,
                            "size": len(data),
                            "format": info["format"],
                            "width": info["width"],
                            "height": info["height"],
                            "sub_type": candidate["sub_type"],
                            "summary": candidate["summary"],
                            "is_animated": candidate["is_animated"],
                            "kind": "sticker" if candidate["is_animated"] else "image",
                            "file_name": candidate["file_name"],
                            "source_type": source["type"],
                            "source_id": source["id"],
                            "source_name": source["name"],
                            "url": candidate["url"],
                            "first_seen": items.get(md5, {}).get("first_seen", now),
                            "last_seen": now,
                        }
                        items[md5] = record
            if processed % 16 == 0:
                config._atomic_json(config.POOL_INDEX, index)
            download_avg.add(elapsed)
            remaining = total_downloads - processed
            reporter.emit("download", "下载并去重", processed, total_downloads,
                          eta_seconds=remaining * download_avg.value,
                          message=f"下载进度 {processed}/{total_downloads}，池内 {len(items)} 个")

    index["version"] = 1
    index["updated_at"] = datetime.now().isoformat(timespec="seconds")
    config._atomic_json(config.POOL_INDEX, index)
    _save_sources_state(sources_state)
    stats["total"] = len(items)
    state = config.load_state()
    state["last_pool_collect_at"] = index["updated_at"]
    config.save_state(state)
    log(f"采集完成：新增 {stats['new']}，重复 {stats['existing']}，失败 {stats['failed']}，去重池共 {stats['total']} 个"
        + ("（仅动画表情）" if only_animated else ""))
    reporter.emit("done", "采集完成", 1, 1, eta_seconds=0, message="采集完成", stats=stats)
    return stats
