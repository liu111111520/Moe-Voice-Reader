from __future__ import annotations

import base64
import ctypes
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

if os.name == "nt":
    from ctypes import wintypes

MODEL = "s3-pro-free"
LEGACY_MODEL = "s2.1-pro-free"
VOICE = "f82e3885ac22468eb6c773b96f2c5752"
VOICE_PRESETS = (
    ("甜妹（默认）", VOICE),
    ("清冷御姐", "6d3b9742ddb841088cb9ff2dd43fa1a2"),
    ("暖男", "75a9a6810394471d9d7e81d2d3422916"),
    ("冷面总裁", "e1774c82a5b84fc3906fa1cf8a1092a0"),
)
VOICE_PRESET_NAMES = {voice_id: label for label, voice_id in VOICE_PRESETS}
def default_home(platform: str | None = None, env: dict[str, str] | None = None, home: Path | None = None) -> Path:
    plat = platform or sys.platform
    environ = os.environ if env is None else env
    user_home = home or Path.home()
    if plat.startswith("win"):
        base = Path(environ.get("LOCALAPPDATA") or user_home / "AppData" / "Local")
    elif plat == "darwin":
        base = user_home / "Library" / "Application Support"
    else:
        base = Path(environ.get("XDG_DATA_HOME") or user_home / ".local" / "share")
    return base / "FishVoiceReader"


def key_storage_label(platform: str | None = None) -> str:
    plat = platform or sys.platform
    if plat.startswith("win"):
        return "当前 Windows 用户的 DPAPI 加密"
    if plat == "darwin":
        return "macOS 系统钥匙串（Keychain）或本机 0600 受限文件"
    return "Linux 系统密钥环（Secret Service）或本机 0600 受限文件"


DEFAULT_HOME = default_home()


class ReaderError(Exception):
    pass


def validate_voice_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{32}", value):
        raise ReaderError("音色 ID 必须为 32 位小写十六进制字符。")


def valid_sentence_gap(value):
    return type(value) in (int,float) and 0<=value<=60 and value*2%1==0


