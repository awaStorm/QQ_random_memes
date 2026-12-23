"""收藏表情读写：查询、增删、排序、差量计划与操作日志(journal)。"""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from . import bridge, config
from .config import _noop
from .progress import OperationCancelled, RollingAverage, check_cancel

ID_FROM_URL = re.compile(r"/qq_expression/[^/]+/([^/]+)/")


def id_from_url(url):
    match = ID_FROM_URL.search(url or "")
    return match.group(1) if match else ""


def emoji_md5(emoji_id):
    """从 emoji_id（<uin>_0_0_0_<MD5>_0_0）取出大写 MD5；兼容无下划线的普通字符串。"""
    parts = str(emoji_id or "").split("_")
    return parts[4].upper() if len(parts) > 4 and parts[4] else ""


def ids_md5(ids):
    return [emoji_md5(item) for item in ids]


def fetch_ids(log=_noop):
    ids = bridge.api_call("fetch_custom_face", {"count": 1000, "return_type": "id"}, timeout=40)
    if not isinstance(ids, list):
        raise bridge.BridgeError("fetch_custom_face(id) 返回异常")
    result = [str(item) for item in ids]
    log(f"当前收藏 {len(result)} 个")
    return result


def fetch_urls(log=_noop):
    urls = bridge.api_call("fetch_custom_face", {"count": 1000, "return_type": "url"}, timeout=40)
    if not isinstance(urls, list):
        raise bridge.BridgeError("fetch_custom_face(url) 返回异常")
    return [str(item) for item in urls]


def add_sticker(path, log=_noop):
    """添加一个收藏（单条）。失败重试 2 次。"""
    last_error = None
    for attempt in range(3):
        try:
            result = bridge.api_call("add_custom_face", {"file": str(path)}, timeout=60)
            emoji_id = result.get("emoji_id") if isinstance(result, dict) else str(result)
            if not emoji_id:
                raise bridge.BridgeError("add_custom_face 未返回 emoji_id")
            return str(emoji_id)
        except Exception as exc:
            last_error = exc
            if attempt < 2:
                log(f"添加失败，重试 {attempt + 1}/3：{exc}")
                time.sleep(0.6)
    raise bridge.BridgeError(f"添加收藏失败：{last_error}")


# 兼容旧名
_add_sticker = add_sticker


def delete_sticker(emoji_id, timeout=40):
    bridge.api_call("delete_custom_face", {"emoji_id": emoji_id}, timeout=timeout)


def delete_many(ids, max_workers=8, log=_noop, progress=None, cancel=None,
                stage="delete", label="删除多余收藏", future_eta=0.0):
    """并发删除多个收藏（实测 8 路安全）。返回已删除数量。"""
    ids = [str(item) for item in ids if item]
    total = len(ids)
    if not total:
        return 0
    check_cancel(cancel)
    avg = RollingAverage(0.2, window=8)
    workers = max(1, min(int(max_workers), total))

    def worker(emoji_id):
        check_cancel(cancel)
        started = time.perf_counter()
        last_error = None
        for attempt in range(2):
            try:
                delete_sticker(emoji_id)
                return emoji_id, time.perf_counter() - started, None
            except OperationCancelled:
                raise
            except Exception as exc:
                last_error = exc
                if attempt == 0:
                    time.sleep(0.2)
        return emoji_id, time.perf_counter() - started, str(last_error)

    done = 0
    errors = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(worker, emoji_id) for emoji_id in ids]
        for future in as_completed(futures):
            emoji_id, elapsed, error = future.result()
            done += 1
            if error:
                errors.append((emoji_id, error))
                continue
            avg.add(elapsed)
            if progress is not None:
                remaining = total - done
                eta = remaining * avg.value + max(0.0, float(future_eta))
                progress.emit(stage, label, done, total, eta_seconds=eta,
                              message=f"{label} {done}/{total}")
    if errors:
        emoji_id, error = errors[0]
        raise bridge.BridgeError(f"删除收藏失败（{len(errors)}/{total}）：{emoji_id} -> {error}")
    log(f"{label}完成：{total} 个")
    return total


def delete_all_favorites(log=_noop, progress=None, cancel=None):
    ids = fetch_ids(log)
    return delete_many(ids, max_workers=8, log=log, progress=progress, cancel=cancel,
                       stage="delete", label="删除当前收藏")


def move_sticker(emoji_id, timeout=40):
    bridge.api_call("move_custom_face_to_front", {"emoji_id": emoji_id}, timeout=timeout)


