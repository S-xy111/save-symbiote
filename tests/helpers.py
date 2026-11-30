"""测试用最小 NBT 编码器（只覆盖测试需要的类型）。"""

import gzip
import struct


class S(str):
    pass


class B(int):
    pass


class L(int):
    pass


class IA(list):
    pass


def _enc(v):
    if isinstance(v, dict):
        body = b"".join(_tag(k, v[k]) for k in v)
        return 10, body + b"\x00"
    if isinstance(v, S):
        raw = str(v).encode("utf-8")
        return 8, struct.pack(">H", len(raw)) + raw
    if isinstance(v, IA):
        return 11, struct.pack(">i", len(v)) + struct.pack(">%di" % len(v), *v)
    if isinstance(v, B):
        return 1, bytes([int(v) & 0xFF])
    if isinstance(v, L):
        return 4, struct.pack(">q", int(v))
    if isinstance(v, int):
        return 3, struct.pack(">i", v)
    if isinstance(v, float):
        return 6, struct.pack(">d", v)
    if isinstance(v, list):
        if not v:
            return 9, b"\x00" + struct.pack(">i", 0)
        et, first = _enc(v[0])
        body = first
        for item in v[1:]:
            t2, p2 = _enc(item)
            assert t2 == et
            body += p2
        return 9, bytes([et]) + struct.pack(">i", len(v)) + body
    raise TypeError(type(v))


def _tag(name, value):
    t, payload = _enc(value)
    raw = name.encode("utf-8")
    return bytes([t]) + struct.pack(">H", len(raw)) + raw + payload


def nbt_root(d):
    return _tag("", d)


def write_gzip(path, data: bytes):
    with open(path, "wb") as fh:
        fh.write(gzip.compress(data, 6))


def uuid_ints(u):
    """UUID 的 4 个 32 位整数（NBT 用有符号表示）。"""
    h = u.replace("-", "")
    out = []
    for i in range(0, 32, 8):
        v = int(h[i:i + 8], 16)
        out.append(v - 2 ** 32 if v >= 2 ** 31 else v)
    return out


def player(uuid, level, inv_slots=3, xp=1000, pos=(0.0, 64.0, 0.0)):
    return {
        "UUID": IA(uuid_ints(uuid)),
        "XpLevel": level,
        "XpTotal": xp,
        "Health": 20.0,
        "Pos": list(pos),
        "Inventory": [{"Slot": B(i), "id": S("minecraft:stone")} for i in range(inv_slots)],
    }


def level_dat(host_player, level_name="新的世界", seed=L(12345), version=3465):
    data = {"LevelName": S(level_name), "DataVersion": version,
            "WorldGenSettings": {"seed": seed}}
    if host_player is not None:
        data["Player"] = host_player
    return nbt_root({"Data": data})
