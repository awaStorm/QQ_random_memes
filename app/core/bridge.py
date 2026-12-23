"""SnowLuma 桥接：目录检测、token、HTTP 调用、公共工具。"""
from __future__ import annotations

import ctypes
import hashlib
import io
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from pathlib import Path

from PIL import Image

from . import config
from .config import _noop

API_HOST, API_PORT = "127.0.0.1", 3000
DEFAULT_SNOWLUMA_DIR = Path(os.environ.get("QQRM_SNOWLUMA_DIR") or r"C:\SnowLuma")
SEARCH_ROOT = Path(os.environ.get("QQRM_SNOWLUMA_SEARCH_ROOT") or "C:\\")
TENCENT_FILES_DIR = Path(
    os.environ.get("QQRM_TENCENT_FILES_DIR") or (Path.home() / "Documents" / "Tencent Files")
)


class BridgeError(Exception):
    pass


def api_url():
    return f"http://{API_HOST}:{API_PORT}/"


# ---------- QQ 本地数据目录（快照优先读本地缓存） ----------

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


def find_local_emoji(md5, user_id=None):
    for emoji_dir in _account_emoji_dirs(user_id):
        if not emoji_dir.exists():
            continue
        for pattern in (md5.upper() + ".*", md5.lower() + ".*"):
            matches = list(emoji_dir.glob(pattern))
            if matches:
                return matches[0]
    return None


# ---------- 加密/校验工具 ----------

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
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(config.MAX_IMAGE_BYTES + 1)
    if len(data) > config.MAX_IMAGE_BYTES:
        raise ValueError("图片超过 25MB 限制")
    if not data:
        raise ValueError("图片为空")
    return data


def _is_transient_download_error(message):
    text = str(message).lower()
    if "404" in text or "expired" in text:
        return False
    return any(
        key in text
        for key in (
            "502", "503", "504", "timed out", "timeout", "connection", "temporarily",
            "reset", "remote end closed", "urlopen error", "bad gateway", "ssl",
        )
    )


def download_with_retry(url, retries=2, timeout=25, log=_noop):
    """带重试的下载：仅对疑似临时错误重试，404/过期直接失败。"""
    last_error = None
    for attempt in range(retries + 1):
        try:
            return download_bytes(url, timeout=timeout)
        except Exception as exc:
            last_error = exc
            if attempt >= retries or not _is_transient_download_error(exc):
                raise
            time.sleep(0.4 * (attempt + 1))
    raise last_error


def inspect_image(data):
    with Image.open(io.BytesIO(data)) as image:
        fmt = (image.format or "").upper()
        width, height = image.size
        image.verify()
    ext = config.FORMAT_EXT.get(fmt)
    if not ext:
        raise ValueError("不支持的图片格式：" + (fmt or "unknown"))
    return {"format": fmt, "ext": ext, "width": width, "height": height}


# ---------- SnowLuma 目录检测与 token ----------

def _looks_like_runtime_dir(path):
    path = Path(path)
    return (path / "launcher.bat").exists() or (path / "index.mjs").exists()


def candidate_snowluma_dirs(settings=None):
    """按优先级返回候选目录：用户指定目录 → 默认 C:\\SnowLuma → C 盘根目录带 SnowLuma 的文件夹。"""
    settings = settings if settings is not None else config.load_settings()
    seen = set()
    result = []

    def add(path):
        try:
            resolved = Path(path).expanduser().resolve()
        except OSError:
            resolved = Path(path)
        key = os.path.normcase(str(resolved))
        if key not in seen:
            seen.add(key)
            result.append(resolved)

    saved = str(settings.get("snowluma_dir") or "").strip()
    if saved:
        add(saved)
    add(DEFAULT_SNOWLUMA_DIR)
    try:
        if SEARCH_ROOT.exists():
            for child in sorted(SEARCH_ROOT.iterdir(), key=lambda p: p.name.lower()):
                if child.is_dir() and "snowluma" in child.name.lower():
                    add(child)
    except OSError:
        pass
    return result


