"""UUID 工具：格式校验、离线 v3 生成、Mojang 正版查询（带本地缓存）。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid as _uuid

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
HEX32_RE = re.compile(r"^[0-9a-f]{32}$")

MOJANG_URL = "https://api.mojang.com/users/profiles/minecraft/{}"


def normalize(value: str) -> str:
    """容忍花括号、大写、32 位不带连字符的写法，统一成小写 8-4-4-4-12。"""
    s = str(value).strip().strip("{}").lower()
    if HEX32_RE.match(s):
        return f"{s[:8]}-{s[8:12]}-{s[12:16]}-{s[16:20]}-{s[20:]}"
    return s


def is_valid(value: str) -> bool:
    return bool(UUID_RE.match(normalize(value)))


def version(value: str) -> int:
    return int(normalize(value)[14], 16)


def variant(value: str) -> str:
    c = int(normalize(value)[19], 16)
    if c in (8, 9, 10, 11):
        return "RFC4122"
    if c in (12, 13, 14, 15):
        return "Microsoft"
    if c == 0:
        return "NCS"
    return "reserved"


def kind(value: str) -> str:
    """不承诺判断身份，只按版本位给出"像什么"。"""
    v = version(value)
    if v == 3:
        return "offline-v3"
    if v == 4:
        return "online-v4"
    return f"v{v}"


def offline_uuid(name: str) -> str:
    """vanilla 离线服务端规则：UUID.nameUUIDFromBytes("OfflinePlayer:" + name)，MD5 即 v3。"""
    digest = bytearray(hashlib.md5(("OfflinePlayer:" + name).encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30  # version = 3
    digest[8] = (digest[8] & 0x3F) | 0x80  # variant = RFC 4122
    return str(_uuid.UUID(bytes=bytes(digest)))


def validate(value: str) -> list[str]:
    """返回问题列表，空列表表示格式合法。"""
    u = normalize(value)
    problems = []
    if not UUID_RE.match(u):
        return ["not a hyphenated 8-4-4-4-12 uuid: %r" % value]
    if u[14] not in "345":
        problems.append("unexpected version nibble %r (expect 3/4, 5 rare)" % u[14])
    if variant(u) != "RFC4122":
        problems.append("unexpected variant nibble %r" % u[19])
    return problems


class MojangResolver:
    """正版 UUID 查询，带磁盘缓存；网络不可用时只读缓存，不静默编造。"""

    def __init__(self, cache_path: str | None = None, timeout: float = 10.0):
        self.cache_path = cache_path or os.path.join(
            os.path.expanduser("~"), ".symbiote", "mojang-cache.json"
        )
        self.timeout = timeout
        self.cache: dict[str, str | None] = {}
        try:
            with open(self.cache_path, encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict):
                self.cache = {str(k).lower(): v for k, v in raw.items()}
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
            tmp = self.cache_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.cache, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, self.cache_path)
        except OSError:
            pass

    def lookup(self, name: str, use_network: bool = True) -> str | None:
        key = name.lower()
        if key in self.cache:
            return self.cache[key]
        if not use_network:
            return None
        url = MOJANG_URL.format(urllib.parse.quote(name))
        try:
            with urllib.request.urlopen(url, timeout=self.timeout) as resp:
                payload = json.load(resp)
            value = normalize(payload["id"])
            if not is_valid(value):
                raise ValueError("bad id in response")
        except urllib.error.HTTPError as exc:
            value = None if exc.code in (204, 404) else None
            if exc.code not in (204, 404):
                return None
        except Exception:
            return None
        self.cache[key] = value
        self._save()
        time.sleep(0.12)
        return value