def apply_order(target_ids, log=_noop, progress=None, cancel=None, stage="order"):
    """按目标顺序逐个调用 move（语义为移到末尾），用于兼容旧流程。"""
    target_ids = [str(item) for item in target_ids]
    current = fetch_ids(log)
    missing = [item for item in target_ids if item not in current]
    if missing:
        raise bridge.BridgeError("目标收藏有缺失：" + missing[0])
    total = len(target_ids)
    for index, emoji_id in enumerate(target_ids, 1):
        check_cancel(cancel)
        move_sticker(emoji_id)
        if progress is not None:
            progress.emit(stage, "排序收藏", index, total, eta_seconds=(total - index) * 0.4,
                          message=f"排序进度 {index}/{total}")
    result = fetch_ids(log)
    if result != target_ids:
        log("顺序校验不一致，重试一次")
        for emoji_id in target_ids:
            move_sticker(emoji_id)
        result = fetch_ids(log)
    if result != target_ids:
        raise bridge.BridgeError("顺序恢复失败：接口返回列表与目标不一致")
    return result


def plan_restore_diff(current_ids, target_md5s):
    """按 MD5 计算恢复差量：返回 (多余需要删除的 emoji_id 列表, 缺失需要补回的 MD5 列表)。"""
    current_ids = [str(item) for item in current_ids]
    target_upper = [str(m).upper() for m in target_md5s]
    target_set = set(target_upper)
    current_md5 = [emoji_md5(item) for item in current_ids]
    current_set = set(current_md5)
    extras_ids = [eid for eid, md5 in zip(current_ids, current_md5) if md5 not in target_set]
    missing_md5 = []
    seen = set()
    for md5 in target_upper:
        if md5 not in current_set and md5 not in seen:
            missing_md5.append(md5)
            seen.add(md5)
    return extras_ids, missing_md5


def minimal_move_suffix(target_md5s, current_md5s):
    """「移到末尾」语义下，把 current 变成 target 所需移动的最小后缀（按目标顺序）。

    保留 target 中能作为 current 子序列的最长前缀，剩余后缀逐个 move 到末尾即可。
    """
    target = [str(m).upper() for m in target_md5s]
    current = [str(m).upper() for m in current_md5s]
    index = 0
    for md5 in current:
        if index < len(target) and md5 == target[index]:
            index += 1
    return target[index:], index


# ---------- 操作日志 journal ----------

def _journal_path(op_id):
    return config.OPS_DIR / f"{op_id}.json"


def create_journal(kind, **fields):
    config.OPS_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    op_id = f"{now.strftime('%Y%m%d_%H%M%S')}_{kind}_{os.getpid()}"
    suffix = 2
    while _journal_path(op_id).exists():
        op_id = f"{now.strftime('%Y%m%d_%H%M%S')}_{kind}_{os.getpid()}_{suffix}"
        suffix += 1
    journal = {
        "id": op_id,
        "kind": kind,
        "status": "running",
        "started_at": now.isoformat(timespec="seconds"),
        "updated_at": now.isoformat(timespec="seconds"),
    }
    journal.update(fields)
    save_journal(journal)
    return journal


def save_journal(journal):
    journal["updated_at"] = datetime.now().isoformat(timespec="seconds")
    config._atomic_json(_journal_path(journal["id"]), journal)


def finish_journal(journal, status="completed", error=None):
    journal["status"] = status
    journal["finished_at"] = datetime.now().isoformat(timespec="seconds")
    if error:
        journal["error"] = str(error)
    if status == "completed":
        path = _journal_path(journal["id"])
        try:
            path.unlink()
        except OSError:
            save_journal(journal)
    else:
        save_journal(journal)


def find_incomplete_journal(kind, snapshot=None):
    if not config.OPS_DIR.exists():
        return None
    target_key = os.path.normcase(str(Path(snapshot))) if snapshot else None
    candidates = []
    for path in config.OPS_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if data.get("kind") != kind or data.get("status") == "completed":
            continue
        if target_key is not None:
            snap = data.get("snapshot")
            if not snap or os.path.normcase(str(Path(snap))) != target_key:
                continue
        candidates.append(data)
    candidates.sort(key=lambda item: item.get("started_at") or "", reverse=True)
    return candidates[0] if candidates else None


def list_incomplete_ops():
    if not config.OPS_DIR.exists():
        return []
    result = []
    for path in config.OPS_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if data.get("status") != "completed":
            result.append(data)
    result.sort(key=lambda item: item.get("started_at") or "", reverse=True)
    return result
