"""QQ 随机收藏表情核心后端。

功能：收藏快照（含原图与数据库）、群/私聊表情采集去重池、全量随机替换、
定时轮换判断、可靠恢复。
"""
from __future__ import annotations

import ctypes
import hashlib
import io
import json
import os
import random
import re
import socket
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from ctypes import wintypes
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image

APP_DIR = Path(__file__).resolve().parent
WORKSPACE = APP_DIR.parent
DATA_DIR = APP_DIR / "data"
SNAPSHOT_DIR = DATA_DIR / "snapshots"
POOL_DIR = DATA_DIR / "pool"
POOL_IMAGES = POOL_DIR / "images"
POOL_EXCLUDED_IMAGES = POOL_DIR / "excluded_images"
POOL_INDEX = POOL_DIR / "index.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
STATE_FILE = DATA_DIR / "state.json"

SNOWLUMA_DIR = Path(r"C:\SnowLuma")
CONFIG_DIR = SNOWLUMA_DIR / "config"
API_URL = "http://127.0.0.1:3000/"
API_HOST, API_PORT = "127.0.0.1", 3000
TENCENT_FILES_DIR = Path(os.environ.get("QQRM_TENCENT_FILES_DIR") or (Path.home() / "Documents" / "Tencent Files"))


def _account_emoji_dirs(user_id=None):
    if user_id:
        roots = [TENCENT_FILES_DIR / str(user_id)]
    elif TENCENT_FILES_DIR.exists():
        roots = [p for p in TENCENT_FILES_DIR.iterdir() if p.is_dir()]
    else:
        roots = []
    return [root / "nt_qq" / "nt_data" / "Emoji" / "personal_emoji" / "Ori" for root in roots]


def _account_db_dir(user_id=None):
    if not user_id:
        return None
    return TENCENT_FILES_DIR / str(user_id) / "nt_qq" / "nt_db"
VERSION = "2.0.0"
MAX_IMAGE_BYTES = 25 * 1024 * 1024
# 早期闭环测试生成的渐变图，不应进入正式表情池。
EXCLUDED_POOL_MD5 = {"5a01c97483ddfb79bd702788d5d41eb7"}

DEFAULT_SETTINGS = {
    "interval_days": 3,
    "pick_count": 5,
    "auto_enabled": False,
    "history_count": 80,
    "selected_sources": [],
    "only_animated": True,
}

ID_FROM_URL = re.compile(r"/qq_expression/[^/]+/([^/]+)/")
FORMAT_EXT = {"JPEG": "jpg", "PNG": "png", "GIF": "gif", "WEBP": "webp", "BMP": "bmp"}


class BridgeError(Exception):
    pass


def _noop(_message):
    pass


def _ensure_dirs():
    for path in (DATA_DIR, SNAPSHOT_DIR, POOL_DIR, POOL_IMAGES):
        path.mkdir(parents=True, exist_ok=True)


def _atomic_json(path, data):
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


