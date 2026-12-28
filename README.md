<div align="center">

<img src="assets/app_icon.png" alt="AI Token 日历小组件" width="96" />

# AI Token 日历小组件

**轻量、高颜值的桌面悬浮小组件（支持 Windows 与 macOS）：实时追踪 Gemini / Claude / ChatGPT 额度与近一年 Token 消耗热力日历。**

![支持平台](https://img.shields.io/badge/支持平台-Windows%20%7C%20macOS-0078D4?style=flat-square)
![Python 版本](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square)
![界面框架](<https://img.shields.io/badge/界面框架-PySide6%20(Qt6)-41CD52?style=flat-square>)
![开源协议](https://img.shields.io/badge/开源协议-MIT-8b5cf6?style=flat-square)

<br />

<img src="docs/preview.png" alt="AI Token 日历小组件效果预览" width="840" />

</div>

---

## 功能亮点

- **6 环三模型额度实时监控 & 自动环境适配**：顶部单行直观展示 **Gemini / Claude / ChatGPT** 的 5 小时窗口与周窗口剩余百分比及精确重置时间点；自动探测本机是否安装了 Antigravity / Codex，未安装的平台将自动省略对应的额度环、标签页与明细行。
- **近一年 53 周 Token 热力日历**：类 GitHub 贡献图的可视化热力矩阵，支持在 **全部 / Gemini / Claude / ChatGPT** 四个视图间一键切换；鼠标悬停即可查看每日输入、输出、缓存读取及各模型明细。
- **18 套精选亮 / 暗双系主题**：
  - **10 套亮色纯透明主题**：默认 `（亮）梦幻鸢尾紫`，另含香芋丁香紫、蓝调星云紫、清新森系绿、晴空海洋蓝、薄荷青碧、绯樱玫瑰粉、落日琥珀橙、朱砂赤陶红、极简水墨灰，无底板直接悬浮贴合浅色桌面壁纸。
  - **8 套暗色半透卡片主题**：星夜紫韵、赛博霓虹、极简暗透、黑金翡翠绿、极光青蓝、黑金熔岩橙、暗夜绯红、曜石霜白。与亮色主题一样，有消耗的日期分为四档，用量越多，颜色越深。
- **贴心的双平台桌面体验**：
  - 支持 **标准 / 大号 / 特大号** 三档等比缩放，清晰适配 1080P / 2K / 4K 与 Retina 屏幕；
  - 支持 **25%～100% 透明度实时滑动调节**、**永远置顶展示**、**一键重置右上角**、**开机自动启动**（Windows 注册表 / macOS LaunchAgent）；
  - **双模式鼠标穿透**：开启「锁定位置」后，无论亮色或暗色主题，所有透明空白区域自动穿透点击底层应用；右键还可选 **「整窗鼠标穿透」**（点击 100% 穿透底层，同时仍保留悬停查看每日 Token 详情，并在系统托盘一键取消穿透）；
  - 右键桌面小组件或系统托盘（及 macOS 顶部菜单栏）均可快捷刷新、解锁位置、重置位置并访问完整设置菜单。
- **100% 本地优先与隐私安全**：仅在本地扫描日志并调用本机官方 CLI，不向任何第三方服务器上报你的对话或使用数据。

---

## 安装与运行

### 方式一：直接下载安装包（推荐，免配 Python）

前往本仓库右侧的 **[Releases（发行版）](https://github.com/mahailiang999-creator/ai-token-calendar/releases)** 页面下载对应系统安装包：

- **Windows（64 位安装向导）**：下载 `AI-Token-Calendar-Setup-win64.exe`，双击一路“下一步”即可完成安装（支持自动创建桌面快捷方式与开机自启）。
- **macOS（Apple Silicon M 系列芯片）**：下载 `AI-Token-Calendar-macos-arm64.dmg`，双击挂载后将 `AITokenCalendar.app` 拖入「应用程序」即可运行。
- **macOS（Intel 芯片）**：下载 `AI-Token-Calendar-macos-x86_64.dmg`，同上拖入「应用程序」即可运行。

> **关于未签名应用的安全提示**  
> 本项目为开源个人工具，未购买商业代码签名证书：
>
> - **Windows** 首次双击若出现「Windows 已保护你的电脑」提示，点击 **更多信息 → 仍要运行** 即可。
> - **macOS** 首次打开若提示无法验证开发者，可右键点击 `AITokenCalendar.app` 选择 **打开**，或在终端执行一次 `xattr -cr /Applications/AITokenCalendar.app`。

---

### 方式二：从源码运行

环境要求：Python 3.10 及以上版本。

#### Windows

```powershell
git clone https://github.com/mahailiang999-creator/ai-token-calendar.git
cd ai-token-calendar

python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# 调试运行（带控制台日志）
.\.venv\Scripts\python.exe main.py

# 或双击无黑窗后台运行
wscript.exe "启动小组件.vbs"
```

#### macOS（Apple Silicon / Intel 通用）

```bash
git clone https://github.com/mahailiang999-creator/ai-token-calendar.git
cd ai-token-calendar

python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt

# 终端运行
./.venv/bin/python main.py

# 或赋予执行权限后双击启动脚本
chmod +x 启动小组件_macOS.command
open 启动小组件_macOS.command
```

---

## 数据来源与配置路径

| 项目                                     | 说明                                                                                                    |
| ---------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| Antigravity (Gemini / Claude) 每日 Token | 每 5 秒增量扫描本机 `~/.gemini/antigravity` 对话日志                                                    |
| Codex / ChatGPT 每日 Token 与额度        | 每 5 秒增量扫描本机 `~/.codex` 会话日志及归档数据库                                                     |
| Gemini / Claude 5 小时与周实时额度       | 静默调用本机已登录的官方 `agy usage --json`（右键小组件可一键引导安装与登录）                           |
| Windows 配置文件路径                     | `%APPDATA%\AITokenCalendar\config.json`（自动兼容迁移旧版同目录配置）                                   |
| macOS 配置文件路径                       | `~/Library/Application Support/AITokenCalendar/config.json`                                             |
| 开机自动启动机制                         | Windows 写入当前用户 `Run` 注册表；macOS 生成 `~/Library/LaunchAgents/com.aitokencalendar.widget.plist` |

---

## 自行打包为安装包

### Windows 打包（生成 `Setup.exe` 安装向导）

```powershell
.\build_release.ps1
```

### macOS 打包（生成 `.app` 与 `.dmg` 安装镜像）

```bash
chmod +x build_macos.sh
./build_macos.sh
```

> 推送 `v*` 标签（如 `git tag v1.0.0 && git push origin v1.0.0`）时，GitHub Actions 会自动在云端同步构建 Windows `Setup.exe` 与 macOS（Apple Silicon / Intel）`.dmg` 安装包并发布到 Releases。

---

## 开源协议

- 本项目源码采用 [MIT 开源协议](LICENSE)。
- 界面框架基于 [PySide6 (Qt for Python)](https://doc.qt.io/qtforpython-6/)，按 **LGPLv3** 协议动态链接分发。
