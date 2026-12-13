from __future__ import annotations
import time

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Qt
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from .config import ConfigStore, ReaderError, valid_sentence_gap, validate_voice_id
from .storage import Library, audio_key
from .text import Message, Segment, build_segments, document_id, validate_text
from .buffering import BufferPolicy


class PlaybackEngine(QObject):
    changed = Signal(dict)
    error = Signal(str)
    synthesis_succeeded = Signal()
    synthesis_failed = Signal(str, str, object)
    def __init__(self, config: ConfigStore, library: Library, api, parent=None):
        super().__init__(parent)
        self.config, self.library, self.api = config, library, api
        self.audio = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        if hasattr(self.player, "setPitchCompensation"):
            self.player.setPitchCompensation(True)
        self.player.positionChanged.connect(self._position)
        self.player.mediaStatusChanged.connect(self._media_status)
        self.player.playbackStateChanged.connect(lambda _state: self._emit())
        self.player.errorOccurred.connect(lambda _code, _text: self._fail("音频播放失败：" + self.player.errorString()))
        self.api.notice.connect(self._notice)
        self.segments: list[Segment] = []
        self.document = ""
        self.index = 0
        self.active = self.paused = False
        self.state = "idle"
        self.ready = {}
        self.durations = {}
        self._timeline_dirty = True
        self._prefix_ms = [0]
        self._unknown_prefix = [0]
        self.fetching = None
        self.policy=BufferPolicy()
        self.rebuffering=False
        self.fetch_error=""
        self.generation_stage="idle"
        self.last_delivery_seconds=0.
        self.pump_timer=QTimer(self); self.pump_timer.setSingleShot(True)
        self.pump_timer.timeout.connect(self._pump)
        self.gap_pending=False; self.gap_remaining_ms=0; self.gap_duration_ms=0
        self.gap_timer=QTimer(self); self.gap_timer.setSingleShot(True)
        self.gap_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.gap_timer.timeout.connect(self._finish_gap)
        self.epoch = 0
        self.restore_ms = 0
        self.note = "复制回答后按 Ctrl+Alt+R。"
        self.voice = config.settings.voice_id
        self.current_loaded = False
        self.save_timer = QTimer(self)
        self.save_timer.setInterval(2000)
        self.save_timer.timeout.connect(self.save_progress)
        self.save_timer.start()

    def _notice(self, message):
        if "限速" in message: self.generation_stage="rate_limit"
        elif "核实" in message: self.generation_stage="price"
        elif "生成" in message: self.generation_stage="tts"
        self.note = message; self._emit()

    def load(self, messages: list[Message], both=False, *, voice_id: str | None = None):
        self.stop()
        self.policy=BufferPolicy()
        validate_text("\n".join(message.text for message in messages if both or message.role == "assistant"))
        target_voice = (voice_id or self.config.settings.voice_id).strip()
        validate_voice_id(target_voice)
        self.voice = target_voice
        self.segments = build_segments(messages, both)
        self.document = document_id(messages, both, self.voice)
        self.durations = {}
        for index,segment in enumerate(self.segments):
            duration=self.library.cached_duration(audio_key(segment.text,self.voice))
            if duration: self.durations[index]=duration
        self._timeline_dirty=True
        self.index = 0; self.restore_ms = 0; self.state = "ready"
        self.note = f"已准备 {len(self.segments)} 句，尚未发送文字。"
        self._emit()

    def start(self, selected_message=None, from_beginning=False, selected_segment=None):
        if not self.segments: raise ReaderError("没有可朗读内容，请先复制回答或导入对话。")
        validate_voice_id(self.voice)
        self.config.validate()
        if self.active and self.paused and selected_message is None and selected_segment is None and not from_beginning:
            self.pause_toggle(); return
        if self.active and self.fetch_error and selected_message is None and selected_segment is None and not from_beginning:
            self.retry_generation(); return
        self.stop()
        self.index, self.restore_ms = 0, 0
        if selected_segment is not None:
            if not 0 <= selected_segment < len(self.segments): raise ReaderError("开始段落无效。")
            self.index = selected_segment
        elif selected_message is not None:
            candidates = [i for i, segment in enumerate(self.segments) if segment.message_index >= selected_message]
            if not candidates: raise ReaderError("所选位置之后没有符合模式的消息。")
            self.index = candidates[0]
        elif self.config.settings.restore_progress and not from_beginning:
            previous = self.library.load_progress(self.document)
            if previous and not previous[2] and 0 <= previous[0] < len(self.segments):
                self.index, self.restore_ms = previous[:2]
        self.active = True; self.paused = False; self.state = "loading"
        self._ensure(self.index); self._emit()

    def _schedule_pump(self):
        if self.active and not self.paused and not self.pump_timer.isActive(): self.pump_timer.start(0)

    def _buffer(self):
        end=self.index; milliseconds=0
        while end in self.ready:
            milliseconds+=self.ready[end].duration_ms
            end+=1
        if self.current_loaded:
            milliseconds=max(0,milliseconds-self.player.position())
        elif end>self.index:
            milliseconds=max(0,milliseconds-self.restore_ms)
        return milliseconds/1000/self.config.settings.speed,end

    def _pump(self):
        if not self.active or self.paused: return
        seconds,end=self._buffer()
        if not self.current_loaded and not self.gap_pending and self.index in self.ready:
            capacity=len(self.ready)>=self.policy.MAX_SEGMENTS or sum(item.size for item in self.ready.values())>=self.policy.MAX_BYTES
            if not self.rebuffering or seconds>=self.policy.RECOVERY_SECONDS or end>=len(self.segments) or self.fetch_error or capacity:
                self.rebuffering=False; self._play_ready()
        if self.fetch_error or self.fetching is not None: return
        seconds,end=self._buffer()
        if end>=len(self.segments): self.generation_stage="complete"; self._emit(); return
        capacity=len(self.ready)>=self.policy.MAX_SEGMENTS or sum(item.size for item in self.ready.values())>=self.policy.MAX_BYTES
        if (self.current_loaded or self.gap_pending) and (capacity or not self.policy.wants_more(seconds)):
            self.generation_stage="buffered"; self._emit(); return
        if capacity: return
        self._ensure(end)

    def retry_generation(self):
        # A failed network request is retried only on an explicit user action.
        if not self.active: return
        self.fetch_error=""; self.generation_stage="idle"; self.policy.filling=True
        self.note="已手动恢复后台生成。"; self._schedule_pump(); self._emit()

    def _ensure(self, index):
        if not self.active or index >= len(self.segments): return
        if index in self.ready:
            if index == self.index and not self.current_loaded and not self.rebuffering: self._play_ready()
            return
        if self.fetching is not None: return
        segment = self.segments[index]
        key = audio_key(segment.text, self.voice)
        cached = self.library.get(key)
        if cached:
            self._remember_duration(index,cached.duration_ms)
            self.ready[index] = cached; self._protect()
            if index == self.index and not self.rebuffering: self.note = "已使用本地缓存。"; self._play_ready()
            self._schedule_pump()
            return
        self.fetching = index
        self.generation_stage="connecting"
        started=time.monotonic()
        epoch = self.epoch
        def success(data, _evidence):
            if epoch != self.epoch or not self.active: return
            self.fetching = None
            try:
                self.last_delivery_seconds=time.monotonic()-started
                self.policy.delivered(self.last_delivery_seconds)
                self.generation_stage="idle"
                self.ready[index] = self.library.put(key, data)
                self._remember_duration(index,self.ready[index].duration_ms)
                self._protect(); self.library.prune()
                self.synthesis_succeeded.emit()
                if self.paused and hasattr(self.api, "set_paused"):
                    self.api.set_paused(True)
                if index == self.index and not self.rebuffering: self._play_ready()
                self._schedule_pump()
                self._emit()
            except (OSError, ReaderError) as error: self._fail(str(error))
        def failure(message):
            if epoch != self.epoch or not self.active: return
            self.fetching=None
            kind = getattr(self.api, "failure_kind", "")
            status = getattr(self.api, "failure_status", None)
            self.synthesis_failed.emit(message, kind, status)
            if self.paused and hasattr(self.api, "set_paused"):
                self.api.set_paused(True)
            if kind in {"network","service","rate_limit"}:
                self.fetch_error=message; self.generation_stage="network_error"
                self.note="后台生成已暂停；已有音频仍可播放。点击恢复生成可手动重试。"
                self._schedule_pump(); self._emit()
            else: self._fail(message)
        self.api.synthesize(segment.text, self.voice, success, failure)

    def _protect(self):
        self.library.protected = {item.key for item in self.ready.values()}

    def _play_ready(self):
        if not self.active or self.gap_pending or self.index not in self.ready: return
        item = self.ready[self.index]
        self.current_loaded = True
        self.player.setSource(QUrl.fromLocalFile(str(item.path)))
        self.player.setPlaybackRate(self.config.settings.speed)
        self.audio.setVolume(self.config.settings.volume / 100)
        if self.paused: self.state = "paused"
        else: self.state = "playing"; self.player.play()
        self.note = "正在朗读；后台按可播放时长补充缓冲。"
        self._schedule_pump()
        self._emit()

    def _media_status(self, status):
        if not self.active: return
        if status in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia):
            self._remember_duration(self.index,self.player.duration())
            if self.restore_ms:
                self.player.setPosition(min(self.restore_ms, max(0, self.player.duration() - 30)))
                self.restore_ms = 0
            self._emit()
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.current_loaded = False
            self.player.setSource(QUrl())
            self.ready.pop(self.index, None)
            self.index += 1; self.restore_ms = 0
            self._protect()
            if self.index >= len(self.segments):
                self.active = False; self.state = "completed"
                self.library.save_progress(self.document, len(self.segments) - 1, 0, True)
                self.note = "整条内容朗读完成。"; self._emit()
            else:
                self.library.save_progress(self.document, self.index, 0)
                self.state = "paused" if self.paused else "loading"
                self.gap_duration_ms=round(self.config.settings.sentence_gap_seconds*1000)
                self.gap_remaining_ms=self.gap_duration_ms
                self.gap_pending=self.gap_remaining_ms>0
                if self.gap_pending:
                    if not self.paused:
                        self.state="gap"; self.gap_timer.start(self.gap_remaining_ms)
                    self.note=f"句间停顿 {self.config.settings.sentence_gap_seconds} 秒。"
                elif self.index not in self.ready:
                    self.rebuffering=True; self.policy.stalled()
                    self.note="缓冲已用完，等待音频；恢复后先积累约5秒再续播。"
                if not self.paused: self._schedule_pump()
                self._emit()

    def _gap_left(self):
        return max(0,self.gap_timer.remainingTime()) if self.gap_timer.isActive() else self.gap_remaining_ms

    def _finish_gap(self):
        if not self.active or not self.gap_pending: return
        self.gap_pending=False; self.gap_remaining_ms=0
        self.state="paused" if self.paused else "loading"
        if self.index not in self.ready:
            self.rebuffering=True; self.policy.stalled()
            self.note="句间停顿结束，等待后续音频缓冲。"
        self._schedule_pump(); self._emit()

    def _position(self, position):
        if not self.active: return
        self._schedule_pump()
        self._emit()

    def pause_toggle(self):
        if not self.active: return
        if self.paused:
            self.paused = False
            if self.gap_pending:
                self.state="gap"; self.gap_timer.start(self.gap_remaining_ms)
            elif self.current_loaded: self.player.play(); self.state = "playing"
            else: self.state = "loading"
            self._schedule_pump()
        else:
            if self.gap_pending:
                self.gap_remaining_ms=self._gap_left(); self.gap_timer.stop()
            self.paused = True; self.pump_timer.stop(); self.player.pause(); self.state = "paused"; self.save_progress()
        if hasattr(self.api,"set_paused"): self.api.set_paused(self.paused)
        self._emit()

    def _stop_internal(self, emit=True):
        if self.active: self.save_progress()
        if self.current_loaded: self.restore_ms=self.player.position()
        self.active = self.paused = False
        self.gap_timer.stop(); self.gap_pending=False; self.gap_remaining_ms=0
        self.pump_timer.stop(); self.rebuffering=False; self.fetch_error=""; self.generation_stage="idle"
        self.epoch += 1; self.api.cancel()
        self.player.stop(); self.player.setSource(QUrl())
        self.current_loaded = False; self.fetching = None; self.ready.clear(); self._protect()
        self.state = "stopped"; self.note = "已停止，后续请求已取消。"
        if emit:
            self._emit()

    def stop(self):
        self._stop_internal(emit=True)

    def save_progress(self):
        if self.document and self.active and self.index < len(self.segments):
            position = self.player.position() if self.current_loaded else self.restore_ms
            self.library.save_progress(self.document, self.index, position)

    def _fail(self, message):
        if not self.active: return
        self.stop(); self.state = "error"; self.note = message; self._emit(); self.error.emit(message)

    def set_speed(self, speed):
        if not isinstance(speed,(int,float)) or not .5 <= speed <= 1.5:
            raise ReaderError("语速必须为 0.5～1.5 倍。")
        self.config.settings.speed = speed
        self.player.setPlaybackRate(speed)
        self.policy.filling=True
        self._schedule_pump()
        self._emit()

    def set_volume(self,value):
        if type(value) is not int or not 0<=value<=100: raise ReaderError("音量必须为0～100。")
        self.config.settings.volume=value; self.audio.setVolume(value/100); self._emit()

    def set_sentence_gap(self,seconds):
        if not valid_sentence_gap(seconds): raise ReaderError("句间停顿必须在0～60秒之间，以0.5秒为单位。")
        self.config.settings.sentence_gap_seconds=seconds
        if self.gap_pending:
            elapsed=self.gap_duration_ms-self._gap_left()
            self.gap_duration_ms=round(seconds*1000)
            self.gap_remaining_ms=max(0,self.gap_duration_ms-elapsed)
            self.gap_timer.stop()
            if self.gap_remaining_ms==0: self._finish_gap()
            elif not self.paused: self.gap_timer.start(self.gap_remaining_ms)
        self._emit()

    def _jump_to_sentence(self, target: int):
        self.config.validate()
        if not self.active:
            self.index = target
            self.restore_ms = 0
            self._emit()
            return
        was_paused = self.paused
        self._stop_internal(emit=False)
        self.index = target
        self.restore_ms = 0
        self.active = True
        self.paused = was_paused
        self.state = "paused" if was_paused else "loading"
        self._ensure(target)
        if was_paused and self.fetching is None and hasattr(self.api, "set_paused"):
            self.api.set_paused(True)
        self._emit()

    def move_sentence(self, step):
        if not self.segments: raise ReaderError("请先准备朗读内容。")
        target = max(0, min(len(self.segments) - 1, self.index + step))
        self._jump_to_sentence(target)

    def seek_ratio(self, ratio: float):
        if not self.segments:
            return
        ratio = max(0.0, min(1.0, float(ratio)))
        self._timeline(0)
        total = self._prefix_ms[-1]
        if total <= 0:
            return
        target_ms = round(ratio * total)
        target = len(self.segments) - 1
        for i in range(len(self.segments)):
            if target_ms < self._prefix_ms[i + 1]:
                target = i
                break
        if target != self.index or self.active:
            self._jump_to_sentence(target)

    def _remember_duration(self,index,duration):
        if duration>0 and self.durations.get(index)!=duration:
            self.durations[index]=duration; self._timeline_dirty=True

    def _timeline(self,position):
        if self._timeline_dirty:
            known_chars=sum(len(self.segments[i].text) for i in self.durations if i<len(self.segments))
            per_char=sum(self.durations.values())/known_chars if known_chars else 190
            self._prefix_ms=[0]; self._unknown_prefix=[0]
            for i,segment in enumerate(self.segments):
                self._prefix_ms.append(self._prefix_ms[-1]+self.durations.get(i,round(len(segment.text)*per_char)))
                self._unknown_prefix.append(self._unknown_prefix[-1]+int(i not in self.durations))
            self._timeline_dirty=False
        index=min(self.index,len(self.segments))
        total=self._prefix_ms[-1]
        elapsed=total if self.state=="completed" else min(total,self._prefix_ms[index]+position)
        return {"elapsed_ms":elapsed,"total_ms":total,"total_estimated":bool(self._unknown_prefix[-1]),
                "elapsed_estimated":bool(self._unknown_prefix[index])}

    def _emit(self):
        count = len(self.segments)
        done = sum(len(segment.text) for segment in self.segments[:min(self.index, count)])
        total = sum(len(segment.text) for segment in self.segments)
        duration = self.player.duration() if self.current_loaded else 0
        position = self.player.position() if self.current_loaded else self.restore_ms
        if self.index < count and duration > 0: done += len(self.segments[self.index].text) * min(1, position / duration)
        timeline=self._timeline(position)
        buffered,_end=self._buffer()
        stages={"price":"核实免费价格","connecting":"连接中","tts":"生成/下载中","rate_limit":"本地限速等待", "buffered":"缓冲充足","complete":"后续音频已备齐","network_error":"生成暂停，可手动恢复","idle":"准备补充"}
        status=f"缓冲可播约 {buffered:.0f} 秒 / 目标 {self.policy.target:.0f} 秒 · "+(stages.get(self.generation_stage,"就绪") if self.active else "已停止")
        if self.last_delivery_seconds and self.active: status+=f" · 上次准备 {self.last_delivery_seconds:.1f}秒"
        if self.rebuffering: status+=" · 积累续播缓冲中"
        self.changed.emit({"state": self.state, "segment": min(self.index + 1, count), "total": count,
                           "position": position, "duration": duration,
                           "progress": 1. if self.state == "completed" else done / total if total else 0.,
                           "text": self.segments[self.index].text if self.index < count else "",
                           "message_index": self.segments[self.index].message_index if self.index < count else -1,
                           "can_previous":bool(count) and (self.index>0 or position>0),
                           "can_next":self.index+1<count,"speed":self.config.settings.speed,
                           "buffer_seconds":buffered,"buffer_target_seconds":self.policy.target,
                           "buffer_summary":status,"generation_stage":self.generation_stage,
                           "generation_error":self.fetch_error,"rebuffering":self.rebuffering,
                           "last_delivery_seconds":self.last_delivery_seconds,
                           "volume":self.config.settings.volume,"sentence_gap_seconds":self.config.settings.sentence_gap_seconds,
                           "gap_pending":self.gap_pending,"gap_remaining_ms":self._gap_left() if self.gap_pending else 0,
                           "note": self.note,**timeline})
