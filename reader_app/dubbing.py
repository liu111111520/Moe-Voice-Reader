from __future__ import annotations

from math import ceil
from pathlib import Path
import re

from PySide6.QtCore import QObject, Signal

from .audio import inspect_mp3
from .config import ConfigStore, ReaderError, validate_voice_id
from .storage import Library, audio_key
from .text import Message, build_segments, validate_text

_MPEG1_RATES = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
_MPEG2_RATES = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]
_BASE_RATES = [44100, 48000, 32000]
_VERSION_DIVISOR = {3: 1, 2: 2, 0: 4}


def strip_mp3_tags(data: bytes) -> tuple[bytes, dict]:
    """Validate an MP3 stream and strip ID3v2/ID3v1 tags for clean concatenation."""
    offset = frames = 0
    seconds = 0.0
    first_meta = None
    if data.startswith(b"ID3"):
        if len(data) < 10 or any(b & 128 for b in data[6:10]):
            raise ReaderError("音频 ID3 标签损坏。")
        offset = 10 + sum(data[6 + i] << (7 * (3 - i)) for i in range(4)) + (10 if data[5] & 16 else 0)
    start = offset
    end = len(data)
    while offset < end:
        if end - offset == 128 and data[offset:offset + 3] == b"TAG":
            end = offset
            break
        if offset + 4 > end:
            raise ReaderError("音频被截断。")
        header = int.from_bytes(data[offset:offset + 4], "big")
        version = (header >> 19) & 3
        layer = (header >> 17) & 3
        bi = (header >> 12) & 15
        ri = (header >> 10) & 3
        if header >> 21 != 0x7FF or version == 1 or layer != 1 or bi in (0, 15) or ri == 3:
            raise ReaderError("接口没有返回有效 MP3。")
        table = _MPEG1_RATES if version == 3 else _MPEG2_RATES
        rate = _BASE_RATES[ri] // _VERSION_DIVISOR[version]
        length = (144000 if version == 3 else 72000) * table[bi] // rate + ((header >> 9) & 1)
        if offset + length > end:
            raise ReaderError("音频帧被截断。")
        if first_meta is None:
            first_meta = {
                "version": version,
                "sample_rate": rate,
                "channel_mode": (header >> 6) & 3,
            }
        offset += length
        frames += 1
        seconds += (1152 if version == 3 else 576) / rate
    if frames < 2 or first_meta is None:
        raise ReaderError("收到的音频为空或不完整。")
    return data[start:end], {
        "frames": frames,
        "duration_ms": round(seconds * 1000),
        **first_meta,
    }


def generate_silence_mp3(
    duration_ms: int,
    *,
    version: int = 3,
    sample_rate: int = 48000,
    channel_mode: int = 3,
) -> bytes:
    """Generate silent MPEG Layer III frames matching the stream's sample rate and version."""
    if duration_ms <= 0:
        return b""
    div = _VERSION_DIVISOR.get(version, 1)
    base_rate = sample_rate * div
    ri = _BASE_RATES.index(base_rate) if base_rate in _BASE_RATES else 1
    actual_rate = _BASE_RATES[ri] // div
    bi = 9  # 128 kbps for MPEG-1, 80 kbps for MPEG-2/2.5
    kbps = (_MPEG1_RATES if version == 3 else _MPEG2_RATES)[bi]
    frame_len = (144000 if version == 3 else 72000) * kbps // actual_rate
    frame_ms = (1152 if version == 3 else 576) * 1000 / actual_rate
    count = max(1, ceil(duration_ms / frame_ms))
    header = (
        (0x7FF << 21)
        | (version << 19)
        | (1 << 17)
        | (1 << 16)
        | (bi << 12)
        | (ri << 10)
        | (channel_mode << 6)
    )
    frame = header.to_bytes(4, "big") + bytes(frame_len - 4)
    return frame * count


