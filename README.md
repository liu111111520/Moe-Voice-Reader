<div align="center">

<img src="assets/reader.ico" width="76" alt="萌音朗读图标">

# 萌音朗读 · Moe Voice Reader

**用 Fish Audio 官方 `$0` 免费大模型，把剪贴板文字读给你听，还能一键给 AI 视频生成配音与字幕。**

<p>
  <a href="https://github.com/liu111111520/Moe-Voice-Reader/releases/latest">
    <img src="https://img.shields.io/github/v/release/liu111111520/Moe-Voice-Reader?label=最新版本&color=8a64a1&style=for-the-badge" alt="最新版本">
  </a>
  <a href="https://github.com/liu111111520/Moe-Voice-Reader/actions/workflows/ci-release.yml">
    <img src="https://github.com/liu111111520/Moe-Voice-Reader/actions/workflows/ci-release.yml/badge.svg" alt="跨平台 CI 状态">
  </a>
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-292c38?style=for-the-badge" alt="Windows | macOS | Linux">
  <img src="https://img.shields.io/badge/Model-s3--pro--free%20(%240)-2ea043?style=for-the-badge" alt="Fish Audio s3-pro-free $0">
  <a href="LICENSE">
    <img src="https://img.shields.io/github/license/liu111111520/Moe-Voice-Reader?label=协议&color=5a4d67&style=for-the-badge" alt="MIT License">
  </a>
</p>

<p>
  <a href="https://github.com/liu111111520/Moe-Voice-Reader/releases/latest">
    <strong>⬇ 下载安装包（Windows / macOS / Linux）</strong>
  </a>
  &nbsp;·&nbsp;
  <a href="#先听一段效果">🎧 试听演示音频</a>
  &nbsp;·&nbsp;
  <a href="#30-秒上手">⚡ 30 秒上手</a>
  &nbsp;·&nbsp;
  <a href="#开发者配音与-ai-视频集成">🎬 开发者配音</a>
</p>

</div>

---

