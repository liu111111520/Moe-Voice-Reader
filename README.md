# 萌音朗读 · Moe Voice Reader

**用 Fish Audio 免费模型和甜甜的萌妹音朗读剪贴板里的文字，也支持一键导出视频配音与字幕。**

桌面版使用 Fish Audio 的免费语音合成模型 `s3-pro-free`。内置四种预设：甜妹（默认）、清冷御姐、暖男、冷面总裁；也支持自定义 Fish Audio 音色。复制聊天回复、文章或脚本后按 `Ctrl+Alt+R` 即可朗读；在「开发者配音」页或命令行中还能一键合成整段 MP3 与 SRT 字幕，直接接入任意 AI 视频生成流程。

## 先听一段

点 ▶ 在这里试听。GitHub 播放器默认静音，点扬声器图标开启声音。

https://github.com/user-attachments/assets/72ea63e2-28ac-4ccb-83dc-8f67d9fe3bd2

这段音频由 `s2.1-pro-free` 使用内置音色实际生成。[下载原始 MP3](docs/media/mengmei-demo.mp3?raw=true) · [Fish Audio 音色页](https://fish.audio/m/f82e3885ac22468eb6c773b96f2c5752/)

## 下载与安装

**[下载 Windows 安装包（`.exe`）](https://github.com/liu111111520/Moe-Voice-Reader/releases/latest/download/Moe-Voice-Reader-Setup.exe)**

适用于 **Windows 11 64 位（x64）**。下载后双击安装包，按向导安装，再从开始菜单打开「萌音朗读」。安装包已带上运行库，无需另外安装 Python 或申请管理员权限。

第一次打开时，设置页会说明为何需要个人 API Key，并提供两步快速引导（① 打开官网免费创建 Key → ② 一键从剪贴板粘贴并保存）。**保存后即自动检测连通性，且仅使用 Fish Audio S3 Pro Free（`s3-pro-free`）合成语音。官方 API 价格为 $0，无需充值。** 从旧版本升级时，已保存的 Key 和音色会随配置迁移。[获取 API Key](https://fish.audio/app/api-keys) · [官方 API 定价](https://fish.audio/app/developers/)

安装包未做代码签名，Windows 可能显示未知发布者提示。[版本与 SHA-256 校验值](https://github.com/liu111111520/Moe-Voice-Reader/releases/latest)

## 界面预览

**悬浮播放器**会突出显示正在读的句子。右上角喇叭按钮朗读剪贴板，播放、切句、进度条跳转、语速、音量和句间停顿都可以直接调整。

<img src="docs/media/player.png" width="460" alt="悬浮播放器正在朗读，显示当前句、进度、喇叭按钮与模型状态">

**基本设置页**提供 2 步 API Key 引导、内置与自定义音色选择、底部常驻保存栏以及可折叠的高级选项。

<img src="docs/media/settings.png" width="780" alt="基本设置页展示模型状态、API Key 引导、音色选择与常驻保存栏">

## 从源码运行

需要 **Windows 11**、**64 位 Python 3.11** 和自己的 Fish Audio API Key。下载或克隆源码后，在项目目录打开 PowerShell，运行

```powershell
py -3.11 -m venv .venv-desktop
.\.venv-desktop\Scripts\python.exe -m pip install -r requirements-desktop.txt
```

1. 双击 `desktop-reader.cmd` 打开播放器。
2. 第一次使用，在设置页点 `① 打开 Fish Audio 获取免费 Key`，复制后点 `② 从剪贴板一键粘贴并保存`（即自动完成检测）。
3. 复制任意回答或文本后按 `Ctrl+Alt+R`，或点播放器右上角的喇叭图标开始朗读。

## 朗读、换音色与开发者配音

| 操作 | 快捷键 |
| --- | --- |
| 读取当前剪贴板并朗读 | `Ctrl+Alt+R` |
| 暂停或继续 | `Ctrl+Alt+P` |
| 停止朗读 | `Ctrl+Alt+S` |

- **切换预设**：在基本设置的「选择音色」中选甜妹、清冷御姐、暖男或冷面总裁，底部提示有未保存更改时点击右下角常驻的「保存设置」。
- **添加自定义音色**：在「音色市场」试听并复制 `reference_id`，填入音色 ID 栏并保存。切回预设时不会忘记最近保存的自定义音色；下拉选择「自定义音色」可找回。点「试听已保存音色」可试听。[Fish Audio 音色库](https://fish.audio/app/voice-library/)
- **开发者配音模式（视频配音 + 字幕导出）**：切换到「开发者配音」标签页，导入或粘贴视频脚本，设置音色与段间停顿后点击「生成并导出 MP3」，即可导出无缝拼接的完整 MP3 与对应 `.srt` 字幕。
- **AI 视频脚本无头调用**：外部脚本或 AI 生成视频流水线可直接调用命令行自动合成并导出：
  ```powershell
  FishVoiceReader.exe --dub-input script.txt --dub-output voiceover.mp3 --dub-gap 0.5
  ```
- **想后台听**，可以把窗口缩到系统托盘。彻底退出可使用托盘菜单。

## 免费模型与自动检测

- **启动及保存后自动检测。** 保存 Key、切换音色或代理设置后会自动核对官方价格与可用性；朗读或配音任意一句成功也会同步更新为「模型可用」。
- **核价与防付费保护。** 桌面版固定请求 `s3-pro-free`（5 分钟会话缓存 + 失败即清）。官方价格表确认它为 `$0` 才发出合成请求，程序也不会切换到付费模型。
- **诊断可见。** 网络、代理或权限失败时会在界面直接展示原因及底层连接提示。免费模型的可用范围和最终计费由 Fish Audio 决定。[Fish Audio 官方价格表](https://docs.fish.audio/developer-guide/models-pricing/pricing-and-rate-limits)

## 隐私和缓存

程序在启动时不会读取剪贴板。自动检测只使用固定测试短句。朗读与配音时，程序把未命中缓存的文本片段发给 Fish Audio。

API Key 使用当前 Windows 用户的 DPAPI 加密保存在本机。直接运行 EXE 或 `desktop_main.py` 时，默认数据目录为 `%LOCALAPPDATA%\FishVoiceReader`。通过 `desktop-reader.cmd` 启动时，数据放在脚本所在目录下的 `data` 中。也可以用 `--home` 指定位置。

悬浮置顶、断点续播与启停自动清理临时缓存已默认常开；高级选项（代理、托盘与缓存目录）默认折叠在设置页底部。

## 测试和打包

在普通 Windows 桌面会话中运行以下命令。离线测试使用程序生成的静音 MP3 和模拟网络，可在没有 API Key 的情况下运行。

```powershell
.\.venv-desktop\Scripts\python.exe -m unittest discover -s tests -p 'test_desktop*.py'
.\.venv-desktop\Scripts\python.exe desktop_main.py --self-check build\self-check.json
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-desktop.ps1
```

打包输出位于 `dist\FishVoiceReader`。移动打包版时，请保留 EXE 和同目录的 `_internal` 文件夹。离线自检会生成 JSON 报告和测试界面截图。

要生成双击安装包，先完成上面的打包步骤，再用 NSIS 3.13 执行 `scripts/build-installer.ps1`，通过 `-MakeNsisPath` 指定 `makensis.exe` 的路径。安装包和校验值输出到 `dist/installer`。[运行库许可证与对应源码](installer/THIRD-PARTY-NOTICES.txt)

## 许可证

项目源码采用 [MIT 许可证](LICENSE)。试听音频仅用于展示本项目的朗读效果。Fish Audio 在线服务、音色与音频的使用适用其各自的条款。[Fish Audio 服务条款](https://fish.audio/terms/)