def _srt_timestamp(ms: int) -> str:
    ms = max(0, int(ms))
    hours, rem = divmod(ms, 3600000)
    minutes, rem = divmod(rem, 60000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def format_srt(timeline: list[dict]) -> str:
    """Render segment timeline entries as UTF-8 SRT subtitles."""
    blocks = []
    for index, item in enumerate(timeline, start=1):
        blocks.append(
            f"{index}\n{_srt_timestamp(item['start_ms'])} --> {_srt_timestamp(item['end_ms'])}\n{item['text']}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def merge_mp3_segments(
    items: list[tuple[str, bytes]],
    gap_seconds: float = 0.5,
) -> tuple[bytes, list[dict], int]:
    """Concatenate segmented MP3 buffers with exact silence gaps and return (mp3, timeline, total_ms)."""
    if not items:
        raise ReaderError("没有可导出的语音片段。")
    gap_ms_target = max(0, round(float(gap_seconds) * 1000))
    chunks: list[bytes] = []
    timeline: list[dict] = []
    cursor_ms = 0
    stream_fmt = None
    silence_bytes = b""
    silence_ms = 0

    for idx, (text, raw) in enumerate(items):
        body, meta = strip_mp3_tags(raw)
        if stream_fmt is None:
            stream_fmt = (meta["version"], meta["sample_rate"], meta["channel_mode"])
            if gap_ms_target > 0:
                silence_bytes = generate_silence_mp3(
                    gap_ms_target,
                    version=stream_fmt[0],
                    sample_rate=stream_fmt[1],
                    channel_mode=stream_fmt[2],
                )
                if silence_bytes:
                    silence_ms = inspect_mp3(silence_bytes)["duration_ms"]
        chunks.append(body)
        start_ms = cursor_ms
        end_ms = start_ms + meta["duration_ms"]
        timeline.append({"index": idx + 1, "text": text, "start_ms": start_ms, "end_ms": end_ms})
        cursor_ms = end_ms
        if idx < len(items) - 1 and silence_bytes:
            chunks.append(silence_bytes)
            cursor_ms += silence_ms

    merged = b"".join(chunks)
    info = inspect_mp3(merged)
    return merged, timeline, info["duration_ms"]


def _atomic_write_bytes(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def _atomic_write_text(path: Path, text: str):
    _atomic_write_bytes(path, text.encode("utf-8"))


class DubbingController(QObject):
    """Synthesize multi-segment scripts sequentially and export merged MP3 + SRT."""

    progress = Signal(int, int, str)
    finished = Signal(dict)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, library: Library, api, parent=None):
        super().__init__(parent)
        self.library = library
        self.api = api
        self.epoch = 0
        self.running = False

    def cancel(self):
        if not self.running:
            return
        self.epoch += 1
        self.running = False
        self.api.cancel()
        self.cancelled.emit()

    def start(
        self,
        text: str,
        voice_id: str,
        output_mp3: Path,
        *,
        gap_seconds: float = 0.5,
        export_srt: bool = True,
        srt_path: Path | None = None,
    ):
        if self.running:
            raise ReaderError("当前正在导出配音，请等待完成或先取消。")
        validate_voice_id(voice_id)
        validate_text(text)
        if not 0.0 <= float(gap_seconds) <= 10.0:
            raise ReaderError("段间停顿必须在 0.0～10.0 秒之间。")
        segments = build_segments([Message("assistant", text)], both=False)
        if not segments:
            raise ReaderError("没有可合成的有效台词文本。")

        output_mp3 = Path(output_mp3).resolve()
        if output_mp3.suffix.lower() != ".mp3":
            output_mp3 = output_mp3.with_suffix(".mp3")
        resolved_srt = Path(srt_path).resolve() if srt_path else output_mp3.with_suffix(".srt")

        self.epoch += 1
        epoch = self.epoch
        self.running = True
        collected: list[tuple[str, bytes]] = []
        cached_hits = 0
        synthesized = 0
        total = len(segments)

        def step(idx: int):
            nonlocal cached_hits, synthesized
            if epoch != self.epoch or not self.running:
                return
            if idx >= total:
                try:
                    merged, timeline, total_ms = merge_mp3_segments(collected, gap_seconds=gap_seconds)
                    _atomic_write_bytes(output_mp3, merged)
                    written_srt = None
                    if export_srt:
                        _atomic_write_text(resolved_srt, format_srt(timeline))
                        written_srt = str(resolved_srt)
                    self.running = False
                    self.finished.emit(
                        {
                            "output_mp3": str(output_mp3),
                            "output_srt": written_srt,
                            "segments": total,
                            "duration_ms": total_ms,
                            "cached_hits": cached_hits,
                            "synthesized": synthesized,
                            "voice_id": voice_id,
                            "timeline": timeline,
                        }
                    )
                except (OSError, ReaderError) as err:
                    self.running = False
                    self.failed.emit(str(err))
                return

            seg_text = segments[idx].text
            key = audio_key(seg_text, voice_id)
            cached = self.library.get(key)
            if cached:
                try:
                    data = cached.path.read_bytes()
                    inspect_mp3(data)
                    collected.append((seg_text, data))
                    cached_hits += 1
                    self.progress.emit(idx + 1, total, f"命中本地缓存（{idx + 1}/{total}）")
                    step(idx + 1)
                    return
                except (OSError, ReaderError):
                    pass

            self.progress.emit(idx, total, f"正在合成第 {idx + 1}/{total} 段…")

            def on_ok(data: bytes, _evidence: dict):
                nonlocal synthesized
                if epoch != self.epoch or not self.running:
                    return
                try:
                    self.library.put(key, data)
                    self.library.prune()
                    collected.append((seg_text, data))
                    synthesized += 1
                    self.progress.emit(idx + 1, total, f"已完成第 {idx + 1}/{total} 段")
                    step(idx + 1)
                except (OSError, ReaderError) as err:
                    self.running = False
                    self.failed.emit(str(err))

            def on_err(message: str):
                if epoch != self.epoch or not self.running:
                    return
                self.running = False
                self.failed.emit(message)

            self.api.synthesize(seg_text, voice_id, on_ok, on_err)

        step(0)


def run_headless_dubbing(
    home: Path,
    *,
    text: str | None,
    input_file: Path | None,
    output_mp3: Path,
    voice_id: str | None = None,
    gap_seconds: float = 0.5,
    srt_path: Path | None = None,
    report_path: Path | None = None,
) -> int:
    """Headless CLI dubbing entry for external AI video pipelines."""
    import json
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from .network import FishClient

    app = QApplication.instance()
    report: dict = {"passed": False}
    config = ConfigStore(home)
    library = Library(config.home, config.settings.cache_limit_mb)
    client = FishClient(config)
    controller = DubbingController(library, client)
    done = False

    def finish(code: int):
        nonlocal done
        if done:
            return
        done = True
        if report_path:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        client.cancel()
        library.close()
        app.exit(code)

    try:
        config.validate()
        config.get_key()
        if input_file is not None:
            script_text = Path(input_file).read_text(encoding="utf-8-sig")
        elif text is not None:
            script_text = text
        else:
            raise ReaderError("请提供 --dub-text 或 --dub-input 台词文本。")
        selected_voice = (voice_id or config.settings.voice_id).strip()
        if not re.fullmatch(r"[a-f0-9]{32}", selected_voice):
            raise ReaderError("音色 ID 必须为 32 位小写十六进制字符。")

        def on_finished(result: dict):
            report.update({"passed": True, **result})
            finish(0)

        def on_failed(message: str):
            report["error"] = message
            finish(1)

        controller.finished.connect(on_finished)
        controller.failed.connect(on_failed)
        QTimer.singleShot(
            0,
            lambda: controller.start(
                script_text,
                selected_voice,
                output_mp3,
                gap_seconds=gap_seconds,
                export_srt=True,
                srt_path=srt_path,
            ),
        )
        QTimer.singleShot(300000, lambda: on_failed("配音导出超时。"))
        return app.exec()
    except (OSError, ReaderError) as error:
        report["error"] = str(error)
        if report_path:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        client.cancel()
        library.close()
        return 1
