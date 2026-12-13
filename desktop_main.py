from __future__ import annotations

import argparse
from pathlib import Path
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from reader_app import APP_NAME
from reader_app.config import ConfigStore, DEFAULT_HOME, ReaderError
from reader_app.window import ReaderWindow
from reader_app.win32 import SingleInstance


def main():
    parser = argparse.ArgumentParser(description=f"{APP_NAME} · 跨平台剪贴板朗读")
    parser.add_argument("--home", type=Path, default=DEFAULT_HOME)
    parser.add_argument("--no-hotkeys", action="store_true")
    parser.add_argument("--no-tray", action="store_true")
    parser.add_argument("--self-check", type=Path, help="离线自检并写入 JSON 报告；不读取剪贴板、不调用 API")
    parser.add_argument("--check-connection", type=Path, help="显式只读检查官方免费价格和余额，保存报告；不调用 TTS")
    parser.add_argument("--dub-output", type=Path, help="开发者配音无头模式：导出合并后的 MP3 文件路径")
    parser.add_argument("--dub-text", type=str, help="开发者配音台词文本")
    parser.add_argument("--dub-input", type=Path, help="开发者配音台词文本文件（UTF-8）")
    parser.add_argument("--dub-voice", type=str, help="开发者配音音色 reference_id（默认使用已保存音色）")
    parser.add_argument("--dub-gap", type=float, default=0.5, help="开发者配音段间停顿秒数（默认 0.5）")
    parser.add_argument("--dub-srt", type=Path, help="开发者配音同步导出的 SRT 字幕路径")
    parser.add_argument("--dub-json", type=Path, help="开发者配音结果 JSON 报告路径")
    args = parser.parse_args()
    # Qt media playback only. No local language or voice model is loaded.
    app = QApplication(sys.argv[:1]); app.setApplicationName(APP_NAME); app.setOrganizationName("LocalVoiceReader")
    if args.self_check:
        from reader_app.diagnostics import run
        return run(args.self_check)
    if args.check_connection:
        from reader_app.diagnostics import check_connection
        return check_connection(args.home,args.check_connection)
    if args.dub_output:
        from reader_app.dubbing import run_headless_dubbing
        return run_headless_dubbing(
            args.home,
            text=args.dub_text,
            input_file=args.dub_input,
            output_mp3=args.dub_output,
            voice_id=args.dub_voice,
            gap_seconds=args.dub_gap,
            srt_path=args.dub_srt,
            report_path=args.dub_json,
        )
    lock = SingleInstance()
    if lock.already_running:
        SingleInstance.show_existing(); lock.close(); return 0
    try:
        config = ConfigStore(args.home)
        window = ReaderWindow(config, register_hotkeys=not args.no_hotkeys, tray=not args.no_tray)
        lock.listen(window.open_from_launcher)
        window.open_from_launcher(check_on_launch=True)
        result = app.exec()
    except Exception as error:
        message = str(error) if isinstance(error, ReaderError) else "启动失败，请检查本地文件权限或重新启动。"
        QMessageBox.critical(None, "朗读助手", message)
        result = 1
    finally: lock.close()
    return result


if __name__ == "__main__":
    sys.exit(main())
