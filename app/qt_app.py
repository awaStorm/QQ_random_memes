"""PySide6 现代高 DPI 界面。"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QDialog, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

import core

STYLE = """
QMainWindow, QWidget#root { background: #0b1020; }
QWidget { color: #e5e7eb; font-family: "Microsoft YaHei UI", "Segoe UI"; font-size: 13px; }
QFrame#sidebar { background: #0f172a; border-right: 1px solid #1e293b; }
QFrame#card { background: #111827; border: 1px solid #1e293b; border-radius: 14px; }
QFrame#statCard { background: #0b1220; border: 1px solid #1e293b; border-radius: 10px; }
QLabel#appTitle { font-size: 25px; font-weight: 700; color: #f8fafc; }
QLabel#appSubtitle { color: #94a3b8; font-size: 12px; }
QLabel#pageTitle { font-size: 20px; font-weight: 700; color: #f8fafc; }
QLabel#cardTitle { font-size: 14px; font-weight: 700; color: #f8fafc; }
QLabel#muted { color: #94a3b8; font-size: 12px; }
QLabel#bigNumber { font-size: 28px; font-weight: 700; color: #f8fafc; }
QLabel#pill { background: #172554; color: #93c5fd; border-radius: 10px; padding: 5px 10px; font-size: 12px; }
QLabel#good { color: #34d399; font-size: 12px; }
QLabel#warn { color: #fbbf24; font-size: 12px; }
QPushButton { background: #1f2937; border: 1px solid #334155; border-radius: 9px; padding: 9px 13px; color: #e5e7eb; font-weight: 600; }
QPushButton:hover { background: #273449; border-color: #475569; }
QPushButton:pressed { background: #172033; }
QPushButton#primary { background: #4f46e5; border-color: #6366f1; color: white; }
QPushButton#primary:hover { background: #6366f1; }
QPushButton#accent { background: #0f766e; border-color: #14b8a6; color: white; }
QPushButton#accent:hover { background: #0d9488; }
QPushButton#warning { background: #b45309; border-color: #f59e0b; color: white; }
QPushButton#warning:hover { background: #d97706; }
QPushButton:disabled { background: #0f172a; color: #64748b; border-color: #1e293b; }
QSpinBox { background: #0b1220; border: 1px solid #334155; border-radius: 8px; padding: 5px 8px; color: #e5e7eb; min-height: 24px; }
QSpinBox:focus { border-color: #6366f1; }
QListWidget, QTableWidget, QPlainTextEdit { background: #0b1220; border: 1px solid #1e293b; border-radius: 10px; padding: 5px; selection-background-color: #312e81; selection-color: #eef2ff; }
QListWidget::item { padding: 6px 4px; border-radius: 6px; }
QListWidget::item:hover { background: #111c33; }
QHeaderView::section { background: #0f172a; color: #94a3b8; border: none; border-bottom: 1px solid #1e293b; padding: 7px; font-weight: 600; }
QTableWidget { gridline-color: #172033; }
QCheckBox { spacing: 8px; color: #e5e7eb; }
QScrollBar:vertical { background: #0b1220; width: 10px; border-radius: 5px; }
QScrollBar::handle:vertical { background: #334155; border-radius: 5px; min-height: 24px; }
QDialog#guideDialog { background: #0f172a; }
QLabel#dialogBadge { background: #172554; color: #93c5fd; border-radius: 9px; padding: 4px 10px; font-size: 12px; font-weight: 600; }
QLabel#dialogTitle { font-size: 21px; font-weight: 700; color: #f8fafc; }
QLabel#dialogBody { color: #cbd5e1; font-size: 13px; }
QLabel#dialogStep { background: #111c33; border: 1px solid #1e293b; border-radius: 10px; padding: 10px 12px; color: #e2e8f0; font-size: 13px; }
QLabel#dialogHint { color: #94a3b8; font-size: 12px; }
"""


class Worker(QThread):
    log = Signal(str)
    ok = Signal(object)
    fail = Signal(str)

    def __init__(self, function):
        super().__init__()
        self.function = function

    def run(self):
        try:
            result = self.function(self.log.emit)
            self.ok.emit(result)
        except Exception as exc:
            self.fail.emit(str(exc))


def make_card(parent=None):
    frame = QFrame(parent)
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(10)
    return frame, layout


def find_guide_file():
    """定位 SnowLuma安装指引.md（源码运行在项目根目录；打包后在 exe 同目录）。"""
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "SnowLuma安装指引.md")
    candidates.extend([
        core.WORKSPACE / "SnowLuma安装指引.md",
        core.APP_DIR / "SnowLuma安装指引.md",
        core.APP_DIR.parent / "SnowLuma安装指引.md",
    ])
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


def open_guide_file(parent=None):
    """用系统默认程序打开 SnowLuma 安装指引 Markdown，失败时给出提示。"""
    path = find_guide_file()
    if not path.exists():
        QMessageBox.warning(
            parent,
            "找不到安装指引",
            f"未找到安装指引文件：\n{path}\n\n请确认 `SnowLuma安装指引.md` 与程序放在一起。",
        )
        return False
    opened = False
    try:
        opened = bool(QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))))
    except Exception:
        opened = False
    if not opened:
        try:
            os.startfile(str(path))
            opened = True
        except Exception:
            opened = False
    if not opened:
        QMessageBox.information(
            parent,
            "安装指引位置",
            f"无法自动打开，请手动打开这个文件：\n{path}",
        )
        return False
    return True


class FirstRunGuideDialog(QDialog):
    """首次启动时的 SnowLuma 配置提醒弹窗。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("guideDialog")
        self.setWindowTitle("首次使用：请先配置 SnowLuma")
        self.setModal(True)
        self.setFixedWidth(580)
        self.guide_opened = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 22)
        layout.setSpacing(12)

        badge = QLabel("首次启动 · 使用前必读")
        badge.setObjectName("dialogBadge")
        badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        layout.addWidget(badge)

        title = QLabel("先配置 SnowLuma，再开始使用")
        title.setObjectName("dialogTitle")
        layout.addWidget(title)

        body = QLabel(
            "本工具需要先在本机安装并启动 SnowLuma（第三方 QQ 桥接工具），才能读取和更换你的 QQ 收藏表情。"
            "配置方法都写在《SnowLuma安装指引.md》里，跟着点就行。"
        )
        body.setObjectName("dialogBody")
        body.setWordWrap(True)
        layout.addWidget(body)

        steps = QLabel(
            "① 去 GitHub 下载 SnowLuma 压缩包并解压（推荐解压到 C:\\SnowLuma，也可自选位置）\n"
            "② 双击 launcher.bat，按指引在浏览器 WebUI 里登录并加载 QQ\n"
            "③ 等 SnowLuma 显示「已在线」后，回到本工具点「连接 / 刷新状态」"
        )
        steps.setObjectName("dialogStep")
        steps.setWordWrap(True)
        layout.addWidget(steps)

        hint = QLabel("提示：以后忘了怎么配置，随时可以点左下角的「SnowLuma 安装指引」按钮再次打开。")
        hint.setObjectName("dialogHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        guide_button = QPushButton("打开 SnowLuma 配置指引")
        guide_button.setObjectName("primary")
        guide_button.setDefault(True)
        guide_button.clicked.connect(self._open_guide)
        later_button = QPushButton("稍后配置")
        later_button.clicked.connect(self.reject)
        buttons.addWidget(guide_button)
        buttons.addWidget(later_button)
        layout.addSpacing(4)
        layout.addLayout(buttons)

    def _open_guide(self):
        if open_guide_file(self):
            self.guide_opened = True
            self.accept()


class MainWindow(QMainWindow):
    def __init__(self, screenshot_mode=False):
        super().__init__()
        self.setWindowTitle(f"QQ 随机收藏表情 v{core.VERSION}")
        self.resize(1260, 850)
        self.setMinimumSize(1120, 760)
        self.task = None
        self.sources_loaded = False
        self.last_schedule_warn = 0.0
        self.screenshot_mode = bool(screenshot_mode)
        self.first_run_pending = not self.screenshot_mode and not bool(core.load_state().get("guide_popup_shown"))
        self.mini_timer = QTimer(self)
        self.mini_timer.timeout.connect(self.check_schedule)
        self.mini_timer.start(30000)
        self._build_ui()
        if self.first_run_pending:
            QTimer.singleShot(250, self.show_first_run_guide)
        else:
            self.refresh_all()

    # ---------- UI ----------
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_sidebar())
        outer.addWidget(self._build_main(), 1)

    def _build_sidebar(self):
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(292)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(22, 24, 22, 22)
        layout.setSpacing(14)

        title = QLabel("随机收藏")
        title.setObjectName("appTitle")
        layout.addWidget(title)
        subtitle = QLabel("QQ 收藏栏轮换与存档")
        subtitle.setObjectName("appSubtitle")
        layout.addWidget(subtitle)

        account_card, account_layout = make_card()
        self.account_label = QLabel("正在连接当前 QQ ...")
        self.account_label.setObjectName("cardTitle")
        account_layout.addWidget(self.account_label)
        self.favorites_label = QLabel("收藏 0 个")
        self.favorites_label.setObjectName("muted")
        account_layout.addWidget(self.favorites_label)
        layout.addWidget(account_card)

        stats = QGridLayout()
        stats.setSpacing(10)
        self.pool_stat = self._stat_card("表情池", "0")
        self.snapshot_stat = self._stat_card("快照", "0")
        stats.addWidget(self.pool_stat[0], 0, 0)
        stats.addWidget(self.snapshot_stat[0], 0, 1)
        layout.addLayout(stats)

        next_card, next_layout = make_card()
        label = QLabel("下次自动轮换")
        label.setObjectName("muted")
        next_layout.addWidget(label)
        self.next_label = QLabel("未开启")
        self.next_label.setObjectName("good")
        self.next_label.setWordWrap(True)
        next_layout.addWidget(self.next_label)
        layout.addWidget(next_card)

        self.refresh_button = QPushButton("连接 / 刷新状态")
        self.refresh_button.clicked.connect(self.refresh_all)
        layout.addWidget(self.refresh_button)
        guide_button = QPushButton("SnowLuma 安装指引")
        guide_button.clicked.connect(self.open_guide)
        layout.addWidget(guide_button)
        open_button = QPushButton("打开数据目录")
        open_button.clicked.connect(self.open_data_dir)
        layout.addWidget(open_button)
        layout.addStretch(1)

        hint = QLabel("提示：更换前会自动存档原始收藏；\n恢复会全量还原选中存档并暂停下一次轮换倒计时。\n若桌面收藏面板未刷新，关闭再打开面板一次即可。")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return sidebar

    def _stat_card(self, title, value):
        frame = QFrame()
        frame.setObjectName("statCard")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(2)
        value_label = QLabel(value)
        value_label.setObjectName("bigNumber")
        title_label = QLabel(title)
        title_label.setObjectName("muted")
        layout.addWidget(value_label)
        layout.addWidget(title_label)
        return frame, value_label

    def _build_main(self):
        main = QWidget()
        layout = QVBoxLayout(main)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(14)

        header = QHBoxLayout()
        page_title = QLabel("收藏栏控制台")
        page_title.setObjectName("pageTitle")
        header.addWidget(page_title)
        header.addStretch(1)
        self.status_pill = QLabel("准备中")
        self.status_pill.setObjectName("pill")
        header.addWidget(self.status_pill)
        layout.addLayout(header)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.btn_oneclick = self._action_button("一键采集并更换", "primary", self.on_oneclick)
        self.btn_snapshot = self._action_button("存档当前收藏", "accent", self.on_snapshot)
        self.btn_collect = self._action_button("采集聊天表情", "", self.on_collect)
        self.btn_rotate = self._action_button("立即随机更换", "warning", self.on_rotate)
        self.btn_restore = self._action_button("恢复选中存档", "", self.on_restore)
        for button in (self.btn_oneclick, self.btn_snapshot, self.btn_collect, self.btn_rotate, self.btn_restore):
            actions.addWidget(button, 1)
        layout.addLayout(actions)

        content = QHBoxLayout()
        content.setSpacing(14)
        content.addWidget(self._build_sources_column(), 5)
        content.addWidget(self._build_right_column(), 6)
        layout.addLayout(content, 1)

        log_card, log_layout = make_card()
        log_title = QLabel("运行日志")
        log_title.setObjectName("cardTitle")
        log_layout.addWidget(log_title)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(1500)
        self.log_view.setFixedHeight(140)
        self.log_view.setFont(QFont("Consolas", 9))
        log_layout.addWidget(self.log_view)
        layout.addWidget(log_card)
        return main

    def _action_button(self, text, kind, callback):
        button = QPushButton(text)
        if kind:
            button.setObjectName(kind)
        button.clicked.connect(callback)
        return button

    def _build_sources_column(self):
        card, layout = make_card()
        title = QLabel("表情池采集")
        title.setObjectName("cardTitle")
        layout.addWidget(title)
        subtitle = QLabel("从选中的群聊和私聊历史里只收集 QQ「动画表情」（sub_type=1 / [动画表情]），普通聊天图片会被跳过；按内容 MD5 去重。")
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        self.source_list = QListWidget()
        self.source_list.setMinimumHeight(190)
        layout.addWidget(self.source_list, 1)

        row = QHBoxLayout()
        select_all = QPushButton("全选")
        select_all.clicked.connect(lambda: self._set_all_sources(True))
        clear_all = QPushButton("清空")
        clear_all.clicked.connect(lambda: self._set_all_sources(False))
        row.addWidget(select_all)
        row.addWidget(clear_all)
        row.addStretch(1)
        layout.addLayout(row)

        depth_row = QHBoxLayout()
        depth_row.addWidget(QLabel("每个来源读取最近"))
        self.history_spin = QSpinBox()
        self.history_spin.setRange(10, 500)
        self.history_spin.setSingleStep(10)
        self.history_spin.setValue(80)
        self.history_spin.setFixedWidth(88)
        depth_row.addWidget(self.history_spin)
        depth_row.addWidget(QLabel("条消息"))
        depth_row.addStretch(1)
        layout.addLayout(depth_row)

        self.only_animated_check = QCheckBox("仅收集动画表情（跳过普通图片，推荐）")
        self.only_animated_check.setChecked(True)
        layout.addWidget(self.only_animated_check)

        self.pool_label = QLabel("去重表情池：0 个")
        self.pool_label.setObjectName("muted")
        layout.addWidget(self.pool_label)
        return card

    def _build_right_column(self):
        column = QWidget()
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        rotation_card, rotation_layout = make_card()
        title_row = QHBoxLayout()
        title = QLabel("自动轮换")
        title.setObjectName("cardTitle")
        title_row.addWidget(title)
        title_row.addStretch(1)
        self.auto_check = QCheckBox("开启自动轮换")
        title_row.addWidget(self.auto_check)
        rotation_layout.addLayout(title_row)

        setting_row = QHBoxLayout()
        setting_row.addWidget(QLabel("每"))
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 60)
        self.interval_spin.setValue(3)
        self.interval_spin.setFixedWidth(74)
        setting_row.addWidget(self.interval_spin)
        setting_row.addWidget(QLabel("天，全量替换为"))
        self.pick_spin = QSpinBox()
        self.pick_spin.setRange(1, 50)
        self.pick_spin.setValue(5)
        self.pick_spin.setFixedWidth(74)
        setting_row.addWidget(self.pick_spin)
        setting_row.addWidget(QLabel("个随机表情"))
        setting_row.addStretch(1)
        rotation_layout.addLayout(setting_row)

        footer_row = QHBoxLayout()
        self.next_inline = QLabel("未开启自动轮换")
        self.next_inline.setObjectName("muted")
        footer_row.addWidget(self.next_inline)
        footer_row.addStretch(1)
        save_button = QPushButton("保存设置")
        save_button.clicked.connect(self.save_settings_from_ui)
        footer_row.addWidget(save_button)
        rotation_layout.addLayout(footer_row)
        layout.addWidget(rotation_card)

        snapshot_card, snapshot_layout = make_card()
        snap_title = QLabel("收藏快照")
        snap_title.setObjectName("cardTitle")
        snapshot_layout.addWidget(snap_title)
        snap_hint = QLabel("“原始”标记是最早的完整存档；恢复会全量还原该快照的图片与顺序。")
        snap_hint.setObjectName("muted")
        snap_hint.setWordWrap(True)
        snapshot_layout.addWidget(snap_hint)

        self.snapshot_table = QTableWidget(0, 4)
        self.snapshot_table.setHorizontalHeaderLabels(["存档", "数量", "创建时间", "标记"])
        self.snapshot_table.verticalHeader().setVisible(False)
        self.snapshot_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.snapshot_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.snapshot_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.snapshot_table.setShowGrid(False)
        self.snapshot_table.setMinimumHeight(150)
        header = self.snapshot_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        snapshot_layout.addWidget(self.snapshot_table, 1)
        layout.addWidget(snapshot_card, 1)
        return column

    # ---------- helpers ----------
    def log(self, message):
        self.log_view.appendPlainText(datetime.now().strftime("%H:%M:%S") + "  " + str(message))

    def open_data_dir(self):
        core.DATA_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(core.DATA_DIR)))

    def open_guide(self):
        open_guide_file(self)

    def show_first_run_guide(self):
        if self.screenshot_mode:
            return
        state = core.load_state()
        if state.get("guide_popup_shown"):
            return
        dialog = FirstRunGuideDialog(self)
        dialog.exec()
        state = core.load_state()
        state["guide_popup_shown"] = True
        core.save_state(state)
        if dialog.guide_opened:
            self.log("已打开 SnowLuma 安装指引；完成配置后点击「连接 / 刷新状态」")
        else:
            self.log("首次使用提示：请先安装并启动 SnowLuma；可随时点击「SnowLuma 安装指引」查看配置方法")
        self.refresh_all()

    def set_busy(self, busy, title=""):
        if title:
            self.status_pill.setText(title)
        for button in (self.btn_oneclick, self.btn_snapshot, self.btn_collect, self.btn_rotate, self.btn_restore, self.refresh_button):
            button.setEnabled(not busy)

    def run_task(self, title, function, on_ok=None, refresh=True, quiet_fail=False):
        if self.task is not None and self.task.isRunning():
            self.log("当前有任务在运行，请等待完成")
            return
        self.set_busy(True, title)
        self.log("开始：" + title)
        worker = Worker(function)
        self.task = worker
        worker.log.connect(self.log)

        def success(result):
            self._finish_task()
            try:
                if on_ok:
                    on_ok(result)
            except Exception as exc:
                self.log(f"后处理失败：{exc}")
            if refresh:
                self.refresh_all()

        def failure(error):
            self._finish_task()
            self.log(f"{title}失败：{error}")
            if not quiet_fail:
                QMessageBox.warning(self, "操作失败", f"{title}失败：\n{error}")
            if refresh:
                self.refresh_all()

        worker.ok.connect(success)
        worker.fail.connect(failure)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _finish_task(self):
        self.task = None
        self.set_busy(False, "就绪")

    def _set_all_sources(self, checked):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for index in range(self.source_list.count()):
            self.source_list.item(index).setCheckState(state)

    def selected_source_keys(self):
        keys = []
        for index in range(self.source_list.count()):
            item = self.source_list.item(index)
            if item.checkState() == Qt.CheckState.Checked:
                keys.append(item.data(Qt.ItemDataRole.UserRole))
        return keys

    def save_settings_from_ui(self):
        settings = {
            "interval_days": int(self.interval_spin.value()),
            "pick_count": int(self.pick_spin.value()),
            "auto_enabled": bool(self.auto_check.isChecked()),
            "history_count": int(self.history_spin.value()),
            "selected_sources": self.selected_source_keys(),
            "only_animated": bool(self.only_animated_check.isChecked()),
        }
        saved = core.save_settings(settings)
        self.log(f"设置已保存：每 {saved['interval_days']} 天，每次 {saved['pick_count']} 个，自动轮换={'开' if saved['auto_enabled'] else '关'}")
        next_time = core.next_rotation_time()
        if next_time:
            text = next_time.strftime("%Y-%m-%d %H:%M")
            self.next_label.setText(text)
            self.next_inline.setText("下次轮换：" + text)
        else:
            self.next_label.setText("未开启")
            self.next_inline.setText("未开启自动轮换")

    def _apply_settings_ui(self, settings):
        self.interval_spin.setValue(int(settings.get("interval_days", 3)))
        self.pick_spin.setValue(int(settings.get("pick_count", 5)))
        self.history_spin.setValue(int(settings.get("history_count", 80)))
        self.only_animated_check.setChecked(bool(settings.get("only_animated", True)))
        self.auto_check.setChecked(bool(settings.get("auto_enabled", False)))

    def populate_sources(self, sources, selected_keys):
        current_keys = {self.source_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.source_list.count())}
        new_groups = sources.get("groups", [])
        new_friends = sources.get("friends", [])
        new_keys = {item["key"] for item in new_groups + new_friends}
        if self.sources_loaded and current_keys == new_keys:
            return
        self.source_list.clear()
        chosen = set(selected_keys or [])
        use_all = not chosen
        for group in new_groups:
            item = QListWidgetItem(f"群  {group['name']}  ·  {group['extra']}")
            item.setData(Qt.ItemDataRole.UserRole, group["key"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if (use_all or group["key"] in chosen) else Qt.CheckState.Unchecked)
            self.source_list.addItem(item)
        for friend in new_friends:
            item = QListWidgetItem(f"好友  {friend['name']}")
            item.setData(Qt.ItemDataRole.UserRole, friend["key"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if (use_all or friend["key"] in chosen) else Qt.CheckState.Unchecked)
            self.source_list.addItem(item)
        self.sources_loaded = True

    def apply_summary(self, data):
        if not isinstance(data, dict):
            return
        account = data.get("account") or {}
        self.account_label.setText(f"{account.get('nickname', '')} · {account.get('user_id', '')}")
        self.favorites_label.setText(f"当前收藏 {data.get('favorites', 0)} 个")
        self.pool_stat[1].setText(str(data.get("pool", 0)))
        self.snapshot_stat[1].setText(str(data.get("snapshots", 0)))
        self.pool_label.setText(f"去重表情池：{data.get('pool', 0)} 个")
        settings = data.get("settings") or {}
        if "interval_days" in settings:
            self._apply_settings_ui(settings)
        if data.get("next_rotation"):
            try:
                next_dt = datetime.fromisoformat(data["next_rotation"])
                text = next_dt.strftime("%Y-%m-%d %H:%M")
                self.next_label.setText(text)
                self.next_inline.setText("下次轮换：" + text)
            except Exception:
                self.next_label.setText(str(data["next_rotation"]))
        else:
            self.next_label.setText("未开启")
            self.next_inline.setText("未开启自动轮换")
        self.status_pill.setText("已连接")

    def refresh_all(self):
        def fetch(log):
            log("刷新状态 ...")
            summary_data = core.summary(log=log)
            sources = core.get_sources(log=log)
            snapshots = core.list_snapshots()
            return {"summary": summary_data, "sources": sources, "snapshots": snapshots}
        self.run_task("刷新状态", fetch, self._apply_refreshed, refresh=False)

    def _apply_refreshed(self, data):
        if not data:
            return
        self._apply_settings_ui(data["summary"].get("settings", {}))
        self.populate_sources(data["sources"], data["summary"].get("settings", {}).get("selected_sources", []))
        self.apply_summary(data["summary"])
        self.populate_snapshots(data["snapshots"])

    def populate_snapshots(self, snapshots):
        self.snapshots = snapshots
        self.snapshot_table.setRowCount(len(snapshots))
        selected_row = 0
        for row, item in enumerate(snapshots):
            name = item.get("label") or item["name"]
            created = (item.get("created_at") or "").replace("T", " ")[:19]
            values = [name, str(item.get("count", 0)), created, "原始" if item.get("is_master") else ""]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | (Qt.AlignmentFlag.AlignLeft if col == 0 else Qt.AlignmentFlag.AlignCenter))
                cell.setData(Qt.ItemDataRole.UserRole, item["path"])
                self.snapshot_table.setItem(row, col, cell)
            if item.get("is_master"):
                selected_row = row
        if snapshots:
            self.snapshot_table.selectRow(selected_row)

    def selected_snapshot_path(self):
        row = self.snapshot_table.currentRow()
        if row < 0:
            return None
        item = self.snapshot_table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    # ---------- actions ----------
    def on_collect(self):
        self.save_settings_from_ui()
        selected = self.selected_source_keys()
        count = int(self.history_spin.value())
        self.run_task("采集聊天表情", lambda log: core.collect_pool(selected, count, log=log), self._after_collect)

    def _after_collect(self, stats):
        self.log(f"采集结果：新增 {stats['new']}，重复 {stats['existing']}，跳过普通图片 {stats.get('skipped_images', 0)}，去重池 {stats['total']} 个")

    def on_snapshot(self):
        make_master = not bool(core.load_state().get("master_snapshot"))
        self.run_task("存档当前收藏", lambda log: core.create_snapshot("收藏存档", make_master=make_master, log=log), self._after_snapshot)

    def _after_snapshot(self, result):
        self.log(f"已存档 {result['count']} 个收藏，缺失图片 {result['missing_images']}")

    def on_rotate(self):
        self.save_settings_from_ui()
        count = int(self.pick_spin.value())
        self.run_task("随机全量替换", lambda log: core.rotate(count, log=log), self._after_rotate)

    def _after_rotate(self, result):
        self.log(f"已替换为 {result['count']} 个随机表情，原收藏快照：{Path(result['snapshot']).name}")

    def on_restore(self):
        path = self.selected_snapshot_path()
        if not path:
            QMessageBox.information(self, "请选择快照", "先在快照列表里选中一个要恢复的存档。")
            return
        self.save_settings_from_ui()
        self.run_task("恢复收藏快照", lambda log: core.restore_snapshot(path, log=log), self._after_restore)

    def _after_restore(self, result):
        self.log(f"已恢复 {result['count']} 个收藏，快照：{Path(result['snapshot']).name}")

    def on_oneclick(self):
        self.save_settings_from_ui()
        selected = self.selected_source_keys()
        history_count = int(self.history_spin.value())
        pick_count = int(self.pick_spin.value())

        def work(log):
            log("一键流程：先采集聊天表情 ...")
            collected = core.collect_pool(selected, history_count, log=log)
            log("一键流程：采集完成，开始随机全量替换 ...")
            rotated = core.rotate(pick_count, log=log)
            return {"collect": collected, "rotate": rotated}

        self.run_task("一键采集并更换", work, self._after_oneclick)

    def _after_oneclick(self, result):
        collected = result["collect"]
        rotated = result["rotate"]
        self.log(f"一键完成：采集新增 {collected['new']}，池 {collected['total']}；替换 {rotated['count']} 个")

    def check_schedule(self):
        if self.task is not None and self.task.isRunning():
            return
        due, next_time = core.rotation_due()
        if not due:
            return
        need = int(core.load_settings().get("pick_count", 5))
        pool_count = len(core.load_pool())
        if pool_count < need:
            now_ts = datetime.now().timestamp()
            if now_ts - self.last_schedule_warn > 300:
                self.last_schedule_warn = now_ts
                self.log(f"自动轮换到期，但表情池只有 {pool_count} 张，不足 {need} 张；请先采集")
            return
        self.log("自动轮换到期，开始在后台执行 ...")
        self.run_task("自动轮换", lambda log: core.rotate(log=log, auto=True), self._after_rotate, quiet_fail=True)


def run(screenshot=None):
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet(STYLE)
    window = MainWindow(screenshot_mode=bool(screenshot))
    window.show()
    if screenshot:
        def capture():
            try:
                window.grab().save(screenshot)
            finally:
                app.quit()
        QTimer.singleShot(2800, capture)
    app.exec()
