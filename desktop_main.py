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
    parser = argparse.ArgumentParser(description=f"{APP_NAME} · Windows 剪贴板朗读")
    parser.add_argument("--home", type=Path, default=DEFAULT_HOME)
    parser.add_argument("--no-hotkeys", action="store_true")
    parser.add_argument("--no-tray", action="store_true")
    parser.add_argument("--self-check", type=Path, help="离线自检并写入 JSON 报告；不读取剪贴板、不调用 API")
    parser.add_argument("--check-connection", type=Path, help="显式只读检查官方免费价格和余额，保存报告；不调用 TTS")
    args = parser.parse_args()
    # Qt media playback only. No local language or voice model is loaded.
    app = QApplication(sys.argv[:1]); app.setApplicationName(APP_NAME); app.setOrganizationName("LocalVoiceReader")
    if args.self_check:
        from reader_app.diagnostics import run
        return run(args.self_check)
    if args.check_connection:
        from reader_app.diagnostics import check_connection
        return check_connection(args.home,args.check_connection)
    lock = SingleInstance()
    if lock.already_running:
        SingleInstance.show_existing(); lock.close(); return 0
    try:
        config = ConfigStore(args.home)
        window = ReaderWindow(config, register_hotkeys=not args.no_hotkeys, tray=not args.no_tray)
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
