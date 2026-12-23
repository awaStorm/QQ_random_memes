"""M1 核心单元测试（mock 桥接，不访问真实 QQ / SnowLuma）。"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

import core  # noqa: E402
from core import bridge, config, progress  # noqa: E402


def make_png(seed):
    color = ((seed * 37 + 10) % 256, (seed * 73 + 20) % 256, (seed * 17 + 30) % 256)
    image = Image.new("RGB", (16, 16), color)
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


class FakeBridge:
    def __init__(self, uin="1"):
        self.uin = uin
        self.lock = threading.RLock()
        self.ids = []
        self.calls = []
        self.add_delay = 0.0
        self.delete_delay = 0.0
        self.move_delay = 0.0
        self.add_count = 0
        self.on_add = None
        self.fail_add_md5 = None
        self._failed_once = False
        self.groups = [{"group_id": 1, "group_name": "测试群", "member_count": 2}]
        self.friends = []
        self.history_handler = None

    @staticmethod
    def make_id(md5, uin="1"):
        return f"{uin}_0_0_0_{str(md5).upper()}_0_0"

    def add_md5s(self, md5s):
        with self.lock:
            self.ids = [self.make_id(m) for m in md5s]

    def md5s(self):
        return [core.emoji_md5(i).lower() for i in self.ids]

    def ensure_bridge(self, *args, **kwargs):
        return {"user_id": self.uin, "nickname": "Tester"}

    def api_call(self, action, params=None, timeout=30):
        params = params or {}
        with self.lock:
            self.calls.append((action, dict(params)))
        if action == "get_login_info":
            return {"user_id": int(self.uin), "nickname": "Tester"}
        if action == "fetch_custom_face":
            with self.lock:
                if params.get("return_type") == "url":
                    return [f"https://example.invalid/qq_expression/{self.uin}/{eid}/0" for eid in self.ids]
                return list(self.ids)
        if action == "add_custom_face":
            if self.add_delay:
                time.sleep(self.add_delay)
            md5 = bridge.md5_file(params["file"]).upper()
            if self.fail_add_md5 and md5 == self.fail_add_md5.upper():
                self._failed_once = True
                raise bridge.BridgeError("mock add failure")
            if self.on_add:
                self.on_add(self)
            with self.lock:
                emoji_id = self.make_id(md5, self.uin)
                existing = {core.emoji_md5(i) for i in self.ids}
                if md5 not in existing:
                    self.ids.append(emoji_id)
                self.add_count += 1
                return {"emoji_id": emoji_id}
        if action == "delete_custom_face":
            if self.delete_delay:
                time.sleep(self.delete_delay)
            emoji_id = str(params.get("emoji_id"))
            with self.lock:
                if emoji_id not in self.ids:
                    raise bridge.BridgeError("delete missing " + emoji_id)
                self.ids.remove(emoji_id)
            return None
        if action == "move_custom_face_to_front":
            if self.move_delay:
                time.sleep(self.move_delay)
            emoji_id = str(params.get("emoji_id"))
            with self.lock:
                if emoji_id not in self.ids:
                    raise bridge.BridgeError("move missing " + emoji_id)
                self.ids.remove(emoji_id)
                self.ids.append(emoji_id)
            return None
        if action == "get_group_list":
            return list(self.groups)
        if action == "get_friend_list":
            return list(self.friends)
        if action in ("get_group_msg_history", "get_friend_msg_history"):
            if self.history_handler:
                return self.history_handler(action, params)
            return {"messages": []}
        raise AssertionError("unexpected action: " + str(action))


class CoreTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="qqrm_test_")
        self.tmp = Path(self._tmp.name)
        self.data_dir = self.tmp / "data"
        self._orig = {
            "data_dir": config.DATA_DIR,
            "api_call": bridge.api_call,
            "ensure_bridge": bridge.ensure_bridge,
            "download_with_retry": bridge.download_with_retry,
            "tencent": bridge.TENCENT_FILES_DIR,
        }
        config.set_data_dir(self.data_dir)
        config.save_settings({"only_animated": True, "history_count": 200, "pick_count": 3})
        config.save_state({})
        self.fake = FakeBridge()
        self.data_by_md5 = {}
        self.data_by_url = {}
        bridge.api_call = self.fake.api_call
        bridge.ensure_bridge = self.fake.ensure_bridge
        bridge.download_with_retry = self._fake_download
        self.fake.history_handler = None

    def tearDown(self):
        bridge.api_call = self._orig["api_call"]
        bridge.ensure_bridge = self._orig["ensure_bridge"]
        bridge.download_with_retry = self._orig["download_with_retry"]
        bridge.TENCENT_FILES_DIR = self._orig["tencent"]
        config.set_data_dir(self._orig["data_dir"])
        self._tmp.cleanup()

    def _fake_download(self, url, retries=2, timeout=25, log=core._noop):
        if url in self.data_by_url:
            return self.data_by_url[url]
        parts = url.split("/")
        for part in parts:
            md5 = part.split("_")[4].lower() if len(part.split("_")) > 4 else ""
            if md5 and md5 in self.data_by_md5:
                return self.data_by_md5[md5]
        raise bridge.BridgeError("mock download 404: " + url)

    def install_current(self, count, start_seed=0):
        md5s = []
        for i in range(count):
            data = make_png(start_seed + i)
            md5 = bridge.md5_bytes(data)
            md5s.append(md5)
            self.data_by_md5[md5] = data
        self.fake.add_md5s(md5s)
        return md5s

    def make_snapshot_target(self, count=4, label="原始收藏"):
        md5s = self.install_current(count)
        result = core.create_snapshot(label, make_master=True)
        return md5s, Path(result["path"])


class TestAlgorithms(unittest.TestCase):
    def test_minimal_move_suffix(self):
        target = ["A", "B", "C", "D"]
        self.assertEqual(core.minimal_move_suffix(target, target)[0], [])
        suffix, kept = core.minimal_move_suffix(target, ["C", "A", "B", "D"])
        self.assertEqual((suffix, kept), (["C", "D"], 2))
        suffix, kept = core.minimal_move_suffix(target, ["D", "C", "B", "A"])
        self.assertEqual((suffix, kept), (["B", "C", "D"], 1))
        suffix, kept = core.minimal_move_suffix(target, ["B", "C", "D", "A"])
        self.assertEqual((suffix, kept), (["B", "C", "D"], 1))

    def test_plan_restore_diff(self):
        ids = [FakeBridge.make_id("A"), FakeBridge.make_id("C"), FakeBridge.make_id("X")]
        extras, missing = core.plan_restore_diff(ids, ["A", "B", "C", "D"])
        self.assertEqual(extras, [FakeBridge.make_id("X")])
        self.assertEqual(missing, ["B", "D"])
        extras, missing = core.plan_restore_diff(ids, ["A", "C"])
        self.assertEqual(extras, [FakeBridge.make_id("X")])
        self.assertEqual(missing, [])

    def test_rolling_average_and_progress(self):
        avg = progress.RollingAverage(0.6, window=3)
        self.assertEqual(avg.value, 0.6)
        for value in (1.0, 2.0, 3.0, 4.0):
            avg.add(value)
        self.assertAlmostEqual(avg.value, (2.0 + 3.0 + 4.0) / 3.0)
        events = []
        reporter = progress.ProgressReporter(events.append)
        reporter.emit("add", "添加", 2, 5, eta_seconds=1.8)
        event = events[-1]
        self.assertEqual(event["done"], 2)
        self.assertEqual(event["total"], 5)
        self.assertAlmostEqual(event["percent"], 40.0)
        self.assertEqual(event["eta_seconds"], 1.8)
        self.assertIn("秒", event["eta_text"])
        self.assertEqual(progress.format_eta(75), "1 分 15 秒")


class TestBridgeDetection(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="qqrm_bridge_")
        self.tmp = Path(self._tmp.name)
        self._orig_search = bridge.SEARCH_ROOT
        self._orig_default = bridge.DEFAULT_SNOWLUMA_DIR

    def tearDown(self):
        bridge.SEARCH_ROOT = self._orig_search
        bridge.DEFAULT_SNOWLUMA_DIR = self._orig_default
        self._tmp.cleanup()

    def _make_dir(self, path, token="tok-3000", port=3000):
        path.mkdir(parents=True, exist_ok=True)
        (path / "launcher.bat").write_text("@echo off\n", encoding="utf-8")
        cfg = path / "config"
        cfg.mkdir(exist_ok=True)
        (cfg / "onebot_222.json").write_text(json.dumps({
            "networks": {"httpServers": [{"port": 3002, "accessToken": "other"}]}
        }), encoding="utf-8")
        (cfg / "onebot_123.json").write_text(json.dumps({
            "networks": {"httpServers": [{"port": port, "accessToken": token}]}
        }), encoding="utf-8")

    def test_candidate_and_detection_order(self):
        root = self.tmp / "C_root"
        scanned = root / "SnowLuma-2.4.2-win-x64"
        self._make_dir(scanned, token="scanned-token")
        saved = self.tmp / "Custom" / "SnowLuma"
        self._make_dir(saved, token="saved-token")
        bridge.SEARCH_ROOT = root
        bridge.DEFAULT_SNOWLUMA_DIR = self.tmp / "missing_default"
        settings = {"snowluma_dir": str(saved)}
        dirs = core.candidate_snowluma_dirs(settings)
        self.assertEqual(dirs[0], saved.resolve())
        self.assertIn(scanned.resolve(), dirs)
        self.assertEqual(core.detect_snowluma_dir(settings), saved.resolve())
        self.assertEqual(bridge._load_token(directory=saved), "saved-token")
        # 没有保存目录时从 C 盘根目录扫描命中
        self.assertEqual(core.detect_snowluma_dir({"snowluma_dir": ""}), scanned.resolve())
        self.assertEqual(bridge._load_token(directory=scanned), "scanned-token")

    def test_ensure_bridge_does_not_autostart_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("QQRM_DEV_AUTOSTART", None)
            with mock.patch.object(bridge, "bridge_status", side_effect=bridge.BridgeError("down")):
                with mock.patch.object(bridge, "_port_open", return_value=False):
                    with mock.patch.object(bridge, "subprocess") as fake_sub:
                        fake_sub.Popen.side_effect = AssertionError("must not autostart")
                        with self.assertRaises(bridge.BridgeError) as ctx:
                            core.ensure_bridge()
                        self.assertIn("未检测到运行中的 SnowLuma", str(ctx.exception))
                        fake_sub.Popen.assert_not_called()


class TestSnapshotsAndRestore(CoreTestBase):
    def test_snapshot_parallel_and_local_cache(self):
        md5s = self.install_current(5)
        # 前 2 个放本地缓存，其余走 URL 下载
        bridge.TENCENT_FILES_DIR = self.tmp / "Tencent Files"
        account = bridge.TENCENT_FILES_DIR / "1"
        ori = account / "nt_qq" / "nt_data" / "Emoji" / "personal_emoji" / "Ori"
        ori.mkdir(parents=True)
        for md5 in md5s[:2]:
            (ori / f"{md5}.png").write_bytes(self.data_by_md5[md5])
        db_dir = account / "nt_qq" / "nt_db"
        db_dir.mkdir(parents=True)
        (db_dir / "emoji.db").write_bytes(b"fake-db")
        (db_dir / "emoji.db-wal").write_bytes(b"fake-wal")
        events = []
        result = core.create_snapshot("原始收藏", make_master=True, progress=progress.ProgressReporter(events.append))
        self.assertEqual(result["count"], 5)
        self.assertEqual(result["missing_images"], 0)
        snap = Path(result["path"])
        saved = json.loads((snap / "favorites.json").read_text(encoding="utf-8"))
        self.assertEqual([item["md5"].lower() for item in saved["stickers"]], md5s)
        self.assertEqual([item["source"] for item in saved["stickers"]], ["local_cache", "local_cache", "url", "url", "url"])
        for item in saved["stickers"]:
            self.assertTrue((snap / item["file"]).exists())
        meta = json.loads((snap / "meta.json").read_text(encoding="utf-8"))
        self.assertIn("emoji.db", meta["hashes"])
        self.assertEqual(config.load_state()["master_snapshot"], str(snap))
        image_events = [e for e in events if e["stage"] == "images"]
        self.assertEqual([e["done"] for e in image_events], [1, 2, 3, 4, 5])
        self.assertTrue(all(e["total"] == 5 for e in image_events))

    def test_restore_diff_no_moves(self):
        target_md5s, snapshot = self.make_snapshot_target(5)
        # 模拟被替换成另外 3 个表情
        extras_md5s = []
        for i in range(3):
            data = make_png(900 + i)
            md5 = bridge.md5_bytes(data)
            extras_md5s.append(md5)
            self.data_by_md5[md5] = data
        self.fake.add_md5s(extras_md5s)
        self.fake.add_delay = 0.002
        events = []
        result = core.restore_snapshot(snapshot, progress=progress.ProgressReporter(events.append))
        self.assertEqual(result["deleted"], 3)
        self.assertEqual(result["added"], 5)
        self.assertEqual(result["moves"], 0)
        self.assertTrue(result["elapsed"] >= 0)
        self.assertEqual(self.fake.md5s(), target_md5s)
        add_calls = [p["file"] for a, p in self.fake.calls if a == "add_custom_face"]
        self.assertEqual(len(add_calls), 5)
        stages = [e["stage"] for e in events]
        self.assertIn("analyze", stages)
        self.assertIn("delete", stages)
        self.assertIn("add", stages)
        self.assertIn("done", stages)
        add_events = [e for e in events if e["stage"] == "add"]
        self.assertEqual([e["done"] for e in add_events], [1, 2, 3, 4, 5])
        self.assertTrue(all(e["eta_seconds"] is not None and e["eta_seconds"] >= 0 for e in add_events))
        self.assertEqual(len(core.list_incomplete_ops()), 0)

    def test_restore_minimal_moves(self):
        target_md5s, snapshot = self.make_snapshot_target(4)
        a, b, c, d = target_md5s
        x_data = make_png(777)
        x_md5 = bridge.md5_bytes(x_data)
        self.data_by_md5[x_md5] = x_data
        self.fake.ids = [
            FakeBridge.make_id(c), FakeBridge.make_id(x_md5), FakeBridge.make_id(a),
        ]
        events = []
        result = core.restore_snapshot(snapshot, progress=progress.ProgressReporter(events.append))
        self.assertEqual(result["deleted"], 1)
        self.assertEqual(result["added"], 2)
        # current C,A + add B,D -> C,A,B,D；target A,B,C,D → 保留 A,B，移动 C,D
        self.assertEqual(result["moves"], 2)
        self.assertEqual(self.fake.md5s(), target_md5s)
        move_md5s = [core.emoji_md5(p["emoji_id"]).lower() for a_, p in self.fake.calls if a_ == "move_custom_face_to_front"]
        self.assertEqual(move_md5s, [c, d])

    def test_restore_cancel_and_resume(self):
        target_md5s, snapshot = self.make_snapshot_target(5)
        self.fake.ids = []
        cancel = threading.Event()
        counter = {"n": 0}

        def on_add(_fake):
            counter["n"] += 1
            if counter["n"] >= 2:
                cancel.set()

        self.fake.on_add = on_add
        with self.assertRaises(core.OperationCancelled):
            core.restore_snapshot(snapshot, cancel=cancel)
        ops = core.list_incomplete_ops()
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["status"], "cancelled")
        self.assertLess(len(self.fake.ids), 5)
        # 续跑
        self.fake.on_add = None
        cancel.clear()
        result = core.restore_snapshot(snapshot, cancel=cancel)
        self.assertTrue(result["resumed"])
        self.assertEqual(self.fake.md5s(), target_md5s)
        self.assertEqual(len(core.list_incomplete_ops()), 0)


class TestRotate(CoreTestBase):
    def _install_pool(self, count, start_seed=500):
        items = {}
        md5s = []
        for i in range(count):
            data = make_png(start_seed + i)
            md5 = bridge.md5_bytes(data)
            filename = f"{md5}.png"
            (config.POOL_IMAGES / filename).write_bytes(data)
            items[md5] = {
                "file": filename, "size": len(data), "format": "PNG", "width": 16, "height": 16,
                "sub_type": 1, "summary": "[动画表情]", "is_animated": True, "kind": "sticker",
                "source_type": "group", "source_id": "1", "source_name": "测试群",
            }
            md5s.append(md5)
        config._atomic_json(config.POOL_INDEX, {"version": 1, "items": items})
        return md5s

    def test_rotate_success(self):
        master_md5s, _snapshot = self.make_snapshot_target(4)
        pool_md5s = self._install_pool(3)
        config.save_settings({"only_animated": True, "pick_count": 3, "history_count": 200})
        self.fake.add_delay = 0.002
        events = []
        result = core.rotate(3, progress=progress.ProgressReporter(events.append))
        self.assertEqual(result["count"], 3)
        self.assertEqual(sorted(m.lower() for m in self.fake.md5s()), sorted(m.lower() for m in pool_md5s))
        self.assertNotEqual(sorted(m.lower() for m in self.fake.md5s()), sorted(m.lower() for m in master_md5s))
        state = config.load_state()
        self.assertEqual(len(state["last_selected"]), 3)
        stages = [e["stage"] for e in events]
        self.assertIn("delete", stages)
        self.assertIn("add", stages)
        self.assertIn("done", stages)

    def test_rotate_failure_rolls_back(self):
        master_md5s, _snapshot = self.make_snapshot_target(4)
        pool_md5s = self._install_pool(3)
        config.save_settings({"only_animated": True, "pick_count": 3, "history_count": 200})
        self.fake.fail_add_md5 = pool_md5s[0]
        with self.assertRaises(bridge.BridgeError):
            core.rotate(3)
        # 回滚后与原始收藏一致
        self.assertEqual(self.fake.md5s(), master_md5s)
        self.assertNotIn("last_selected", config.load_state())


class TestCollection(CoreTestBase):
    def _messages(self, count, start_id=1):
        return [
            {"message_id": i, "time": 1000 + i, "message_seq": i, "message": []}
            for i in range(start_id, start_id + count)
        ]

    def test_history_pagination(self):
        messages = self._messages(450)
        calls = []

        def handler(action, params):
            calls.append(dict(params))
            mid = int(params.get("message_id", 0))
            count = int(params.get("count", 200))
            reverse = params.get("reverse_order", True)
            if mid == 0:
                return {"messages": messages[-count:]}
            if reverse is False:
                return {"messages": [m for m in messages if m["message_id"] > mid][:count]}
            older = [m for m in messages if m["message_id"] <= mid]
            return {"messages": older[-count:]}

        self.fake.history_handler = handler
        source = {"key": "group:1", "type": "group", "id": "1", "name": "测试群"}
        got, meta = core.fetch_source_messages(source, 450)
        self.assertEqual(len(got), 450)
        self.assertEqual({m["message_id"] for m in got}, set(range(1, 451)))
        self.assertEqual(meta["mode"], "full")
        self.assertEqual(meta["pages"], 3)
        self.assertTrue(all(int(c["count"]) <= 200 for c in calls))
        self.assertTrue(calls[1]["reverse_order"] is True)
        self.assertGreaterEqual(len(calls), 3)

    def test_incremental_anchor(self):
        messages = self._messages(452)
        calls = []

        def handler(action, params):
            calls.append(dict(params))
            mid = int(params.get("message_id", 0))
            count = int(params.get("count", 200))
            assert params.get("reverse_order") is False
            return {"messages": [m for m in messages if m["message_id"] > mid][:count]}

        self.fake.history_handler = handler
        state = {"version": 1, "sources": {"group:1": {"last_message_id": 450, "last_time": 1450}}}
        source = {"key": "group:1", "type": "group", "id": "1", "name": "测试群"}
        got, meta = core.fetch_source_messages(source, 200, incremental=True, sources_state=state)
        self.assertEqual([m["message_id"] for m in got], [451, 452])
        self.assertEqual(meta["mode"], "incremental")
        self.assertEqual(meta["newest_id"], 452)
        self.assertEqual(calls[0]["message_id"], 450)
        self.assertIs(calls[0]["reverse_order"], False)

    def test_collect_pool_only_animated_and_dedupe(self):
        png1 = make_png(1)
        png2 = make_png(2)
        gif_bytes = b"GIF89a" + b"0" * 20  # 非真实可解析内容，会被判失败；这里只测动画筛选用 PNG
        self.data_by_url = {
            "https://example.invalid/a1": png1,
            "https://example.invalid/a2": png2,
            "https://example.invalid/a3": png1,  # 同内容去重
        }
        messages = [
            {"message_id": 1, "time": 1001, "message": [{"type": "image", "data": {"url": "https://example.invalid/normal1", "file": "n1.jpg", "sub_type": 0, "summary": "[图片]"}}]},
            {"message_id": 2, "time": 1002, "message": [{"type": "image", "data": {"url": "https://example.invalid/a1", "file": "a1.jpg", "sub_type": 1, "summary": "[动画表情]"}}]},
            {"message_id": 3, "time": 1003, "message": [{"type": "image", "data": {"url": "https://example.invalid/a2", "file": "a2.png", "sub_type": 1, "summary": "[动画表情]"}}]},
            {"message_id": 4, "time": 1004, "message": [{"type": "image", "data": {"url": "https://example.invalid/a3", "file": "a3.jpg", "sub_type": 1, "summary": "[动画表情]"}}]},
            {"message_id": 5, "time": 1005, "message": [{"type": "image", "data": {"url": "https://example.invalid/gif11", "file": "g.gif", "sub_type": 11, "summary": "[图片]"}}]},
        ]
        self.fake.history_handler = lambda action, params: {"messages": messages}
        events = []
        stats = core.collect_pool(selected_sources=["group:1"], history_count=200,
                                  progress=progress.ProgressReporter(events.append))
        self.assertEqual(stats["sources"], 1)
        self.assertEqual(stats["skipped_images"], 2)  # sub_type 0 和 11 各一张
        self.assertEqual(stats["new"], 2)
        self.assertEqual(stats["total"], 2)
        pool_items = core.load_pool()
        self.assertEqual(len(pool_items), 2)
        self.assertTrue(all(core._record_is_sticker(item) for item in pool_items))
        saved_state = core._load_sources_state()
        self.assertEqual(saved_state["sources"]["group:1"]["last_message_id"], 5)
        stages = [e["stage"] for e in events]
        self.assertIn("sources", stages)
        self.assertIn("download", stages)
        self.assertIn("done", stages)


if __name__ == "__main__":
    unittest.main(verbosity=2)
