# QQ 随机收藏表情（QQ_random_memes）

一个 Windows 桌面小工具：先把 QQ「收藏表情」完整存档，再从群聊 / 私聊里只收集 QQ「动画表情」组成去重表情池，按需把整个收藏栏随机替换成 `n` 个表情；支持一键恢复到任意快照、按 `n` 天定时轮换。

> 当前状态：项目正在重构中（v2 核心性能 / 新界面 / 打包发布进行中）。仓库目前提供现行桌面版源码和《SnowLuma 安装指引》；一键使用的 exe 发布包将在后续 Release 提供。

## 功能

- **收藏存档**：把当前收藏图片、顺序、原始数据库副本保存成带时间戳的快照；最早一份作为「原始收藏」，之后可随时一键恢复。
- **动画表情采集**：读取选中群聊 / 好友的最近聊天记录，只收 QQ 分类为「动画表情」的消息（`sub_type=1` / `summary="[动画表情]"` / `mface`），按内容 MD5 去重；普通聊天图片、普通 GIF 图片不会进入表情池。
- **随机全量替换**：用表情池里随机抽取的 `n` 个表情替换当前全部收藏，失败自动回滚到原始快照。
- **定时轮换**：按设定的天数间隔自动更换收藏。
- **多快照恢复**：恢复任意快照的图片与顺序，校验逐项一致。
- **首次启动提醒**：第一次打开会弹出配置提醒，按钮可直接打开《SnowLuma 安装指引.md》；之后随时可从侧边栏「SnowLuma 安装指引」再次打开。

## 使用前准备：安装并启动 SnowLuma

本工具读写 QQ 收藏需要通过第三方桥接工具 **SnowLuma**（本项目不内置、不自动下载它）。请按下面的小白指引操作：

👉 **[SnowLuma 安装指引](SnowLuma安装指引.md)**

简要流程：GitHub 下载 SnowLuma → 解压到任意文件夹（推荐 `C:\SnowLuma`）→ 双击 `launcher.bat` → 浏览器 `http://localhost:5099` 登录并改密 → 「进程注入」加载 QQ → 确认账号已在线 → 打开本工具。

## 从源码运行（当前阶段）

环境要求：Windows 10/11 x64、电脑版 QQ（NT 版）已登录并保持运行、SnowLuma 已启动且 QQ 已在线。

1. 安装 Python 3.10 或更高版本。
2. 安装依赖：

   ```bat
   pip install -r requirements.txt
   ```

3. 启动 SnowLuma（详见安装指引，保持黑窗运行）。
4. 双击根目录的 `随机收藏表情.bat`；或执行：

   ```bat
   python app\qq_random_memes_app.pyw
   ```

命令行用法（排障 / 脚本）：

```bat
python app\qq_random_memes_app.pyw --headless status
python app\qq_random_memes_app.pyw --headless snapshot 原始收藏
python app\qq_random_memes_app.pyw --headless collect 200
python app\qq_random_memes_app.pyw --headless rotate 5
python app\qq_random_memes_app.pyw --headless restore
```

数据和配置保存在 `app/data/`（表情池、快照、设置、日志），无法从仓库获取，迁移时请单独备份该目录。

## 目录结构

```
随机收藏表情.bat            启动脚本
app/core.py                 核心逻辑（桥接连接、采集、快照、替换、恢复、轮换）
app/qt_app.py               PySide6 桌面界面
app/qq_random_memes_app.pyw 主入口（GUI / --headless）
app/run_app.bat             应用内启动脚本
SnowLuma安装指引.md          SnowLuma 小白安装指引（含图示占位）
docs/images/snowluma/       安装指引图示
requirements.txt            源码运行依赖
```

## 注意事项

- 只收集 QQ「动画表情」，普通图片不会进入表情池。
- 通过接口修改收藏后，电脑 QQ 的收藏面板可能需要关掉再打开一次才会刷新（手机端即时生效）。
- SnowLuma 默认监听 `0.0.0.0:3000/3001`，本工具只连接本机 `127.0.0.1:3000`；公共网络下建议在防火墙限制或改监听地址（见安装指引 Q9）。
- 本项目与腾讯 / QQ 无关联。SnowLuma 是第三方项目，遵循其自身许可（非商业用途），本仓库不包含也不分发 SnowLuma 的任何文件。请遵守 QQ 用户协议和当地法律法规，仅供学习与个人使用。