def detect_snowluma_dir(settings=None):
    """返回第一个可用的 SnowLuma 目录（含 launcher.bat/index.mjs 或 config 目录）。"""
    for path in candidate_snowluma_dirs(settings):
        if _looks_like_runtime_dir(path) or (path / "config").is_dir():
            return path
    return None


def snowluma_dir(settings=None):
    path = detect_snowluma_dir(settings)
    if path is None:
        raise BridgeError(
            "未找到 SnowLuma 目录（已检查已保存的设置、C:\\SnowLuma 和 C 盘根目录下名字带 SnowLuma 的文件夹）。"
            "请按《SnowLuma安装指引.md》安装，或在「选择 SnowLuma 文件夹」里指定目录。"
        )
    return path


def _load_token(directory=None, settings=None):
    target = Path(directory) if directory else snowluma_dir(settings)
    cfg_dir = target / "config"
    if not cfg_dir.is_dir():
        raise BridgeError(
            f"找到 SnowLuma 目录 {target}，但里面还没有 config 目录；请先双击 launcher.bat 启动并加载 QQ。"
        )
    for path in sorted(cfg_dir.glob("onebot_*.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            for server in data.get("networks", {}).get("httpServers", []):
                if int(server.get("port", 0)) == API_PORT and server.get("accessToken"):
                    return str(server["accessToken"])
        except Exception:
            continue
    raise BridgeError(
        f"在 {cfg_dir} 里没有找到 HTTP 端口 {API_PORT} 的 OneBot 配置；请在 SnowLuma WebUI 加载 QQ 并确认 HTTP 服务端口为 {API_PORT}。"
    )


def api_call(action, params=None, timeout=30):
    params = params or {}
    body = json.dumps({"action": action, "params": params}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        api_url(),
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


def ensure_bridge(timeout=30, log=_noop, autostart=None):
    """确认 SnowLuma 可连接。

    公开版默认**不自动拉起/部署** SnowLuma；只有开发者显式设置环境变量
    QQRM_DEV_AUTOSTART=1（或传 autostart=True）时才允许自动启动本机已安装的运行时。
    """
    first_error = None
    try:
        return bridge_status()
    except BridgeError as exc:
        first_error = exc
        if _port_open(API_HOST, API_PORT):
            raise BridgeError(
                "SnowLuma API 已监听，但没有连上 QQ；请在 SnowLuma 面板加载 QQ 进程后重试"
            ) from first_error
    allow_autostart = os.environ.get("QQRM_DEV_AUTOSTART") == "1" if autostart is None else bool(autostart)
    if not allow_autostart:
        try:
            found = detect_snowluma_dir()
        except Exception:
            found = None
        if found:
            hint = f"已找到 SnowLuma 目录（{found}），但它还没有运行：请双击其中的 launcher.bat，等账号显示「已在线」后再点「连接 / 刷新状态」。"
        else:
            hint = "请先按《SnowLuma安装指引.md》下载并启动 SnowLuma，或在「选择 SnowLuma 文件夹」里指定你解压的位置。"
        raise BridgeError(
            "未检测到运行中的 SnowLuma（127.0.0.1:3000 无响应）。" + hint
        ) from first_error

    # 以下仅开发者本机调试自动拉起
    target = detect_snowluma_dir() or DEFAULT_SNOWLUMA_DIR
    node = target / "node.exe"
    index = target / "index.mjs"
    if not node.exists() or not index.exists():
        raise BridgeError("找不到 SnowLuma 运行时：" + str(target))
    env = os.environ.copy()
    env["SNOWLUMA_HOOK_AUTOLOAD"] = "1"
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    log("正在自动拉起 SnowLuma 并注入已登录的 QQ ...")
    subprocess.Popen(
        [str(node), str(index)],
        cwd=str(target),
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