> [!IMPORTANT]
> **完全免费 · 不需要在 Fish Audio 充值一分钱！**
>
> 本软件为纯本地桌面工具，没有任何中转服务器、不收一分钱费用。语音直接调用 Fish Audio 官方免费模型 **`s3-pro-free`**。
> Fish Audio 官方文档明文标注：**`s3-pro-free` | `$0.00 / M UTF-8 bytes`**（*“Try S3 Pro for free: send `model: s3-pro-free`. It is the same model at $0 under fair-use limits”*）。
> 官网仅要求登记个人免费 API Key 用于防滥用限流，**全程零充值、零绑卡**；程序每次合成前也会自动核对官方 `$0` 价格表，绝不切换到付费模型。
> 👉 [查看 Fish Audio 官方 `$0` 价格公告](https://docs.fish.audio/developer-guide/models-pricing/pricing-and-rate-limits) · [免费创建 API Key](https://fish.audio/app/api-keys)

---

## 先听一段效果

点击 ▶ 在这里试听内置「甜妹」音色效果（GitHub 播放器默认静音，请点扬声器图标开启声音）：

https://github.com/user-attachments/assets/72ea63e2-28ac-4ccb-83dc-8f67d9fe3bd2

<sub>试听音频由 Fish Audio 免费模型实际生成 · <a href="docs/media/mengmei-demo.mp3?raw=true">下载原始 MP3</a> · <a href="https://fish.audio/m/f82e3885ac22468eb6c773b96f2c5752/">查看音色主页</a></sub>

---

## 核心特性一览

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🎀 4 种精选预设 + 音色库扩展</h3>
      内置 <strong>甜妹（默认）</strong>、<strong>清冷御姐</strong>、<strong>暖男</strong>、<strong>冷面总裁</strong>；也支持一键跳转 Fish Audio 音色库复制任意 <code>reference_id</code>，切换预设时会自动记住你的自定义音色。
    </td>
    <td width="50%" valign="top">
      <h3>🔊 极简置顶悬浮播放器</h3>
      复制任意回答或文本，按 <code>Ctrl+Alt+R</code> 或点击右上角<strong>喇叭图标</strong>即刻开读。支持实时高亮当前句、点击进度条跳句、0.5×–1.5× 语速与 0.5 秒精度停顿。
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🎬 开发者配音模式（MP3 + SRT）</h3>
      输入或导入台词脚本，一键合成并无缝拼接导出完整 <strong>MP3 音频</strong>与同步 <strong>SRT 时间轴字幕</strong>；同时开放命令行无头接口，方便任意 AI 视频工具直接调用配音。
    </td>
    <td width="50%" valign="top">
      <h3>🛡️ $0 核价护栏 + 本机安全存储</h3>
      自动检测可用性并透传具体诊断原因；API Key 仅保存在你的本机安全存储（Windows DPAPI / macOS 钥匙串 / Linux 密钥环或 0600 受限文件），悬浮置顶、断点续播与启停清缓存默认开启，开箱即用。
    </td>
  </tr>
</table>

---

## 界面预览

<div align="center">

**悬浮播放器**：喇叭按钮朗读、实时字幕居中、进度条点击跳句、底部模型可用状态一目了然

<img src="docs/media/player.png" width="440" alt="萌音朗读悬浮播放器界面">

<br><br>

**基本设置**：官方 `$0` 免费公告说明、2 步一键接入 Key、底部常驻「保存设置」栏

<img src="docs/media/settings.png" width="760" alt="萌音朗读基本设置界面">

<br><br>

**开发者配音**：一站式导出 MP3 配音 + SRT 字幕，并支持 AI 视频自动化命令行调用

<img src="docs/media/dubbing.png" width="760" alt="萌音朗读开发者配音界面">

</div>

---

## 30 秒上手

### 1. 选择你的系统下载安装

| 平台 | 下载文件 | 说明 |
| --- | --- | --- |
| **Windows 10/11 (x64)** | [`Moe-Voice-Reader-Setup.exe`](https://github.com/liu111111520/Moe-Voice-Reader/releases/latest/download/Moe-Voice-Reader-Setup.exe) | 一键安装版，自带运行库，支持全局热键 `Ctrl+Alt+R/P/S` |
| **macOS 14+ (Apple Silicon)** | [`Moe-Voice-Reader-macOS.dmg`](https://github.com/liu111111520/Moe-Voice-Reader/releases/latest/download/Moe-Voice-Reader-macOS.dmg) | 拖入「应用程序」即可；Intel Mac 可使用下方源码脚本启动 |
| **Linux (x86_64, Ubuntu 22.04+)** | [`Moe-Voice-Reader-Linux-x86_64.tar.gz`](https://github.com/liu111111520/Moe-Voice-Reader/releases/latest/download/Moe-Voice-Reader-Linux-x86_64.tar.gz) | 解压后运行 `./install.sh` 注册桌面图标，或直接运行 `./MoeVoiceReader/MoeVoiceReader` |

### 2. 配置免费 Key 并开始朗读

1. 打开 **「萌音朗读」**，首次使用会自动引导到设置页：
   - 点 **「① 打开 Fish Audio 获取免费 Key」** → 登录官网点 **Create API Key** 并复制（不需要充值）。
   - 回到软件点 **「② 从剪贴板一键粘贴并保存」** → 自动加密保存并完成模型检测，左下角亮起绿灯 **「模型可用」**。
2. 复制任意文章、聊天回答或代码说明，按下快捷键（或点击播放器右上角**喇叭按钮**）开始收听。

| 操作 | Windows 全局快捷键 | macOS 窗口内快捷键 | Linux 窗口内快捷键 |
| --- | --- | --- | --- |
| 朗读当前剪贴板 | `Ctrl+Alt+R` | `⌘+⌥+R` | `Ctrl+Alt+R` |
| 暂停 / 继续朗读 | `Ctrl+Alt+P` | `Space` | `Space` |
| 停止朗读 | `Ctrl+Alt+S` | `Esc` | `Esc` |

> <sub>**首次运行安全提示**：由于个人开源项目未购买商用代码签名，Windows SmartScreen 提示未知发布者时点击「更多信息 → 仍要运行」；macOS 若提示已损坏或无法验证开发者，在终端执行一次 <code>xattr -cr /Applications/MoeVoiceReader.app</code> 即可。可在 <a href="https://github.com/liu111111520/Moe-Voice-Reader/releases/latest">Release 页</a> 核对各平台 SHA-256 校验值。</sub>

---

## 开发者配音与 AI 视频集成

切换到主窗口的 **「开发者配音」** 标签页，可导入 `.txt` / `.md` 脚本或粘贴台词，设定音色与段间停顿（默认 `0.5 秒`）后一键导出完整 `.mp3` 与 `.srt` 字幕。

也支持在外部 AI 视频生成脚本或工作流中通过**命令行无头模式**直接调用（使用你本机已保存的免费 Key，不弹窗、复用缓存）：

```powershell
# Windows
FishVoiceReader.exe --dub-input script.txt --dub-output voiceover.mp3 --dub-gap 0.5
```

```bash
# macOS / Linux
/Applications/MoeVoiceReader.app/Contents/MacOS/MoeVoiceReader --dub-input script.txt --dub-output voiceover.mp3 --dub-gap 0.5
# Linux 若运行过 install.sh：
moe-voice-reader --dub-input script.txt --dub-output voiceover.mp3 --dub-gap 0.5
```

可选参数：`--dub-text "直接传台词"` · `--dub-voice <32位音色ID>` · `--dub-srt out.srt` · `--dub-json report.json` · `--home <数据目录>`。

---

<details>
<summary><strong>隐私说明、源码运行与打包构建（点击展开）</strong></summary>

### 隐私与数据目录

- 程序启动时不会自动读取剪贴板，仅在你触发朗读、主动点击「从剪贴板一键粘贴」或点击「从剪贴板填入」时读取。
- API Key 仅存在本机安全存储中：Windows 使用当前用户的 DPAPI 加密，macOS 使用系统钥匙串（无钥匙串时降级为 `0600` 受限文件），Linux 使用 Secret Service 密钥环（无桌面密钥环时降级为 `0600` 受限文件）。
- 默认数据目录：Windows 为 `%LOCALAPPDATA%\FishVoiceReader`，macOS 为 `~/Library/Application Support/FishVoiceReader`，Linux 为 `~/.local/share/FishVoiceReader`；通过 `desktop-reader.cmd` 或 `./scripts/start.sh` 启动时保存在项目目录中。
- 悬浮置顶、断点续播与启停自动清理临时缓存已默认启用；系统代理、托盘收起与缓存目录清理入口收纳在基本设置底部的「▸ 高级选项」中。

### 从源码运行与测试

需要 **Python 3.11**：

```powershell
# Windows
py -3.11 -m venv .venv-desktop
.\.venv-desktop\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv-desktop\Scripts\python.exe desktop_main.py
```

```bash
# macOS / Linux（Intel Mac 也可直接用此脚本）
chmod +x scripts/start.sh
./scripts/start.sh
```

运行离线测试、自检与打包（使用静音 MP3 与模拟网络，无需 API Key）：

```powershell
# Windows
.\.venv-desktop\Scripts\python.exe -m unittest discover -s tests -p "test_desktop*.py"
.\.venv-desktop\Scripts\python.exe desktop_main.py --self-check build\self-check.json
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-desktop.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-installer.ps1 -MakeNsisPath "<makensis.exe路径>"
```

```bash
# macOS / Linux 测试与打包
python3 -m unittest discover -s tests -p "test_desktop*.py"
./scripts/build-macos.sh   # macOS 生成 .app 与 .dmg
./scripts/build-linux.sh   # Linux 生成可分发目录与 .tar.gz（需 libegl1/libxcb-cursor0 等 Qt 系统库）
```

</details>

---

## 许可证

项目源码采用 [MIT 许可证](LICENSE)，打包附带运行库许可证与源码指引见 [THIRD-PARTY-NOTICES.txt](installer/THIRD-PARTY-NOTICES.txt)。Fish Audio 在线服务与音色适用 [Fish Audio 服务条款](https://fish.audio/terms/)。
