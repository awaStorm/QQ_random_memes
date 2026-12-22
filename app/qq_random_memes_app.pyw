"""QQ 随机收藏表情 app 入口。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import core


def _log(message):
    print("[log] " + str(message), file=sys.stderr, flush=True)


def headless(argv):
    if not argv:
        print("usage: --headless status|sources|collect [N]|snapshot [label]|snapshots|rotate [N]|restore [snapshot_path]|tick|pick|daemon", file=sys.stderr)
        return 2
    command = argv[0]
    try:
        if command == "status":
            print(json.dumps(core.summary(log=_log), ensure_ascii=False))
        elif command == "sources":
            print(json.dumps(core.get_sources(log=_log), ensure_ascii=False))
        elif command == "collect":
            count = int(argv[1]) if len(argv) > 1 else None
            print(json.dumps(core.collect_pool(history_count=count, log=_log), ensure_ascii=False))
        elif command == "snapshot":
            label = argv[1] if len(argv) > 1 else "手动存档"
            make_master = not bool(core.load_state().get("master_snapshot"))
            print(json.dumps(core.create_snapshot(label, make_master=make_master, log=_log), ensure_ascii=False))
        elif command == "snapshots":
            print(json.dumps(core.list_snapshots(), ensure_ascii=False))
        elif command == "rotate":
            count = int(argv[1]) if len(argv) > 1 else None
            print(json.dumps(core.rotate(count, log=_log), ensure_ascii=False))
        elif command == "restore":
            path = argv[1] if len(argv) > 1 else core.load_state().get("master_snapshot")
            if not path:
                raise core.BridgeError("没有可恢复的原始收藏快照")
            print(json.dumps(core.restore_snapshot(path, log=_log), ensure_ascii=False))
        elif command == "tick":
            due, next_time = core.rotation_due()
            result = {"due": due, "next_rotation": next_time.isoformat(timespec="seconds") if next_time else None, "rotated": False}
            if due:
                result["rotate"] = core.rotate(log=_log, auto=True)
                result["rotated"] = True
            print(json.dumps(result, ensure_ascii=False))
        elif command == "pick":
            print(json.dumps(core.random_pick(log=_log), ensure_ascii=False))
        elif command == "daemon":
            _log("后台轮换守护已启动，每 60 秒检查一次")
            while True:
                try:
                    due, _next = core.rotation_due()
                    if due:
                        core.rotate(log=_log, auto=True)
                except Exception as exc:
                    _log("后台检查失败：" + str(exc))
                time.sleep(60)
        else:
            print("unknown command: " + command, file=sys.stderr)
            return 2
        return 0
    except Exception as exc:
        print("[error] " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    if "--headless" in sys.argv:
        raise SystemExit(headless(sys.argv[sys.argv.index("--headless") + 1:]))
    screenshot = None
    if "--screenshot" in sys.argv:
        index = sys.argv.index("--screenshot")
        if index + 1 < len(sys.argv):
            screenshot = sys.argv[index + 1]
    from qt_app import run
    run(screenshot=screenshot)