def _load_token():
    if not CONFIG_DIR.exists():
        raise BridgeError("找不到 SnowLuma 配置目录：" + str(CONFIG_DIR))
    for path in sorted(CONFIG_DIR.glob("onebot_*.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            for server in data.get("networks", {}).get("httpServers", []):
                if int(server.get("port", 0)) == API_PORT and server.get("accessToken"):
                    return str(server["accessToken"])
        except Exception:
            continue
    raise BridgeError("未找到端口 3000 的 SnowLuma accessToken")


def api_call(action, params=None, timeout=30):
    params = params or {}
    body = json.dumps({"action": action, "params": params}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        API_URL,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + _load_token(),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise BridgeError(f"HTTP {exc.code}: {detail}") from exc
    except Exception as exc:
        raise BridgeError(f"无法访问 SnowLuma API：{exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise BridgeError("API 返回非 JSON：" + text[:300]) from exc
    if data.get("status") == "failed" or data.get("retcode") not in (0, None):
        raise BridgeError(str(data.get("wording") or data.get("message") or data))
    return data.get("data")


def bridge_status():
    info = api_call("get_login_info", {}, timeout=10)
    if not isinstance(info, dict):
        raise BridgeError("get_login_info 返回异常")
    return {
        "user_id": str(info.get("user_id") or info.get("uin") or ""),
        "nickname": str(info.get("nickname") or ""),
    }


def _port_open(host, port, timeout=0.4):
    try:
        with socket.create_connection((host, port), timeout):
            return True
    except OSError:
        return False


def ensure_bridge(timeout=30, log=_noop):
    try:
        status = bridge_status()
        return status
    except BridgeError as first:
        if _port_open(API_HOST, API_PORT):
            raise BridgeError("SnowLuma API 已监听，但没有连上 QQ；请在 SnowLuma 面板加载 QQ 进程后重试") from first
    node = SNOWLUMA_DIR / "node.exe"
    index = SNOWLUMA_DIR / "index.mjs"
    if not node.exists() or not index.exists():
        raise BridgeError("找不到 SnowLuma 运行时：" + str(SNOWLUMA_DIR))
    env = os.environ.copy()
    env["SNOWLUMA_HOOK_AUTOLOAD"] = "1"
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    log("正在自动拉起 SnowLuma 并注入已登录的 QQ ...")
    subprocess.Popen(
        [str(node), str(index)],
        cwd=str(SNOWLUMA_DIR),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.5)
        try:
            return bridge_status()
        except BridgeError:
            continue
    raise BridgeError("SnowLuma 已启动，但 30 秒内仍未连上 QQ")


def fetch_ids(log=_noop):
    ids = api_call("fetch_custom_face", {"count": 1000, "return_type": "id"}, timeout=40)
    if not isinstance(ids, list):
        raise BridgeError("fetch_custom_face(id) 返回异常")
    result = [str(item) for item in ids]
    log(f"当前收藏 {len(result)} 个")
    return result


def fetch_urls(log=_noop):
    urls = api_call("fetch_custom_face", {"count": 1000, "return_type": "url"}, timeout=40)
    if not isinstance(urls, list):
        raise BridgeError("fetch_custom_face(url) 返回异常")
    return [str(item) for item in urls]


def id_from_url(url):
    match = ID_FROM_URL.search(url or "")
    return match.group(1) if match else ""


def md5_bytes(data):
    return hashlib.md5(data).hexdigest()


def md5_file(path):
    digest = hashlib.md5()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def copy_locked_file(src, dst):
    kernel = ctypes.windll.kernel32
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    kernel.ReadFile.argtypes = [
        wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    ]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    invalid = ctypes.c_void_p(-1).value
    handle = kernel.CreateFileW(str(src), 0x80000000, 0x1 | 0x2 | 0x4, None, 3, 0x80000000, None)
    if handle == invalid:
        raise OSError(f"CreateFileW failed: {ctypes.get_last_error()}")
    try:
        buffer = ctypes.create_string_buffer(1024 * 256)
        with open(dst, "wb") as output:
            while True:
                read = wintypes.DWORD()
                ok = kernel.ReadFile(handle, buffer, len(buffer), ctypes.byref(read), None)
                if not ok or read.value == 0:
                    break
                output.write(buffer.raw[: read.value])
    finally:
        kernel.CloseHandle(handle)
    return dst


def download_bytes(url, timeout=25):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("图片超过 25MB 限制")
    if not data:
        raise ValueError("图片为空")
    return data


def inspect_image(data):
    with Image.open(io.BytesIO(data)) as image:
        fmt = (image.format or "").upper()
        width, height = image.size
        image.verify()
    ext = FORMAT_EXT.get(fmt)
    if not ext:
        raise ValueError("不支持的图片格式：" + (fmt or "unknown"))
    return {"format": fmt, "ext": ext, "width": width, "height": height}


def find_local_emoji(md5, user_id=None):
    for emoji_dir in _account_emoji_dirs(user_id):
        if not emoji_dir.exists():
            continue
        for pattern in (md5.upper() + ".*", md5.lower() + ".*"):
            matches = list(emoji_dir.glob(pattern))
            if matches:
                return matches[0]
    return None


def get_sources(log=_noop):
    status = ensure_bridge(log=log)
    groups = api_call("get_group_list", {}) or []
    friends = api_call("get_friend_list", {}) or []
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


STICKER_SEGMENT_TYPES = {"mface", "marketface"}
STICKER_SUMMARY = "[动画表情]"


def _safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_sticker_image(data):
    """QQ 聊天里的「动画表情」在 OneBot 消息段中表现为 image + sub_type=1 或 summary=[动画表情]。"""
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
            if seg_type not in ("image",) and seg_type not in STICKER_SEGMENT_TYPES:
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


def _load_pool_index():
    _ensure_dirs()
    if POOL_INDEX.exists():
        try:
            data = json.loads(POOL_INDEX.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), dict):
                return data
        except Exception:
            pass
    return {"version": 1, "items": {}}


def load_pool():
    index = _load_pool_index()
    items = []
    for md5, info in index.get("items", {}).items():
        path = POOL_IMAGES / info.get("file", "")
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
                src = POOL_IMAGES / filename
                if src.exists():
                    try:
                        POOL_EXCLUDED_IMAGES.mkdir(parents=True, exist_ok=True)
                        dst = POOL_EXCLUDED_IMAGES / filename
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


def collect_pool(selected_sources=None, history_count=None, log=_noop):
    status = ensure_bridge(log=log)
    settings = load_settings()
    if history_count is None:
        history_count = int(settings.get("history_count", 80))
    only_animated = bool(settings.get("only_animated", True))
    sources = get_sources(log=log)
    all_sources = sources["groups"] + sources["friends"]
    selected = set(selected_sources or settings.get("selected_sources") or [])
    active = [item for item in all_sources if not selected or item["key"] in selected]
    if not active:
        active = all_sources

    candidates = []
    skipped_images_total = 0
    scanned = 0
    for source in active:
        try:
            if source["type"] == "group":
                result = api_call("get_group_msg_history", {
                    "group_id": int(source["id"]),
                    "message_id": 0,
                    "count": int(history_count),
                }, timeout=40)
            else:
                result = api_call("get_friend_msg_history", {
                    "user_id": int(source["id"]),
                    "message_id": 0,
                    "count": int(history_count),
                }, timeout=40)
            messages = result.get("messages", []) if isinstance(result, dict) else []
            found, skipped = _extract_image_candidates(messages, source, only_animated=only_animated)
            candidates.extend(found)
            skipped_images_total += skipped
            scanned += 1
            label = "动画表情" if only_animated else "图片/表情"
            extra = f"，跳过普通图片 {skipped} 张" if only_animated and skipped else ""
            log(f"扫描 {source['name']}：{len(messages)} 条消息，{label} {len(found)} 个{extra}")
        except Exception as exc:
            log(f"跳过来源 {source['name']}：{exc}")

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

    def download(candidate):
        try:
            return candidate, download_bytes(candidate["url"]), None
        except Exception as exc:
            return candidate, None, str(exc)

    stats = {"new": 0, "existing": 0, "failed": 0, "excluded": 0, "sources": scanned, "candidates": len(candidates), "skipped_images": skipped_images_total}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(download, candidate) for candidate in candidates]
        processed = 0
        for future in as_completed(futures):
            candidate, data, error = future.result()
            processed += 1
            if error:
                stats["failed"] += 1
                must_skip = "404" in error or "expired" in error.lower()
                if not must_skip:
                    log(f"下载失败：{candidate['file_name'] or candidate['url'][:60]} -> {error}")
                continue
            try:
                info = inspect_image(data)
            except Exception as exc:
                stats["failed"] += 1
                log(f"忽略非图片内容：{candidate['file_name']} -> {exc}")
                continue
            md5 = md5_bytes(data)
            filename = f"{md5}.{info['ext']}"
            file_path = POOL_IMAGES / filename
            now = datetime.now().isoformat(timespec="seconds")
            if md5 in EXCLUDED_POOL_MD5:
                items.pop(md5, None)
                if file_path.exists():
                    file_path.unlink()
                stats["excluded"] += 1
                continue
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
            if processed % 8 == 0:
                _atomic_json(POOL_INDEX, index)
                log(f"采集进度 {processed}/{len(candidates)}，累计去重池 {len(items)} 张")
    index["version"] = 1
    index["updated_at"] = datetime.now().isoformat(timespec="seconds")
    _atomic_json(POOL_INDEX, index)
    stats["total"] = len(items)
    state = load_state()
    state["last_pool_collect_at"] = index["updated_at"]
    save_state(state)
    log(f"采集完成：新增 {stats['new']}，重复 {stats['existing']}，失败 {stats['failed']}，去重池共 {stats['total']} 个" + ("（仅动画表情）" if only_animated else ""))
    return stats


def _snapshot_dirs():
    if not SNAPSHOT_DIR.exists():
        return []
    return [p for p in SNAPSHOT_DIR.iterdir() if p.is_dir() and (p / "favorites.json").exists()]


def list_snapshots():
    state = load_state()
    master = state.get("master_snapshot")
    result = []
    for path in _snapshot_dirs():
        try:
            favorites = json.loads((path / "favorites.json").read_text(encoding="utf-8"))
            meta = {}
            if (path / "meta.json").exists():
                meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
            missing = sum(1 for item in favorites.get("stickers", []) if not item.get("file") or not (path / item["file"]).exists())
            result.append({
                "path": str(path),
                "name": path.name,
                "label": meta.get("label") or path.name,
                "created_at": favorites.get("created_at") or "",
                "count": len(favorites.get("ids", [])),
                "missing_files": missing,
                "is_master": os.path.normcase(str(path)) == os.path.normcase(str(master or "")),
            })
        except Exception:
            continue
    result.sort(key=lambda item: item["created_at"], reverse=True)
    return result


def _slug(text):
    text = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "_", text.strip())
    return text[:40] or "snapshot"


def create_snapshot(label="存档", make_master=False, log=_noop):
    status = ensure_bridge(log=log)
    ids = fetch_ids(log)
    urls = fetch_urls(log)
    if len(ids) != len(urls):
        raise BridgeError("收藏 ID 数量与图片 URL 数量不一致")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = SNAPSHOT_DIR / f"{stamp}_{_slug(label)}"
    suffix = 2
    while target.exists():
        target = SNAPSHOT_DIR / f"{stamp}_{_slug(label)}_{suffix}"
        suffix += 1
    stickers_dir = target / "stickers"
    stickers_dir.mkdir(parents=True)

    stickers = []
    warnings = []
    for index, (emoji_id, url) in enumerate(zip(ids, urls), 1):
        parts = emoji_id.split("_")
        expected_md5 = parts[4].lower() if len(parts) > 4 else ""
        data = None
        source = ""
        local = find_local_emoji(expected_md5, status.get("user_id")) if expected_md5 else None
        if local:
            try:
                data = local.read_bytes()
                source = "local_cache"
            except Exception as exc:
                warnings.append(f"本地缓存读取失败 {emoji_id}: {exc}")
        if data is None and url:
            try:
                data = download_bytes(url)
                source = "url"
            except Exception as exc:
                warnings.append(f"图片下载失败 {emoji_id}: {exc}")
        if data is None:
            warnings.append(f"缺少图片 {emoji_id}")
            stickers.append({"emoji_id": emoji_id, "md5": expected_md5, "url": url, "file": "", "source": ""})
            continue
        try:
            info = inspect_image(data)
        except Exception as exc:
            warnings.append(f"图片校验失败 {emoji_id}: {exc}")
            stickers.append({"emoji_id": emoji_id, "md5": expected_md5, "url": url, "file": "", "source": ""})
            continue
        md5 = md5_bytes(data)
        rel_file = f"stickers/{md5}.{info['ext']}"
        (target / rel_file).write_bytes(data)
        stickers.append({
            "emoji_id": emoji_id,
            "md5": md5,
            "url": url,
            "file": rel_file,
            "source": source,
            "width": info["width"],
            "height": info["height"],
            "format": info["format"],
        })
        if index % 5 == 0 or index == len(ids):
            log(f"存档图片 {index}/{len(ids)}")

    favorites = {
        "version": 2,
        "app_version": VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "label": label,
        "account": status,
        "ids": ids,
        "urls": urls,
        "stickers": stickers,
        "warnings": warnings,
    }
    _atomic_json(target / "favorites.json", favorites)

    hashes = {}
    nt_dir = target / "nt_db"
    nt_dir.mkdir()
    db_dir = _account_db_dir(status.get("user_id"))
    for name in ("emoji.db", "emoji.db-wal"):
        src = db_dir / name if db_dir else None
        if not src or not src.exists():
            warnings.append(f"本地缓存不存在：{name}")
            continue
        try:
            copied = copy_locked_file(src, nt_dir / name)
            hashes[name] = md5_file(copied)
        except Exception as exc:
            warnings.append(f"数据库复制失败 {name}: {exc}")
    meta = {
        "label": label,
        "count": len(ids),
        "missing_images": sum(1 for item in stickers if not item.get("file")),
        "warnings": warnings,
        "hashes": hashes,
    }
    _atomic_json(target / "meta.json", meta)
    state = load_state()
    if make_master or not state.get("master_snapshot") or not Path(state.get("master_snapshot", "")).exists():
        state["master_snapshot"] = str(target)
        save_state(state)
    log(f"收藏快照完成：{len(ids)} 个，缺失图片 {meta['missing_images']}，目录 {target}")
    return {"path": str(target), "count": len(ids), "missing_images": meta["missing_images"], "warnings": warnings}


def ensure_master(log=_noop):
    state = load_state()
    path = Path(state.get("master_snapshot", ""))
    if path.exists() and (path / "favorites.json").exists():
        return path
    result = create_snapshot("原始收藏", make_master=True, log=log)
    return Path(result["path"])


def _prepare_snapshot_stickers(snapshot_dir, favorites, log=_noop):
    prepared = []
    changed = False
    for item in favorites.get("stickers", []):
        rel = item.get("file") or ""
        path = snapshot_dir / rel if rel else None
        if path and path.exists():
            prepared.append((item, path))
            continue
        url = item.get("url")
        md5 = item.get("md5") or ""
        data = None
        if url:
            try:
                data = download_bytes(url)
                info = inspect_image(data)
                actual_md5 = md5_bytes(data)
                rel = f"stickers/{actual_md5}.{info['ext']}"
                path = snapshot_dir / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                item["file"] = rel
                item["md5"] = actual_md5
                changed = True
                log(f"补下载快照图片 {actual_md5[:8]}")
            except Exception as exc:
                log(f"补下载失败 {item.get('emoji_id')}: {exc}")
        if path and path.exists():
            prepared.append((item, path))
        else:
            raise BridgeError("快照缺少图片文件且无法补下载：" + str(item.get("emoji_id")))
    if changed:
        _atomic_json(snapshot_dir / "favorites.json", favorites)
    return prepared


def _add_sticker(path, log=_noop):
    last_error = None
    for attempt in range(3):
        try:
            result = api_call("add_custom_face", {"file": str(path)}, timeout=60)
            emoji_id = result.get("emoji_id") if isinstance(result, dict) else str(result)
            if not emoji_id:
                raise BridgeError("add_custom_face 未返回 emoji_id")
            return str(emoji_id)
        except Exception as exc:
            last_error = exc
            log(f"添加失败，重试 {attempt + 1}/3：{exc}")
            time.sleep(1)
    raise BridgeError(f"添加收藏失败：{last_error}")


def delete_all_favorites(log=_noop):
    ids = fetch_ids(log)
    for index, emoji_id in enumerate(ids, 1):
        api_call("delete_custom_face", {"emoji_id": emoji_id}, timeout=40)
        if index % 5 == 0 or index == len(ids):
            log(f"删除当前收藏 {index}/{len(ids)}")
    return len(ids)


def apply_order(target_ids, log=_noop):
    current = fetch_ids(log)
    missing = [item for item in target_ids if item not in current]
    if missing:
        raise BridgeError("目标收藏有缺失：" + missing[0])
    for index, emoji_id in enumerate(target_ids, 1):
        api_call("move_custom_face_to_front", {"emoji_id": emoji_id}, timeout=40)
        if index % 5 == 0 or index == len(target_ids):
            log(f"排序进度 {index}/{len(target_ids)}")
    result = fetch_ids(log)
    if result != target_ids:
        log("顺序校验不一致，重试一次")
        for emoji_id in target_ids:
            api_call("move_custom_face_to_front", {"emoji_id": emoji_id}, timeout=40)
        result = fetch_ids(log)
    if result != target_ids:
        raise BridgeError("顺序恢复失败：接口返回列表与目标不一致")
    return result


def restore_snapshot(snapshot_dir, log=_noop):
    snapshot_dir = Path(snapshot_dir)
    favorites_path = snapshot_dir / "favorites.json"
    if not favorites_path.exists():
        raise BridgeError("快照不存在：" + str(snapshot_dir))
    favorites = json.loads(favorites_path.read_text(encoding="utf-8"))
    stickers = _prepare_snapshot_stickers(snapshot_dir, favorites, log=log)
    log(f"开始恢复快照 {snapshot_dir.name}：{len(stickers)} 个")
    delete_all_favorites(log)
    actual_ids = []
    for index, (item, path) in enumerate(stickers, 1):
        emoji_id = _add_sticker(path, log)
        actual_ids.append(emoji_id)
        if index % 5 == 0 or index == len(stickers):
            log(f"恢复写入 {index}/{len(stickers)}")
    current = fetch_ids(log)
    if set(current) != set(actual_ids):
        raise BridgeError("恢复后收藏集合不一致")
    apply_order(actual_ids, log)
    final = fetch_ids(log)
    if final != actual_ids:
        raise BridgeError("恢复后顺序校验失败")
    state = load_state()
    now = datetime.now().isoformat(timespec="seconds")
    state["last_restore_at"] = now
    state["last_restore_snapshot"] = str(snapshot_dir)
    state["last_rotation_at"] = now
    save_state(state)
    log(f"恢复完成：{len(actual_ids)} 个，顺序与快照一致")
    log("提示：若桌面 QQ 收藏面板未刷新，请关闭再打开收藏面板一次，桌面会从服务器重新同步。")
    return {"count": len(actual_ids), "snapshot": str(snapshot_dir), "ids": actual_ids}


def rotate(pick_count=None, log=_noop, auto=False):
    ensure_bridge(log=log)
    settings = load_settings()
    k = int(pick_count or settings.get("pick_count", 5))
    k = max(1, min(50, k))
    master = ensure_master(log=log)
    pool = load_pool()
    if settings.get("only_animated", True):
        pool = [item for item in pool if _record_is_sticker(item)]
    if len(pool) < k:
        hint = "个动画表情" if settings.get("only_animated", True) else "张"
        raise BridgeError(f"表情池只有 {len(pool)} {hint}，不够抽取 {k} 张；请先采集更多群/私聊里的动画表情")
    chosen = random.sample(pool, k)
    for item in chosen:
        try:
            with Image.open(item["path"]) as image:
                image.verify()
        except Exception as exc:
            raise BridgeError(f"表情池文件损坏 {item['md5']}: {exc}") from exc
    log("本次随机选中：" + " ".join(item["md5"][:8] for item in chosen))
    delete_all_favorites(log)
    added = []
    try:
        for index, item in enumerate(chosen, 1):
            emoji_id = _add_sticker(item["path"], log)
            added.append({"emoji_id": emoji_id, "md5": item["md5"], "source_type": item.get("source_type"), "source_name": item.get("source_name")})
            if index % 5 == 0 or index == k:
                log(f"写入新收藏 {index}/{k}")
        current = fetch_ids(log)
        if len(current) != k or set(current) != {item["emoji_id"] for item in added}:
            raise BridgeError("替换后收藏集合校验失败")
    except Exception as exc:
        log(f"替换失败，尝试自动回滚到存档：{exc}")
        try:
            restore_snapshot(master, log)
            log("已自动回滚到原始收藏")
        except Exception as rollback_exc:
            log(f"自动回滚失败：{rollback_exc}")
        raise
    state = load_state()
    now = datetime.now().isoformat(timespec="seconds")
    state["last_rotation_at"] = now
    state["last_selected"] = added
    state["last_rotation_snapshot"] = str(master)
    save_state(state)
    log(f"全量替换完成：{k} 个随机表情，原收藏已存档在 {master.name}")
    log("提示：若桌面 QQ 收藏面板未刷新，请关闭再打开收藏面板一次，桌面会从服务器重新同步。")
    return {"count": k, "selected": added, "snapshot": str(master), "auto": auto, "rotated_at": now}


def next_rotation_time():
    settings = load_settings()
    if not settings.get("auto_enabled"):
        return None
    state = load_state()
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


def random_pick(log=_noop):
    ensure_bridge(log=log)
    ids = fetch_ids(log)
    urls = fetch_urls(log)
    if not ids:
        raise BridgeError("当前收藏为空")
    url_map = {id_from_url(url): url for url in urls if id_from_url(url)}
    emoji_id = random.choice(ids)
    return {"emoji_id": emoji_id, "url": url_map.get(emoji_id, "")}


def summary(log=_noop):
    status = ensure_bridge(log=log)
    ids = fetch_ids(log)
    pool = load_pool()
    snapshots = list_snapshots()
    settings = load_settings()
    state = load_state()
    due, next_time = rotation_due()
    return {
        "account": status,
        "favorites": len(ids),
        "pool": len(pool),
        "snapshots": len(snapshots),
        "master_snapshot": state.get("master_snapshot"),
        "settings": settings,
        "next_rotation": next_time.isoformat(timespec="seconds") if next_time else None,
        "due": due,
        "last_rotation_at": state.get("last_rotation_at"),
    }
