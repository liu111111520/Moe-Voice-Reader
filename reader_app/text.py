from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

from .config import ReaderError


@dataclass(frozen=True)
class Message:
    role: str
    text: str


@dataclass(frozen=True)
class Segment:
    text: str
    message_index: int
    role: str


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(?ms)^\s*(`{3,}|~{3,})[^\n]*\n.*?(?:^\s*\1\s*$|\Z)", "\n（略过代码块）\n", text)
    text = re.sub(r"\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]", "（略过数学公式）", text)
    text = re.sub(r"\\\([\s\S]*?\\\)|(?<!\\)\$[^\n$]+\$", "（公式）", text)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://[^\s<>]+", "链接", text)
    text = re.sub(r"^[ \t]*(?:#{1,6}\s+|>\s*|[-*+]\s+)", "", text, flags=re.M)
    text = re.sub(r"^[ \t]*[-:| ]{3,}[ \t]*$", "", text, flags=re.M)
    text = re.sub(r"\[\s*\d+(?:\s*[,，-]\s*\d+)*\s*\]", "", text)
    text = text.replace("|", "，")
    text = re.sub(r"[*_`~\u200b-\u200d\ufeff]", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def split_text(text: str, limit=220, first_limit=100) -> list[str]:
    if not 40 <= first_limit <= limit <= 300:
        raise ReaderError("分段参数无效。")
    result, current = [], ""
    def capacity():
        return first_limit if not result else limit
    def flush():
        nonlocal current
        if current.strip(): result.append(current.strip())
        current = ""
    for paragraph in text.splitlines():
        for sentence in re.findall(r"[^。！？!?；;]+[。！？!?；;]*|[。！？!?；;]+", paragraph.strip()):
            rest = sentence.strip()
            while rest:
                cap = capacity()
                if current and len(current + rest) > cap:
                    flush(); continue
                if len(rest) <= cap:
                    current += rest; break
                end = cap
                for index in range(cap - 1, int(cap * .55) - 1, -1):
                    if rest[index] in "，,、：: \t": end = index + 1; break
                result.append(rest[:end].strip()); rest = rest[end:].lstrip()
        flush()
    return result


ROLE_NAMES = {"user": "user", "you": "user", "you said": "user", "human": "user", "用户": "user", "你": "user", "你说": "user", "提问": "user",
              "assistant": "assistant", "chatgpt": "assistant", "chatgpt said": "assistant", "gpt": "assistant", "ai": "assistant", "助手": "assistant", "回答": "assistant", "chatgpt 说": "assistant"}
ROLE_PATTERN = re.compile(r"^(" + "|".join(sorted(map(re.escape, ROLE_NAMES), key=len, reverse=True)) + r")(?:\s*[:：]\s*(.*))?$", re.I)


def parse_conversation(text: str) -> tuple[list[Message], str]:
    messages, content, role, found, fence = [], [], "assistant", False, ""
    def flush():
        value = "\n".join(content).strip()
        if value: messages.append(Message(role, value))
        content.clear()
    for raw in text.lstrip("\ufeff").splitlines():
        stripped = raw.strip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            fence = "" if fence == marker else marker if not fence else fence
            content.append(raw); continue
        marker = re.sub(r"^#{1,6}\s*", "", stripped).replace("**", "").strip()
        marker = re.sub(r"^\[(.*?)\]$", r"\1", marker)
        match = None if fence else ROLE_PATTERN.fullmatch(marker)
        # A normal sentence consisting of “回答” is content, unless explicitly
        # formatted as a heading/label. Keep common bare export labels working.
        if match and match[1].casefold() in {"回答", "提问", "你"} and ":" not in marker and "：" not in marker and stripped == marker:
            match = None
        if match:
            # Ignore an unlabelled preamble once labelled messages begin.
            if found: flush()
            else: content.clear()
            role, found = ROLE_NAMES[match[1].casefold()], True
            if match[2]: content.append(match[2])
        else: content.append(raw)
    flush()
    return messages, "" if found else "未发现明确角色标记，按一条 GPT 回答处理。"


def load_conversation(path: Path) -> tuple[list[Message], str]:
    if path.suffix.lower() not in {".txt", ".md", ".markdown"}:
        raise ReaderError("只支持 TXT 或 Markdown 文件。")
    raw = path.read_bytes()
    if len(raw) > 4 * 1024 * 1024:
        raise ReaderError("文件超过 4 MB，请拆分后导入。")
    encodings = ["utf-16"] if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else ["utf-8-sig", "gb18030"]
    for encoding in encodings:
        try: return parse_conversation(raw.decode(encoding))
        except UnicodeError: pass
    raise ReaderError("无法识别文本编码，请使用 UTF-8 保存。")


def build_segments(messages: list[Message], both=False) -> list[Segment]:
    result = []
    for index, message in enumerate(messages):
        if not both and message.role != "assistant": continue
        text = clean_text(message.text)
        if both and text:
            text = ("用户说：" if message.role == "user" else "ChatGPT 回答：") + text
        # One independently cached utterance per sentence gives exact sentence
        # navigation without guessing a seek position inside a generated MP3.
        for sentence in reading_sentences(text):
            for chunk in split_text(sentence, first_limit=100 if not result else 220):
                result.append(Segment(chunk, index, message.role))
    return result


def reading_sentences(text: str) -> list[str]:
    boundary = re.compile(r'[。！？!?；;]+[”’」』】\"\']*|\.(?=\s+[A-Z]|$)|\n+')
    result, start = [], 0
    for match in boundary.finditer(text):
        # Do not turn familiar English titles into stand-alone sentences.
        prefix = text[start:match.end()]
        if match[0] == "." and re.search(r"\b(?:Mr|Mrs|Ms|Dr|Prof|St|vs|e\.g|i\.e)\.$",prefix,re.I):
            continue
        sentence = prefix.strip()
        if sentence: result.append(sentence)
        start = match.end()
    if text[start:].strip(): result.append(text[start:].strip())
    return result


def document_id(messages: list[Message], both: bool, voice: str) -> str:
    value = {"v": 2, "voice": voice, "both": both, "messages": [[m.role, m.text] for m in messages]}
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def validate_text(text: str):
    if not text.strip(): raise ReaderError("剪贴板没有文字，请先点击 ChatGPT 回答的复制按钮。")
    if len(text) > 200000: raise ReaderError("文字超过 20 万字符，请缩小内容范围。")
    if re.search(r"\bsk-(?:fish-|proj-)?[A-Za-z0-9_-]{20,}", text):
        raise ReaderError("内容疑似包含 API Key，已停止，不会上传。")
