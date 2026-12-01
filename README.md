# 萌妹朗读助手

Windows 11 剪贴板朗读应用。复制 ChatGPT 回答或其他文本，按快捷键即可用 Fish Audio 逐句朗读。支持暂停、切句、速度、音量、句间停顿和续播。

## 安装和启动

需要 Windows 11 和 64 位 Python 3.11。下载或克隆源码后，在项目目录打开 PowerShell，运行

```powershell
py -3.11 -m venv .venv-desktop
.\.venv-desktop\Scripts\python.exe -m pip install -r requirements-desktop.txt
```

双击 `desktop-reader.cmd`。在设置里填写自己的 Fish Audio API Key 并保存。内置音色是「萝莉萌妹」，ID 为 `f82e3885ac22468eb6c773b96f2c5752`。在「音色市场」选好其他音色后可复制其 `reference_id`，也可以随时填回内置音色。

- `Ctrl+Alt+R` 读取剪贴板并开始朗读
- `Ctrl+Alt+P` 暂停或继续
- `Ctrl+Alt+S` 停止

音量和句间停顿在播放器里调节。设置里的自动清理开关默认启用，在启动和彻底退出时清理本应用的音频缓存。窗口缩到托盘时仍可后台使用。

## 网络、计费和本地数据

程序在打开窗口或保存设置时只检查本地是否已配置 Key，启动时不读取剪贴板，也不发送合成请求。主动朗读时，程序把未命中缓存的文本片段发给 Fish Audio。「重新检测模型」会发送固定短句「你好。」进行一次实际合成。音色试听也可能调用合成服务。

应用固定请求 `s2.1-pro-free`，每次远程合成前核对 Fish Audio 的官方价格表。无法确认价格为 $0 时，应用会停止该次合成。可用性和最终计费由 Fish Audio 决定。

Key 使用 Windows 当前用户的 DPAPI 加密保存。应用会保留本地播放进度和未清理的音频缓存。直接运行 EXE 或 `desktop_main.py` 默认使用 `%LOCALAPPDATA%\FishVoiceReader`。使用 `desktop-reader.cmd` 时，数据保存在启动脚本所在目录下的 `data` 里。也可通过 `--home` 指定其他目录。

## 测试和打包

在普通的 Windows 桌面会话中运行以下命令。测试使用程序生成的静音 MP3 和模拟网络响应，无需 API Key 或已生成的音频。

```powershell
.\.venv-desktop\Scripts\python.exe -m unittest discover -s tests -p 'test_desktop*.py'
.\.venv-desktop\Scripts\python.exe desktop_main.py --self-check build\self-check.json
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-desktop.ps1
```

打包输出位于 `dist\FishVoiceReader`。复制打包版时，保留 EXE 和同目录的 `_internal` 文件夹。离线自检会生成报告和测试界面截图。

公开仓库维护 Windows 桌面版。早期的 Edge 扩展和 Node 代理属于历史原型。

项目源代码采用 [MIT 许可证](LICENSE)。Fish Audio 的在线服务和音色适用其各自条款。
