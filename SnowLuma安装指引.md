# SnowLuma 安装指引（小白照着点就行）

> 适用系统：Windows 10 / 11（64 位）
> 首次安装大约 10 分钟；装好以后每次使用只要 3 步（见文末）。
> 本指引会帮你装一个叫 **SnowLuma** 的桥接工具，它是「随机收藏表情」App 用来读写你 QQ 收藏表情的中间人。
> 本文的图片先用「图示占位」标出，图片放到 `docs/images/snowluma/` 后会自动显示。

**开始前必看（3 句话）**

- SnowLuma 是第三方工具，不是腾讯官方软件；上游已停止公开分发，本指引使用社区 GitHub 归档镜像（[XingYunStar/snowluma](https://github.com/XingYunStar/snowluma)）。请只从本文给出的 GitHub 地址下载，不要用来路不明的网盘包或群文件包。
- 电脑版 QQ（QQ NT）必须已经安装、已经登录，并在整个过程中保持运行。
- 目前验证过的 QQ 版本是 **9.9.27-45758**；其他版本大概率也能用，但不保证，遇到问题带上 QQ 版本号反馈。

---

## 第 1 步：去 GitHub 下载 SnowLuma 压缩包

1. 打开电脑浏览器，在最上面的地址栏输入下面这个网址，按回车：

   ```
   https://github.com/XingYunStar/snowluma/releases
   ```

2. 页面会打开 Releases（发布版）列表，里面只有一个版本 **v2.4.2**。在它下面找到 **Assets**（资源）列表（如果看不到资源列表，点一下 `v2.4.2` 卡片把它展开）。

   ![图 1：GitHub Releases 页面，v2.4.2 与展开的 Assets 列表](docs/images/snowluma/01-github-releases.png)

   > **图示占位 1（待补图）**
   > 文件：`docs/images/snowluma/01-github-releases.png`
   > 应展示：GitHub Releases 页面，能看到 `v2.4.2` 标题和展开后的 Assets 文件列表。

3. 在 Assets 里找到这个文件，点它下载（大约 43 MB）：

   ```
   SnowLuma-v2.4.2-win-x64.zip
   ```

   ![图 2：Assets 列表，圈出 SnowLuma-v2.4.2-win-x64.zip](docs/images/snowluma/02-assets-download.png)

   > **图示占位 2（待补图）**
   > 文件：`docs/images/snowluma/02-assets-download.png`
   > 应展示：Assets 列表局部放大，用红框/箭头圈出 `SnowLuma-v2.4.2-win-x64.zip`。

   **注意别下错：**
   - 不要下 `SnowLuma-v2.4.2-win-x64-lite.zip`（这是精简版，还要自己装 Node.js，麻烦）。
   - 不要下带 `linux` / `arm64` / `docker` 的（不是 Windows 用的）。
   - 不要点 `Source code (zip)` / `Source code (tar.gz)`（那是源码，不是能直接用的程序）。
   - 如果浏览器提示「通常不会下载 .zip」或「不常见下载」，点 **保留 / 仍然下载**。

4. （可选，懂命令行再做）校验文件有没有下坏：按 `Win + R`，输入 `cmd` 回车，执行：

   ```bat
   certutil -hashfile "%USERPROFILE%\Downloads\SnowLuma-v2.4.2-win-x64.zip" SHA256
   ```

   输出应当等于：

   ```
   0912926c5e73260f35b000278a8658493fc9452f36782c32fa86f0e825bad81a
   ```

   对不上就删掉重新下。

---

## 第 2 步：解压到一个文件夹（推荐 `C:\SnowLuma`，也可以自选位置）

> 位置不用死磕 `C:\SnowLuma`：可以解压到任意你喜欢的文件夹（比如 `D:\Tools\SnowLuma`）。本 App 默认会先找 `C:\SnowLuma`，再在 C 盘根目录下找名字带 SnowLuma 的文件夹；都没找到时，可以在 App 的「未连接引导页」点 **「选择 SnowLuma 文件夹」** 指定你实际解压的位置，App 会记住。放在 `C:\SnowLuma` 只是最省事。

1. 推荐做法：打开「此电脑」→ 进入 **C 盘** → 在空白处右键 → **新建 → 文件夹** → 把文件夹改名为 `SnowLuma`，这样你就有了 `C:\SnowLuma`。也可以直接在任意位置新建一个文件夹（例如 `D:\Tools\SnowLuma`），**记住它的完整路径**就行。

2. 打开「下载」文件夹，找到刚才下载的 `SnowLuma-v2.4.2-win-x64.zip`，**右键 → 全部解压缩**。把解压目标路径改成你刚才选定的文件夹（推荐填 `C:\SnowLuma`），然后点「提取」。

3. 打开这个文件夹，确认你能**直接**看到这些文件和文件夹：

   ```
   launcher.bat
   node.exe
   index.mjs
   package.json
   client\
   native\
   EULA.md
   ```

   ![图 3：解压后的 SnowLuma 文件夹内容，能看到 launcher.bat](docs/images/snowluma/03-folder-after-extract.png)

   > **图示占位 3（待补图）**
   > 文件：`docs/images/snowluma/03-folder-after-extract.png`
   > 应展示：资源管理器中你解压 SnowLuma 的文件夹（示例 `C:\SnowLuma`），能看到 `launcher.bat`、`node.exe`、`index.mjs`、`client`、`native` 等。

   **如果打开后里面只有一层文件夹**（比如 `C:\SnowLuma\SnowLuma-v2.4.2-win-x64\...`）：进入那一层，按 `Ctrl + A` 全选，`Ctrl + X` 剪切，回到你选定的 SnowLuma 文件夹（如 `C:\SnowLuma`），`Ctrl + V` 粘贴，把文件挪上来。
   **不要**直接在压缩包预览窗口里双击 `launcher.bat`，必须先解压。

4. 记住这个文件夹的完整路径（例如 `C:\SnowLuma`）。如果后面 App 没有自动找到它，就在 App 的未连接引导页里选这个文件夹。
   > 下文里凡是写 `C:\SnowLuma` 的地方，如果你解压到了别的位置，自动替换成你的实际路径即可（比如 `D:\Tools\SnowLuma`）。

---

## 第 3 步：双击启动 SnowLuma（黑窗不要关）

1. 确认电脑版 QQ 已经登录，并且正在运行（右下角托盘或任务栏里有 QQ 图标）。

2. 打开 `C:\SnowLuma`，双击 **`launcher.bat`**。

3. 这时会弹出一个**黑色的命令行窗口**。**这个黑窗就是 SnowLuma 本体，不要关闭它**，用的时候最小化就行。第一次启动它会在同目录自动生成 `config`、`data`、`logs` 三个文件夹。

   - 如果 Windows 弹出蓝色提示「Windows 已保护你的电脑」（SmartScreen）：点 **更多信息** → **仍要运行**（前提是你确认文件来自第 1 步的 GitHub 地址）。
   - 如果黑窗一闪就没了：多半是没解压完整或文件不全，回到第 2 步检查 `C:\SnowLuma` 下的文件；还不行就看本文最后「常见问题」。

4. 在黑窗里找**初始密码 / 临时密码**：找一行写着「临时密码」「初始密码」或英文 `initial password` 的，后面那串字符就是登录密码。把它复制下来。

   ![图 4：launcher.bat 黑窗，能看到临时/初始密码那一行](docs/images/snowluma/04-launcher-console.png)

   > **图示占位 4（待补图）**
   > 文件：`docs/images/snowluma/04-launcher-console.png`
   > 应展示：双击 launcher.bat 后的黑色窗口，能看到类似「临时密码：xxxx」的一行（密码可打码）。

   如果黑窗里内容太多被刷过去了：向上滚动找一下；或者打开 `C:\SnowLuma\logs\` 文件夹，用记事本打开最新日期的 `snowluma-日期.log`，按 `Ctrl + F` 搜索「密码」或 `password`。

---

## 第 4 步：用浏览器登录 WebUI 并改密码

1. 打开浏览器，地址栏输入：

   ```
   http://localhost:5099
   ```

   打不开就试 `http://127.0.0.1:5099`。

2. 出现 SnowLuma 登录页后，把第 3 步记下的**临时密码**粘贴进去登录。

   ![图 5：SnowLuma WebUI 登录页 http://localhost:5099](docs/images/snowluma/05-webui-login.png)

   > **图示占位 5（待补图）**
   > 文件：`docs/images/snowluma/05-webui-login.png`
   > 应展示：浏览器打开 `http://localhost:5099` 的登录页（密码输入框，不要露出真实密码）。

3. **首次登录会被要求设置新密码**：页面会提示必须把首次启动生成的临时密码换成强密码。按页面上的强度要求设置一个新密码并记好，然后重新登录。

   ![图 6：首次登录强制修改密码页面](docs/images/snowluma/06-change-password.png)

   > **图示占位 6（待补图）**
   > 文件：`docs/images/snowluma/06-change-password.png`
   > 应展示：首次登录后的强制改密码页面/弹窗（密码可遮住）。

---

## 第 5 步：把 SnowLuma 加载（注入）到 QQ 里

1. 登录 WebUI 后，在**左侧菜单**里点 **「进程注入」**。

2. 页面会列出检测到的 QQ 进程（通常会看到「检测到 N 个可加载 QQ 进程」或 QQ 进程行）。如果列表是空的：确认 QQ 已经登录，然后点页面右上角的 **「刷新」**。

3. 在 QQ 那一行右边点 **「加载」** 按钮。弹出确认框「确认加载 SnowLuma？」（说明写着「将向进程 … 注入 SnowLuma，并开始监听登录状态」），点确认框里的 **「加载」**。

   ![图 7：「进程注入」页面，QQ 进程行和「加载」按钮](docs/images/snowluma/07-processes-page.png)

   > **图示占位 7（待补图）**
   > 文件：`docs/images/snowluma/07-processes-page.png`
   > 应展示：WebUI 左侧菜单「进程注入」页面，列出 QQ 进程，箭头指向右侧的「加载」按钮。

   ![图 8：「确认加载 SnowLuma？」确认框](docs/images/snowluma/08-load-confirm.png)

   > **图示占位 8（待补图）**
   > 文件：`docs/images/snowluma/08-load-confirm.png`
   > 应展示：点击「加载」后弹出的确认框（确认加载 SnowLuma？），能看到「加载」确认按钮。

4. 等待几秒，进程状态会从「加载中 / 等待连接 / 等待登录」变成 **「已在线」**。如果一直停在等待或报错：在 QQ 里退出登录再重新登录一次，然后回到这个页面点刷新/重新加载。

---

## 第 6 步：确认已在线并自动生成 OneBot 服务

1. 当 SnowLuma 显示账号**已在线**后，它会自动启动 OneBot HTTP 服务（默认端口 **3000**），并在 `C:\SnowLuma\config\` 里生成一个文件：

   ```
   C:\SnowLuma\config\onebot_<你的QQ号>.json
   ```

   本 App 会自动读取这个文件里的访问令牌（accessToken），**你不需要打开或修改它**，也不要把它发给别人。

   ![图 9：WebUI 总览页显示账号已在线、OneBot 服务运行中](docs/images/snowluma/09-overview-online.png)

   > **图示占位 9（待补图）**
   > 文件：`docs/images/snowluma/09-overview-online.png`
   > 应展示：WebUI 总览/进程注入页显示账号已在线（或进程「已在线」），以及 OneBot HTTP 服务（端口 3000）运行中。

2. 如果页面提示没有网络服务 / OneBot 未运行：进入「节点配置」（或账号「配置」），确认有一个 **HTTP 服务端（http-default）**、端口 **3000** 且处于启用状态；正常情况下首次登录后会自动生成好，不需要手动添加。

---

## 第 7 步：打开「随机收藏表情」App

1. 保持第 3 步的 SnowLuma 黑窗开着，双击本项目提供的 `随机收藏表情.bat`（新版发布包里是 exe）。

2. App 顶部状态显示 **「已连接」**、QQ 昵称和当前收藏数量，就说明整条链路通了。

   ![图 10：App 顶部状态显示已连接](docs/images/snowluma/10-app-connected.png)

   > **图示占位 10（待补图）**
   > 文件：`docs/images/snowluma/10-app-connected.png`
   > 应展示：「随机收藏表情」App 主界面顶部/侧边栏显示「已连接」和账号昵称。

3. 第一次用，先点 **「存档当前收藏」**（或界面上的存档/快照按钮）把原始收藏备份下来，再去做采集或随机更换。

4. 如果 App 显示「未找到 SnowLuma / 未连接」，会看到未连接引导页：
   - 先确认：SnowLuma 黑窗还开着吗？浏览器里 `http://localhost:5099` 显示账号已在线吗？
   - **如果你没有解压到 `C:\SnowLuma`，或者 App 没自动找到**：点引导页上的 **「选择 SnowLuma 文件夹」**，选中包含 `launcher.bat` 的那个文件夹（比如 `D:\Tools\SnowLuma`），App 会记住这个位置并重新连接。
   - 引导页里还有「打开安装指引」按钮，可以随时翻到本文。
   - 都正常还是连不上，见下方常见问题 Q6。

   ![图 11：App 未连接引导页，可看到「选择 SnowLuma 文件夹」和「打开安装指引」](docs/images/snowluma/11-app-onboarding.png)

   > **图示占位 11（待补图）**
   > 文件：`docs/images/snowluma/11-app-onboarding.png`
   > 应展示：本 App 的未连接引导页（提示未检测到 SnowLuma / 未连接，有「选择 SnowLuma 文件夹」「打开安装指引」按钮）。

---

## 以后每次使用（只需要 3 步）

1. 打开并登录电脑 QQ（保持运行）。
2. 双击你解压位置的 `launcher.bat`（例如 `C:\SnowLuma\launcher.bat`），等黑窗稳定出现（如果 QQ 是这次重新登录的，打开 `http://localhost:5099` →「进程注入」确认状态，必要时点一下「加载」或「刷新」）。
3. 打开「随机收藏表情」App 使用。

> 习惯的做法：把 `C:\SnowLuma\launcher.bat` 发送到桌面快捷方式，以后双击桌面快捷方式就行。黑窗最小化即可，用 App 的时候别关它。

---

## 常见问题（Q&A）

**Q1：双击 `launcher.bat`，黑窗一闪就消失了。**
A：① 确认你是先解压再双击，不是直接在压缩包里点的；② 确认 `C:\SnowLuma` 下能直接看到 `launcher.bat`、`node.exe`、`index.mjs`、`client`、`native`；③ 如果还不行，右键 `launcher.bat` → 以管理员身份运行试一次；仍失败就记下黑窗最后几行报错（在黑窗里按 `Win + Shift + S` 截图）反馈。

**Q2：`http://localhost:5099` 打不开。**
A：① 黑窗必须还开着；② 换成 `http://127.0.0.1:5099`；③ 如果你开了 VPN/代理，把代理关掉，或把 `localhost` 和 `127.0.0.1` 加入代理排除；④ 还有别的 SnowLuma 进程在跑时，先全部关掉再重新双击 `launcher.bat`。

**Q3：临时密码没看到 / 密码忘了。**
A：临时密码只看一次，去 `C:\SnowLuma\logs\` 里最新日期的 `snowluma-日期.log` 搜「密码」或 `password`。已经改过密码又忘了的：关闭黑窗，先备份整个 `C:\SnowLuma\config` 文件夹，再删掉 `C:\SnowLuma\config\webui.json`，重新双击 `launcher.bat`，黑窗会重新生成一个临时密码（此操作会重置 WebUI 登录密码，不影响 QQ 收藏）。

**Q4：「进程注入」页面显示「未检测到可加载 QQ 主进程」。**
A：确认电脑版 QQ 已启动并登录完成（不是 TIM、不是旧版 QQ）；点页面右上角「刷新」；如果同时开了好几个 QQ，找当前登录的那个或都试一下；还不行就完全退出 QQ 再登录一次。

**Q5：点「加载」后一直等待登录，或显示错误。**
A：在 QQ 里退出登录再重新登录，然后回 WebUI 点刷新/重新加载。如果你最近更新过 QQ，可能是 QQ 版本太新、SnowLuma 还没适配——带上你的 QQ 版本号（QQ 左下角设置→关于里能看到）反馈。

**Q6：WebUI 已经显示在线，但 App 显示未连接 / 未找到 SnowLuma。**
A：① App 默认先找 `C:\SnowLuma`，再看 C 盘根目录下有没有名字带 SnowLuma 的文件夹；如果你解压到了别处（如 `D:\Tools\SnowLuma`），在 App 未连接引导页点 **「选择 SnowLuma 文件夹」**，选中包含 `launcher.bat` 的那个文件夹即可（App 会保存这个路径）；② 黑窗还在运行；③ 重启一下 App 再试；④ 选目录时要选到 `launcher.bat` 所在的那一层，不要选它的上一层或下一层。

**Q7：App 提示改完收藏了，但电脑 QQ 的收藏面板没变化。**
A：这是 QQ 客户端缓存问题：把电脑 QQ 的收藏表情面板关掉再打开一次就会刷新（手机端一般即时生效）。

**Q8：GitHub 网站打不开或下载很慢。**
A：换手机热点/不同网络再试，或在能访问 GitHub 的网络环境下载后把 zip 传到这台电脑。无论从哪拿到 zip，都建议用第 1 步的 SHA256 校验一下，确认文件没被改过。

**Q9：能不能不让局域网里的其他设备访问 SnowLuma 的 3000 端口？（可选）**
A：SnowLuma 默认监听 `0.0.0.0:3000` 和 `0.0.0.0:3001`。本 App 只连本机 `127.0.0.1:3000`。如果你在公共 Wi-Fi，可以在 Windows 防火墙里禁止 `node.exe` 的入站连接，或者打开 WebUI 的「节点配置」把 HTTP/WS 的监听地址改成 `127.0.0.1` 后重启 SnowLuma（改完 App 照常能用）。

**Q10：电脑上同时登录了两个 QQ 号怎么办？**
A：SnowLuma 支持多账号并行，但每个账号默认都想用 HTTP `3000` / WS `3001` 端口，会冲突（后加载的账号报 `EADDRINUSE`，网络服务起不来）。要让两个号同时在线：先分别加载两个 QQ 进程，然后打开 `C:\SnowLuma\config\onebot_<第二个QQ号>.json`，把 `httpServers[0].port` 改成 `3002`、`wsServers[0].port` 改成 `3003`（或直接删掉 `wsServers` 那一项），保存后重启 `launcher.bat`。这样两个账号会各自监听不同端口（3000 和 3002）。**本 App 当前只读取 3000 端口的账号**（也就是 `onebot_<QQ号>.json` 里 HTTP 端口为 3000 的那个号），另一个号需要等后续多账号支持或手动调换端口配置。

---

## 图示占位清单（给补图的人）

图片统一放到 `docs/images/snowluma/`，文件名和上面正文引用的一一对应：

| 编号 | 文件名 | 应展示内容 |
|---|---|---|
| 1 | `01-github-releases.png` | GitHub Releases 页面，`v2.4.2` 标题 + 展开的 Assets 列表 |
| 2 | `02-assets-download.png` | Assets 列表局部，红框/箭头标出 `SnowLuma-v2.4.2-win-x64.zip` |
| 3 | `03-folder-after-extract.png` | 资源管理器里解压后的 SnowLuma 文件夹（示例 `C:\SnowLuma`），能看到 `launcher.bat`、`node.exe`、`index.mjs` 等 |
| 4 | `04-launcher-console.png` | 黑窗启动日志，标出含「临时密码/初始密码」的那一行（密码打码） |
| 5 | `05-webui-login.png` | 浏览器 `http://localhost:5099` 登录页 |
| 6 | `06-change-password.png` | 首次登录强制修改密码页面（密码遮挡） |
| 7 | `07-processes-page.png` | WebUI「进程注入」页，QQ 进程行 + 箭头指向「加载」按钮 |
| 8 | `08-load-confirm.png` | 「确认加载 SnowLuma？」确认弹窗 |
| 9 | `09-overview-online.png` | 总览/进程页显示账号已在线、OneBot HTTP 3000 运行中 |
| 10 | `10-app-connected.png` | 本 App 顶部显示「已连接」+ 账号昵称 |
| 11 | `11-app-onboarding.png` | 本 App 未连接引导页：「选择 SnowLuma 文件夹」「打开安装指引」按钮 |

> 维护者备注：本指引依据 `XingYunStar/snowluma` 的 v2.4.2 Release（`SnowLuma-v2.4.2-win-x64.zip`，43,361,462 字节，SHA-256 `0912926c5e73260f35b000278a8658493fc9452f36782c32fa86f0e825bad81a`）与 README 快速开始编写，界面细节以你实际看到的 v2.4.2 页面为准；缺失的图示后续补充。