def protect(data: bytes, decrypt=False) -> bytes:
    if os.name != "nt":
        raise ReaderError("密钥加密需要 Windows DPAPI。")
    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]
    raw = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    incoming, outgoing = Blob(len(data), raw), Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if not function(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
        raise ReaderError("无法加密或解密 API Key，请在当前 Windows 用户下重新保存。")
    try:
        return ctypes.string_at(outgoing.data, outgoing.size)
    finally:
        kernel.LocalFree(outgoing.data)


@dataclass
class Settings:
    version: int = 1
    model: str = MODEL
    voice_id: str = VOICE
    custom_voice_id: str = ""
    key_cipher: str = ""
    cache_limit_mb: int = 512
    speed: float = 1.0
    volume: int = 80
    sentence_gap_seconds: float = 1.0
    restore_progress: bool = True
    close_to_tray: bool = True
    use_system_proxy: bool = True
    last_import: str = ""
    floating_player: bool = True
    clear_cache_on_start_and_exit: bool = True


class ConfigStore:
    def __init__(self, home: Path):
        self.home = home.resolve()
        self.directory = self.home / "data" / "desktop"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "config.json"
        self.key_file = self.directory / ".api_key"
        self._key_account = hashlib.sha256(str(self.home).encode("utf-8")).hexdigest()[:24]
        self._cached_key: tuple[str, str] | None = None
        self.load_error = ""
        self.settings = Settings()
        try:
            values = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(values, dict):
                raise ValueError()
            if "clear_cache_on_start_and_exit" not in values:
                startup = values.get("clear_cache_on_start", True)
                shutdown = values.get("clear_cache_on_exit", False)
                if type(startup) is not bool or type(shutdown) is not bool:
                    raise ValueError()
                values["clear_cache_on_start_and_exit"] = startup or shutdown
            active_voice = values.get("voice_id", VOICE)
            if "custom_voice_id" not in values and isinstance(active_voice, str) and active_voice not in VOICE_PRESET_NAMES:
                values["custom_voice_id"] = active_voice
            migrate_model = values.get("model") == LEGACY_MODEL
            if migrate_model:
                values["model"] = MODEL
            self.settings = Settings(**{name: value for name, value in values.items() if name in Settings.__dataclass_fields__})
            self.validate()
            if migrate_model:
                self.save()
        except FileNotFoundError:
            self._migrate_env()
        except (OSError, ValueError, TypeError, ReaderError):
            self.settings = Settings()
            self.load_error = "本地配置无效，请在设置中重新保存；远程请求已禁止。"

    def _migrate_env(self):
        legacy = self.home / ".env"
        if not legacy.is_file():
            return
        values = {}
        for line in legacy.read_text(encoding="utf-8-sig").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip().strip("\"'")
        key = values.get("FISH_API_KEY", "")
        if values.get("FISH_MODEL") in (MODEL, LEGACY_MODEL) and key:
            self.set_key(key)
            self.save()

    def validate(self):
        cfg = self.settings
        if self.load_error:
            raise ReaderError(self.load_error)
        if cfg.model != MODEL:
            raise ReaderError(f"模型配置不符：只允许 {MODEL}，已禁止远程调用。")
        validate_voice_id(cfg.voice_id)
        if cfg.custom_voice_id != "":
            validate_voice_id(cfg.custom_voice_id)
        if not isinstance(cfg.cache_limit_mb, int) or not 64 <= cfg.cache_limit_mb <= 10240:
            raise ReaderError("缓存上限必须为 64～10240 MB。")
        if not isinstance(cfg.speed, (int, float)) or not .5 <= cfg.speed <= 1.5:
            raise ReaderError("语速必须为 0.5～1.5 倍。")
        if type(cfg.volume) is not int or not 0<=cfg.volume<=100:
            raise ReaderError("音量必须为0～100。")
        if not valid_sentence_gap(cfg.sentence_gap_seconds):
            raise ReaderError("句间停顿必须在0～60秒之间，以0.5秒为单位。")
        if not all(type(value) is bool for value in (cfg.floating_player, cfg.clear_cache_on_start_and_exit,
                                                    cfg.restore_progress, cfg.close_to_tray, cfg.use_system_proxy)):
            raise ReaderError("本地开关设置无效。")
        if not all(isinstance(value, str) for value in (cfg.key_cipher, cfg.last_import)):
            raise ReaderError("本地配置格式无效。")

    def save(self):
        self.validate()
        temporary = self.path.with_suffix(".json.part")
        temporary.write_text(json.dumps(asdict(self.settings), ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.path)

    @staticmethod
    def _key_fingerprint(key: str) -> str:
        return hashlib.sha256(b"key-fp:" + key.encode("utf-8")).hexdigest()[:16]

    def _write_restricted_key(self, key: str):
        self.directory.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            try:
                os.chmod(self.directory, 0o700)
            except OSError:
                pass
        fd = os.open(str(self.key_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(key)
        finally:
            if os.name != "nt":
                try:
                    os.chmod(self.key_file, 0o600)
                except OSError:
                    pass

    def _delete_key_file(self):
        try:
            self.key_file.unlink()
        except FileNotFoundError:
            pass

    @staticmethod
    def _run_secret_tool(args: list[str], *, input_bytes: bytes | None = None) -> subprocess.CompletedProcess[bytes] | None:
        try:
            return subprocess.run(args, input=input_bytes, capture_output=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return None

    def set_key(self, key: str):
        key = key.strip()
        if not key or not key.isascii() or any(char.isspace() for char in key):
            raise ReaderError("API Key 为空或格式错误，请只在本地设置中填写。")
        if os.name == "nt":
            self.settings.key_cipher = base64.b64encode(protect(key.encode())).decode("ascii")
            self._cached_key = (self.settings.key_cipher, key)
            return
        fingerprint = self._key_fingerprint(key)
        if sys.platform == "darwin":
            res = self._run_secret_tool([
                "/usr/bin/security", "add-generic-password", "-U",
                "-s", "MoeVoiceReader", "-a", self._key_account, "-w", key,
            ])
            if res and res.returncode == 0:
                verify = self._run_secret_tool([
                    "/usr/bin/security", "find-generic-password",
                    "-s", "MoeVoiceReader", "-a", self._key_account, "-w",
                ])
                if verify and verify.returncode == 0 and verify.stdout.decode("utf-8", errors="ignore").strip() == key:
                    self._delete_key_file()
                    self.settings.key_cipher = f"keychain:macos:{fingerprint}"
                    self._cached_key = (self.settings.key_cipher, key)
                    return
        elif os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            res = self._run_secret_tool(
                ["secret-tool", "store", "--label=MoeVoiceReader API Key",
                 "service", "MoeVoiceReader", "account", self._key_account],
                input_bytes=key.encode("utf-8"),
            )
            if res and res.returncode == 0:
                verify = self._run_secret_tool(
                    ["secret-tool", "lookup", "service", "MoeVoiceReader", "account", self._key_account]
                )
                if verify and verify.returncode == 0 and verify.stdout.decode("utf-8", errors="ignore").strip() == key:
                    self._delete_key_file()
                    self.settings.key_cipher = f"secret-tool:linux:{fingerprint}"
                    self._cached_key = (self.settings.key_cipher, key)
                    return
        self._write_restricted_key(key)
        self.settings.key_cipher = f"file:restricted:{fingerprint}"
        self._cached_key = (self.settings.key_cipher, key)

    def get_key(self) -> str:
        cipher = self.settings.key_cipher
        if not cipher:
            raise ReaderError("请先在设置页填写并保存 Fish Audio API Key。")
        if self._cached_key is not None and self._cached_key[0] == cipher:
            return self._cached_key[1]
        if cipher.startswith("keychain:macos"):
            res = self._run_secret_tool([
                "/usr/bin/security", "find-generic-password",
                "-s", "MoeVoiceReader", "-a", self._key_account, "-w",
            ])
            value = res.stdout.decode("utf-8", errors="ignore").strip() if res and res.returncode == 0 else ""
            if value:
                self._cached_key = (cipher, value)
                return value
            raise ReaderError("无法从 macOS 钥匙串读取 API Key，请重新填写并保存。")
        if cipher.startswith("secret-tool:linux"):
            res = self._run_secret_tool([
                "secret-tool", "lookup", "service", "MoeVoiceReader", "account", self._key_account,
            ])
            value = res.stdout.decode("utf-8", errors="ignore").strip() if res and res.returncode == 0 else ""
            if value:
                self._cached_key = (cipher, value)
                return value
            raise ReaderError("无法从系统密钥环读取 API Key，请重新填写并保存。")
        if cipher.startswith("file:restricted"):
            try:
                value = self.key_file.read_text(encoding="utf-8").strip()
            except OSError:
                value = ""
            if value:
                self._cached_key = (cipher, value)
                return value
            raise ReaderError("无法读取本地受限 Key 文件，请重新填写并保存。")
        try:
            value = protect(base64.b64decode(cipher, validate=True), decrypt=True).decode()
            self._cached_key = (cipher, value)
            return value
        except (ValueError, UnicodeError):
            raise ReaderError("无法解密本地 Key，请重新填写并保存。") from None

    def clear_key(self):
        if sys.platform == "darwin":
            self._run_secret_tool([
                "/usr/bin/security", "delete-generic-password",
                "-s", "MoeVoiceReader", "-a", self._key_account,
            ])
        elif os.name != "nt" and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            self._run_secret_tool([
                "secret-tool", "clear", "service", "MoeVoiceReader", "account", self._key_account,
            ])
        self._delete_key_file()
        self.settings.key_cipher = ""
        self._cached_key = None

    def validate_disk_model(self):
        # Recheck the persisted model immediately before every remote request.
        if self.path.is_file():
            try:
                stored = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(stored, dict):
                    raise ValueError()
            except (OSError, ValueError):
                raise ReaderError("无法读取本地模型配置，请在设置中重新保存。") from None
            if stored.get("model") != MODEL:
                raise ReaderError(f"配置文件中的模型不是 {MODEL}，已禁止远程调用。")
        self.validate()
