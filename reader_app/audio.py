from .config import ReaderError


def inspect_mp3(data: bytes) -> dict:
    offset = frames = 0
    seconds = 0.
    if data.startswith(b"ID3"):
        if len(data) < 10 or any(b & 128 for b in data[6:10]): raise ReaderError("音频 ID3 标签损坏。")
        offset = 10 + sum(data[6 + i] << (7 * (3 - i)) for i in range(4)) + (10 if data[5] & 16 else 0)
    while offset < len(data):
        if len(data) - offset == 128 and data[offset:offset + 3] == b"TAG": break
        if offset + 4 > len(data): raise ReaderError("音频被截断。")
        h = int.from_bytes(data[offset:offset + 4], "big")
        version, layer, bi, ri = (h >> 19) & 3, (h >> 17) & 3, (h >> 12) & 15, (h >> 10) & 3
        if h >> 21 != 0x7ff or version == 1 or layer != 1 or bi in (0, 15) or ri == 3: raise ReaderError("接口没有返回有效 MP3。")
        table = ([0,32,40,48,56,64,80,96,112,128,160,192,224,256,320] if version == 3 else [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160])
        rate = [44100,48000,32000][ri] // {3:1,2:2,0:4}[version]
        length = (144000 if version == 3 else 72000) * table[bi] // rate + ((h >> 9) & 1)
        if offset + length > len(data): raise ReaderError("音频帧被截断。")
        offset += length; frames += 1; seconds += (1152 if version == 3 else 576) / rate
    if frames < 2: raise ReaderError("收到的音频为空或不完整。")
    return {"frames": frames, "duration_ms": round(seconds * 1000), "bytes": len(data)}
