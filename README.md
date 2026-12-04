# 萌音朗读 · Moe Voice Reader

**用 Fish Audio 免费模型和甜甜的萌妹音朗读剪贴板里的文字。**

桌面版使用 Fish Audio 的免费语音合成模型 `s3-pro-free`。内置四种预设：甜妹（默认）、清冷御姐、暖男、冷面总裁；也支持自定义 Fish Audio 音色。复制聊天回复、文章、论文或代码，按 `Ctrl+Alt+R`，就能用喜欢的声音听。

## 先听一段

点 ▶ 在这里试听。GitHub 播放器默认静音，点扬声器图标开启声音。

https://github.com/user-attachments/assets/72ea63e2-28ac-4ccb-83dc-8f67d9fe3bd2

这段音频由 `s2.1-pro-free` 使用内置音色实际生成。[下载原始 MP3](docs/media/mengmei-demo.mp3?raw=true) · [Fish Audio 音色页](https://fish.audio/m/f82e3885ac22468eb6c773b96f2c5752/)

## 下载与安装

**[下载 Windows 安装包（`.exe`）](https://github.com/liu111111520/Moe-Voice-Reader/releases/latest/download/Moe-Voice-Reader-Setup.exe)**

适用于 **Windows 11 64 位（x64）**。下载后双击安装包，按向导安装，再从开始菜单打开「萌音朗读」。安装包已带上运行库，无需另外安装 Python 或申请管理员权限。

第一次打开时，在设置中填写自己的 Fish Audio API Key 并保存。 **保存后，应用只使用 Fish Audio S3 Pro Free（`s3-pro-free`）合成语音。官方 API 价格为 $0，无需充值。** 从旧版本升级时，已保存的 Key 和音色会随配置迁移。 [获取 API Key](https://fish.audio/app/api-keys) · [官方 API 定价](https://fish.audio/app/developers/)

安装包未做代码签名，Windows 可能显示未知发布者提示。[版本与 SHA-256 校验值](https://github.com/liu111111520/Moe-Voice-Reader/releases/latest)

## 界面预览

**悬浮播放器**会突出显示正在读的句子。播放、切句、语速、音量和句间停顿都可以直接调整。

<img src="docs/media/player.png" width="460" alt="悬浮播放器正在朗读，显示当前句、进度和播放控制">

**设置页**可以查看免费模型状态、填写 API Key、选择内置音色、填入自定义 ID 或打开音色市场。

<img src="docs/media/settings.png" width="780" alt="设置页展示模型状态、萝莉萌妹音色和音色市场入口">

## 从源码运行

需要 **Windows 11**、**64 位 Python 3.11** 和自己的 Fish Audio API Key。下载或克隆源码后，在项目目录打开 PowerShell，运行

```powershell
py -3.11 -m venv .venv-desktop
.\.venv-desktop\Scripts\python.exe -m pip install -r requirements-desktop.txt
```

1. 双击 `desktop-reader.cmd` 打开播放器。
2. 第一次使用，在设置中粘贴 Fish Audio API Key，点击「保存本地设置」。[获取 API Key](https://fish.audio/app/api-keys)
3. 在 ChatGPT 点击回答的复制按钮，然后按 `Ctrl+Alt+R`，或点播放器右上角的剪贴板图标。普通文本也可以用同样的方式朗读。

## 朗读和换音色

| 操作 | 快捷键 |
| --- | --- |
| 读取当前剪贴板并朗读 | `Ctrl+Alt+R` |
| 暂停或继续 | `Ctrl+Alt+P` |
| 停止朗读 | `Ctrl+Alt+S` |

- **想从中间开始**，可以在「剪贴板预览」先读取文字，再选起始句。播放器也可以上一句或下一句。
- **切换预设**：在设置的「选择音色」中选甜妹、清冷御姐、暖男或冷面总裁，再点「保存本地设置」。首次使用仍默认甜妹，升级时保留已有音色。
- **添加自定义音色**：在「音色市场」试听并复制 `reference_id`，填入音色 ID 栏并保存。切回预设时不会忘记最近保存的自定义音色；下拉选择「自定义音色」可找回。点「测试已保存音色」可试听。[Fish Audio 音色库](https://fish.audio/app/voice-library/)
- **想后台听**，可以把窗口缩到系统托盘。彻底退出可使用托盘菜单。

## 免费模型与自动检测

- **每次新启动自动检测。** 已保存 Key 时，先核对官方价格，再用固定短句「你好。」验证能否实际生成音频，结果显示在播放器上。恢复已运行的窗口会沿用本次检测结果。
- **每次合成都要核价。** 桌面版固定请求 `s3-pro-free`。官方价格表确认它为 `$0` 才发出合成请求，程序也不会切换到付费模型。
- **状态不确定时可以重新检测。** 临时断网、限流或价格表读取失败时，界面会显示对应原因。免费模型的可用范围和最终计费由 Fish Audio 决定。[Fish Audio 官方价格表](https://docs.fish.audio/developer-guide/models-pricing/pricing-and-rate-limits)

## 隐私和缓存

程序在启动时不会读取剪贴板。自动检测只使用固定测试短句。朗读时，程序把未命中缓存的文本片段发给 Fish Audio。手动检测和试听也可能发起合成请求。

API Key 使用当前 Windows 用户的 DPAPI 加密保存在本机。直接运行 EXE 或 `desktop_main.py` 时，默认数据目录为 `%LOCALAPPDATA%\FishVoiceReader`。通过 `desktop-reader.cmd` 启动时，数据放在脚本所在目录下的 `data` 中。也可以用 `--home` 指定位置。

自动清理默认开启，在启动和彻底退出时清理音频缓存。缓存上限、手动清理和打开缓存目录都在设置页。音量、语速和句间停顿在播放器中调整。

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
