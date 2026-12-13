from pathlib import Path
import struct
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QBuffer,QByteArray,QIODevice
from PySide6.QtWidgets import QApplication
from reader_app.window import app_icon
app = QApplication([])
data = QByteArray()
buffer = QBuffer(data)
buffer.open(QIODevice.OpenModeFlag.WriteOnly)
app_icon().pixmap(256, 256).save(buffer, 'PNG')
raw = bytes(data)
directory = Path(__file__).resolve().parents[1] / 'assets'
directory.mkdir(exist_ok=True)
(directory / 'reader.png').write_bytes(raw)
(directory / 'reader.ico').write_bytes(
    struct.pack('<HHH', 0, 1, 1) + struct.pack('<BBBBHHII', 0, 0, 0, 0, 1, 32, len(raw), 22) + raw
)
