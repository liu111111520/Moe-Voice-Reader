from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import hashlib
import json
import re
import time

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkProxyFactory, QNetworkReply, QNetworkRequest, QSslSocket

from .config import ConfigStore, MODEL, ReaderError

PRICE_URL = "https://docs.fish.audio/developer-guide/models-pricing/pricing-and-rate-limits.md"
API = "https://api.fish.audio"
PRICE_TTL_SECONDS = 300.0


def _http_error_detail(data: bytes) -> str:
    if not data:
        return ""
    text = data.decode("utf-8", errors="replace").strip()
    detail = ""
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            for key in ("detail", "message", "error"):
                value = parsed.get(key)
                if isinstance(value, str) and value.strip():
                    detail = value.strip()
                    break
                if isinstance(value, dict) and isinstance(value.get("message"), str):
                    detail = value["message"].strip()
                    break
    except ValueError:
        pass
    if not detail and not text.startswith("<"):
        detail = text.splitlines()[0].strip() if text.splitlines() else ""
    detail = " ".join(detail.split())
    if not detail or re.search(r"bearer\s+|sk-(?:fish-|proj-)?[A-Za-z0-9_-]{12,}", detail, re.I):
        return ""
    return detail[:117] + "..." if len(detail) > 120 else detail


class NonzeroModelPrice(ReaderError):
    pass


def zero_price_row(document: str) -> str:
    for line in document.splitlines():
        match = re.match(rf"^\s*\|\s*`?{re.escape(MODEL)}`?\s*\|\s*\\?\$([0-9]+(?:\.[0-9]+)?)\s*/\s*M\s+UTF-8\s+bytes\s*\|", line)
        if match:
            if match[1].strip("0."):
                raise NonzeroModelPrice(f"官方价格表已将 {MODEL} 标为收费，本次未发送合成请求。")
            return line.strip()
    raise ReaderError(f"官方价格表未确认 {MODEL} 仍为 $0，本次未发送合成请求。")


