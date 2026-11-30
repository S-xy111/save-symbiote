"""最小 NBT 读取器 + level.dat 玩家数据嫁接。

只做两件事：
1. 读（用于报告与校验）；
2. 把 playerdata/<uuid>.dat 的玩家 compound 原样嫁接到 level.dat 的 Data.Player。

不做 NBT 重序列化——玩家数据是定长 UUID + 原样字节搬运，重写反而会丢掉类型信息。
"""

from __future__ import annotations

import gzip
import struct

ROOT_TAG = 0x0A


class NBTError(Exception):
    pass


def read_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw[:2] == b"\x1f\x8b":
        return gzip.decompress(raw)
    return raw


def _u16(data: bytes, pos: int) -> int:
    return struct.unpack(">H", data[pos:pos + 2])[0]


def _i32(data: bytes, pos: int) -> int:
    return struct.unpack(">i", data[pos:pos + 4])[0]


def skip(tag: int, data: bytes, pos: int) -> int:
    """跳过 tag 的 payload，返回 payload 结束位置。"""
    if tag == 0:
        return pos
    if tag == 1:
        return pos + 1
    if tag == 2:
        return pos + 2
    if tag == 3:
        return pos + 4
    if tag == 4:
        return pos + 8
    if tag == 5:
        return pos + 4
    if tag == 6:
        return pos + 8
    if tag == 7:
        return pos + 4 + _i32(data, pos)
    if tag == 8:
        return pos + 2 + _u16(data, pos)
    if tag == 9:
        elem = data[pos]
        count = _i32(data, pos + 1)
        pos += 5
        for _ in range(count):
            pos = skip(elem, data, pos)
        return pos
    if tag == 10:
        while True:
            child = data[pos]
            pos += 1
            if child == 0:
                return pos
            pos += 2 + _u16(data, pos)
            pos = skip(child, data, pos)
    if tag == 11:
        return pos + 4 + 4 * _i32(data, pos)
    if tag == 12:
        return pos + 4 + 8 * _i32(data, pos)
    raise NBTError("unknown tag %d at %d" % (tag, pos))


def parse(data: bytes):
    """返回 (tag, name, value, end_pos)。"""
    if not data:
        raise NBTError("empty nbt")
    tag = data[0]
    name_len = _u16(data, 1)
    name = data[3:3 + name_len].decode("utf-8", "replace")
    pos = 3 + name_len
    value, end = _payload(tag, data, pos)
    return tag, name, value, end


def _payload(tag: int, data: bytes, pos: int):
    if tag == 1:
        return struct.unpack(">b", data[pos:pos + 1])[0], pos + 1
    if tag == 2:
        return struct.unpack(">h", data[pos:pos + 2])[0], pos + 2
    if tag == 3:
        return struct.unpack(">i", data[pos:pos + 4])[0], pos + 4
    if tag == 4:
        return struct.unpack(">q", data[pos:pos + 8])[0], pos + 8
    if tag == 5:
        return struct.unpack(">f", data[pos:pos + 4])[0], pos + 4
    if tag == 6:
        return struct.unpack(">d", data[pos:pos + 8])[0], pos + 8
    if tag == 7:
        length = _i32(data, pos)
        return data[pos + 4:pos + 4 + length], pos + 4 + length
    if tag == 8:
        length = _u16(data, pos)
        return data[pos + 2:pos + 2 + length].decode("utf-8", "replace"), pos + 2 + length
    if tag == 9:
        elem = data[pos]
        count = _i32(data, pos + 1)
        pos += 5
        out = []
        for _ in range(count):
            item, pos = _payload(elem, data, pos)
            out.append(item)
        return out, pos
    if tag == 10:
        out = {}
        while True:
            child = data[pos]
            pos += 1
            if child == 0:
                return out, pos
            length = _u16(data, pos)
            key = data[pos + 2:pos + 2 + length].decode("utf-8", "replace")
            pos += 2 + length
            out[key], pos = _payload(child, data, pos)
    if tag == 11:
        count = _i32(data, pos)
        vals = struct.unpack(">%di" % count, data[pos + 4:pos + 4 + count * 4])
        return list(vals), pos + 4 + count * 4
    if tag == 12:
        count = _i32(data, pos)
        vals = struct.unpack(">%dq" % count, data[pos + 4:pos + 4 + count * 8])
        return list(vals), pos + 4 + count * 8
    raise NBTError("unknown tag %d at %d" % (tag, pos))


def load(path: str):
    return parse(read_bytes(path))[2]


def uuid_of(player: dict) -> str | None:
    raw = player.get("UUID")
    if not isinstance(raw, list) or len(raw) != 4:
        return None
    hexed = "".join("%08x" % (v & 0xFFFFFFFF) for v in raw)
    return "%s-%s-%s-%s-%s" % (hexed[:8], hexed[8:12], hexed[12:16], hexed[16:20], hexed[20:])


def player_payload(path: str) -> bytes:
    """从 playerdata/<uuid>.dat 取出玩家 compound 的完整字节（含结尾 0x00）。"""
    data = read_bytes(path)
    if data[0] != ROOT_TAG:
        raise NBTError("%s: root is not TAG_Compound" % path)
    name_len = _u16(data, 1)
    start = 3 + name_len
    end = skip(ROOT_TAG, data, start)
    return data[start:end]


def player_compound(path: str) -> dict:
    data = read_bytes(path)
    return parse(data)[2]


def player_payload_from_level(level_path: str) -> bytes:
    """从 level.dat 取出 Data.Player 的完整字节（含结尾 0x00）。"""
    data = read_bytes(level_path)
    marker = b"\x0a\x00\x06Player"
    idx = data.find(marker)
    if idx < 0:
        raise NBTError("level.dat has no Data.Player")
    start = idx + len(marker)
    end = skip(ROOT_TAG, data, start)
    return data[start:end]


def _write(path: str, data: bytes, compressed: bool) -> None:
    payload = gzip.compress(data, 6) if compressed else data
    tmp = path + ".symbiote-tmp"
    with open(tmp, "wb") as fh:
        fh.write(payload)
    import os

    os.replace(tmp, path)


def splice_player(level_path: str, payload: bytes) -> None:
    """把 payload 写进 level.dat 的 Data.Player；保留其余所有字节。"""
    with open(level_path, "rb") as fh:
        raw = fh.read()
    compressed = raw[:2] == b"\x1f\x8b"
    data = gzip.decompress(raw) if compressed else raw
    marker = b"\x0a\x00\x06Player"
    idx = data.find(marker)
    if idx < 0:
        raise NBTError("level.dat has no Data.Player")
    start = idx + len(marker)
    end = skip(ROOT_TAG, data, start)
    _write(level_path, data[:idx] + marker + payload + data[end:], compressed)


def remove_player(level_path: str) -> None:
    """删除 Data.Player（专用服务器不需要它，单人档会退回到 playerdata）。"""
    with open(level_path, "rb") as fh:
        raw = fh.read()
    compressed = raw[:2] == b"\x1f\x8b"
    data = gzip.decompress(raw) if compressed else raw
    marker = b"\x0a\x00\x06Player"
    idx = data.find(marker)
    if idx < 0:
        raise NBTError("level.dat has no Data.Player")
    end = skip(ROOT_TAG, data, idx + len(marker))
    _write(level_path, data[:idx] + data[end:], compressed)