class FishClient(QObject):
    notice = Signal(str)
    def __init__(self, config: ConfigStore, parent=None):
        super().__init__(parent)
        self.config = config
        self.manager = QNetworkAccessManager(self)
        self.epoch = 0
        self.pending = set()
        self.starts = deque()
        self.verified_voices = {}
        self.policy = None
        self.policy_checked_at = -1e9
        self.tts_attempts = 0
        self.failure_kind=""
        self.failure_status = None
        self.scheduling_paused=False
        self.rate_timer = QTimer(self)
        self.rate_timer.setSingleShot(True)
        self.rate_callback = None
        self.rate_timer.timeout.connect(self._rate_ready)
        self.set_proxy()

    def set_proxy(self):
        self.policy = None
        self.policy_checked_at = -1e9
        QNetworkProxyFactory.setUseSystemConfiguration(bool(self.config.settings.use_system_proxy))
        if self.config.settings.use_system_proxy:
            self.manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.DefaultProxy))
        else:
            self.manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))

    def cancel(self):
        self.epoch += 1
        self.rate_timer.stop(); self.rate_callback = None
        self.scheduling_paused=False
        for reply in list(self.pending): reply.abort()

    def _rate_ready(self):
        if self.scheduling_paused: return
        callback, self.rate_callback = self.rate_callback, None
        if callback: callback()

    def set_paused(self,paused):
        self.scheduling_paused=paused
        if paused: self.rate_timer.stop()
        elif self.rate_callback is not None: self.rate_timer.start(0)

    def _request(self, method: str, url: str, body, success, failure, maximum=1024 * 1024):
        epoch = self.epoch
        def fail(message,kind="policy"):
            self.failure_kind=kind; failure(message)
        try:
            self.config.validate_disk_model()
            valid = (method == "GET" and (url == PRICE_URL or url == API + "/wallet/self/api-credit" or re.fullmatch(re.escape(API) + r"/model/[a-f0-9]{32}", url))) or (method == "POST" and url == API + "/v1/tts")
            if not valid: raise ReaderError("已阻止不允许的远程接口。")
            request = QNetworkRequest(QUrl(url))
            request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
            request.setTransferTimeout(90000)
            request.setRawHeader(b"User-Agent", b"FishDesktopReader/1.0")
            if url.startswith(API + "/"):
                request.setRawHeader(b"Authorization", ("Bearer " + self.config.get_key()).encode("ascii"))
                request.setRawHeader(b"model", MODEL.encode("ascii"))
                if bytes(request.rawHeader("model")) != MODEL.encode(): raise ReaderError("免费模型请求头校验失败。")
            if method == "POST":
                if not isinstance(body, dict) or set(body) != {"text", "reference_id", "format"} or body["format"] != "mp3" or not isinstance(body["text"], str) or not 1 <= len(body["text"]) <= 300:
                    raise ReaderError("已阻止超长文字或不允许的合成参数。")
                request.setRawHeader(b"Content-Type", b"application/json")
                self.tts_attempts += 1
                reply = self.manager.post(request, json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())
            else: reply = self.manager.get(request)
        except (ReaderError, UnicodeError) as error:
            message = str(error) if isinstance(error, ReaderError) else "本地 Key 格式错误。"
            QTimer.singleShot(0, lambda: fail(message) if epoch == self.epoch else None)
            return
        self.pending.add(reply)
        buffer = bytearray()
        issue = {"message": ""}
        deadline = QTimer(reply); deadline.setSingleShot(True)
        def timeout():
            issue["message"] = "免费接口连接超时，已停止，不会自动重试。"; reply.abort()
        deadline.timeout.connect(timeout); deadline.start(95000)
        def read():
            buffer.extend(bytes(reply.readAll()))
            if len(buffer) > maximum:
                issue["message"] = "接口响应超过安全大小限制。"; reply.abort()
        reply.readyRead.connect(read)
        def finished():
            deadline.stop()
            self.pending.discard(reply)
            try:
                if epoch != self.epoch: return
                read()
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                headers = {bytes(pair[0]).decode("latin1").lower(): bytes(pair[1]).decode("latin1") for pair in reply.rawHeaderPairs()}
                if issue["message"]: fail(issue["message"],"network" if "超时" in issue["message"] else "policy")
                elif status and 300 <= int(status) < 400: fail("接口发生重定向，已停止；不会把 Key 发往其他地址。")
                elif status and int(status) != 200:
                    self.failure_status = int(status)
                    kind = "rate_limit" if status == 429 else "service" if int(status) >= 500 else "policy"
                    detail = _http_error_detail(bytes(buffer))
                    suffix = f" 详情：{detail}" if detail else ""
                    if url == PRICE_URL:
                        fail(f"无法读取官方价格表（HTTP {status}），本次未发送合成请求。{suffix}", kind)
                    elif method == "POST" and status == 402:
                        fail(f"Fish Audio 拒绝免费合成（HTTP 402），可能需要 API 额度。{suffix}")
                    else:
                        fail(f"Fish Audio 请求失败（HTTP {status}）。{suffix}", kind)
                elif reply.error() != QNetworkReply.NetworkError.NoError:
                    reason = getattr(reply, "errorString", lambda: "")().strip()
                    backend = QSslSocket.activeBackend() or "unknown"
                    if reason and reason.lower() != "unknown error":
                        fail(f"无法连接免费服务（{reason}；TLS: {backend}）。请检查网络及系统代理；已停止，不会付费回退。", "network")
                    else:
                        fail(f"无法连接免费服务（TLS: {backend}）。请检查网络及系统代理；已停止，不会付费回退。", "network")
                elif status != 200: fail("没有取得有效 HTTP 响应，已停止。","network")
                else: success(bytes(buffer), headers)
            finally: reply.deleteLater()
        reply.finished.connect(finished)

    def check_price(self, success, failure):
        def received(data, _headers):
            try:
                row = zero_price_row(data.decode("utf-8"))
                self.policy = {"checked_at": datetime.now(timezone.utc).isoformat(), "row": row,
                               "sha256": hashlib.sha256(data).hexdigest(), "url": PRICE_URL}
                self.policy_checked_at = time.monotonic()
                success(self.policy)
            except NonzeroModelPrice as error:
                self.policy = None
                self.policy_checked_at = -1e9
                self.failure_kind = "priced"
                failure(str(error))
            except (ReaderError, UnicodeError) as error:
                self.policy = None
                self.policy_checked_at = -1e9
                failure(str(error) if isinstance(error, ReaderError) else "无法解析官方价格页，已停止。")
        def failed(message):
            self.policy = None
            self.policy_checked_at = -1e9
            failure(message)
        self._request("GET", PRICE_URL, None, received, failed)

    def wallet(self, success, failure):
        def received(data, _headers):
            try:
                value = json.loads(data)
                success({"credit": str(value["credit"]), "checked_at": datetime.now(timezone.utc).isoformat()})
            except (ValueError, KeyError): failure("余额接口响应无效，请在官方开发者账单中核实。")
        self._request("GET", API + "/wallet/self/api-credit", None, received, failure)

    def synthesize(self, text: str, voice: str, success, failure, *, force_price: bool = False):
        epoch = self.epoch
        self.failure_kind=""
        self.failure_status = None
        if not re.fullmatch(r"[a-f0-9]{32}", voice) or not text or len(text) > 300:
            failure("文字或音色参数无效。"); return
        def begin():
            if epoch != self.epoch: return
            if self.scheduling_paused:
                self.rate_callback=begin; return
            now = time.monotonic()
            while self.starts and now - self.starts[0] >= 60: self.starts.popleft()
            if len(self.starts) >= 20:
                wait_ms = max(50, int((60 - now + self.starts[0]) * 1000) + 30)
                self.notice.emit(f"本地安全限速，约 {wait_ms // 1000 + 1} 秒后继续。")
                self.rate_callback = begin; self.rate_timer.start(wait_ms); return
            self.starts.append(now)
            if not force_price and self.policy is not None and now - self.policy_checked_at < PRICE_TTL_SECONDS:
                verify_voice()
                return
            self.notice.emit("正在核实官方免费价格…")
            self.check_price(lambda _policy: verify_voice(), failure)
        def verify_voice():
            if epoch != self.epoch: return
            if time.monotonic() - self.verified_voices.get(voice, -1e9) < 1800: post(); return
            self.notice.emit("正在验证音色信息…")
            def received(data, _headers):
                try:
                    info = json.loads(data)
                    if info.get("_id") != voice or info.get("type") != "tts" or info.get("state") != "trained" or info.get("dmca_taken_down") or info.get("pvc_release_state") == "retired":
                        raise ReaderError("指定音色不可用，未发送 TTS 请求。")
                    self.verified_voices[voice] = time.monotonic(); post()
                except (ValueError, ReaderError) as error:
                    failure(str(error) if isinstance(error, ReaderError) else "音色查询结果无效，未发送 TTS 请求。")
            self._request("GET", API + "/model/" + voice, None, received, failure)
        def post():
            if epoch != self.epoch: return
            self.notice.emit("正在使用免费模型生成语音…")
            def received(data, headers):
                for name in ("model", "x-model", "x-fish-model"):
                    if name in headers and headers[name] != MODEL:
                        failure("服务端回显模型与免费模型不符，已停止。请核对官方账单。"); return
                media = headers.get("content-type", "").split(";", 1)[0].strip()
                if media not in {"audio/mpeg", "audio/mp3", "application/octet-stream"}:
                    failure("免费接口未返回 MP3 音频，已停止。"); return
                success(data, {"http_status": 200, "model_header": MODEL,
                               "server_model_echo": next((headers[name] for name in ("model", "x-model", "x-fish-model") if name in headers), None)})
            self._request("POST", API + "/v1/tts", {"text": text, "reference_id": voice, "format": "mp3"}, received, failure, 16 * 1024 * 1024)
        begin()
