"""世界扫描：谁在里面、每个 UUID 出现在哪些文件。"""

from __future__ import annotations

import gzip
import json
import os
import re

from . import nbt, region, uuidutil

TEXT_EXT = {".json", ".json5", ".snbt", ".toml", ".txt", ".yml", ".yaml",
            ".properties", ".cfg", ".conf", ".mcmeta"}
NBT_EXT = {".dat", ".cosarmor"}

LOG_UUID_RE = re.compile(r"UUID of player (\S+) is ([0-9a-fA-F-]{32,36})")
TEAM_NAME_RE = re.compile(r'player_name:\s*"([^"]*)"')


def _pairs(uuids):
    """旧/新 UUID 的所有书写形态：16 字节、带连字符、32 位十六进制。"""
    out = {}
    for u in uuids:
        u = uuidutil.normalize(u)
        hexed = u.replace("-", "")
        out[u] = {
            "uuid": u,
            "bytes": bytes.fromhex(hexed),
            "text": u.encode(),
            "hex": hexed.encode(),
        }
    return out


def _count_text(blob: bytes, pairs) -> dict:
    low = blob.lower()
    return {u: low.count(p["text"]) + low.count(p["hex"]) for u, p in pairs.items()}


def _count_bytes(data: bytes, pairs) -> dict:
    out = {}
    for u, p in pairs.items():
        n = data.count(p["bytes"])
        if b"uuid" in data or b"UUID" in data or n:
            n += data.lower().count(p["text"]) + data.lower().count(p["hex"])
        out[u] = n
    return out


def discover(world: str) -> dict:
    """只发现"存档里真的有数据"的 UUID；usercache 仅用来补充名字。

    这一点很重要：实例目录里的 usercache 往往混着别的服务器/别的世界的玩家，
    如果把它们也算进来，名单里会凭空多出一堆没有数据的"幽灵玩家"。
    """
    players: dict[str, dict] = {}
    names: dict[str, str] = {}

    def touch(u, source):
        u = uuidutil.normalize(u)
        if not uuidutil.is_valid(u):
            return
        info = players.setdefault(u, {"name": None, "sources": []})
        if source not in info["sources"]:
            info["sources"].append(source)

    for sub, label in (("playerdata", "playerdata"), ("advancements", "advancements"),
                       ("stats", "stats")):
        folder = os.path.join(world, sub)
        if not os.path.isdir(folder):
            continue
        for f in os.listdir(folder):
            stem = os.path.splitext(f)[0]
            if uuidutil.is_valid(stem):
                touch(stem, label)

    teams = os.path.join(world, "ftbteams", "player")
    if os.path.isdir(teams):
        for f in os.listdir(teams):
            stem = os.path.splitext(f)[0]
            if not uuidutil.is_valid(stem):
                continue
            touch(stem, "ftbteams")
            try:
                text = open(os.path.join(teams, f), encoding="utf-8", errors="replace").read()
                m = TEAM_NAME_RE.search(text)
                if m:
                    names[uuidutil.normalize(stem)] = m.group(1)
            except OSError:
                pass

    level = os.path.join(world, "level.dat")
    host = None
    if os.path.isfile(level):
        try:
            data = nbt.load(level)
            player = data.get("Data", {}).get("Player") or {}
            host = nbt.uuid_of(player) if player else None
            if host:
                touch(host, "level.dat")
        except Exception:
            pass

    for root in (world, os.path.dirname(world), os.path.dirname(os.path.dirname(world))):
        path = os.path.join(root, "usercache.json")
        if not os.path.isfile(path):
            continue
        try:
            entries = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for entry in entries if isinstance(entries, list) else []:
            u, name = entry.get("uuid"), entry.get("name")
            if u and uuidutil.is_valid(u) and name:
                names.setdefault(uuidutil.normalize(u), name)

    for u, info in players.items():
        info["name"] = info["name"] or names.get(u)

    return {"players": players, "host": host}


def logs_names(directory: str) -> dict:
    """从 logs/*.log* 里抓 "UUID of player X is <uuid>"。"""
    found: dict[str, str] = {}
    if not os.path.isdir(directory):
        return found
    for f in os.listdir(directory):
        if not f.endswith((".log", ".log.gz", ".txt")):
            continue
        path = os.path.join(directory, f)
        try:
            if f.endswith(".gz"):
                text = gzip.open(path, "rt", encoding="utf-8", errors="replace").read()
            else:
                text = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for name, uuid in LOG_UUID_RE.findall(text):
            if uuidutil.is_valid(uuid):
                found[uuidutil.normalize(uuid)] = name
    return found


def references(world: str, uuids, include_regions: bool = True) -> dict:
    """{uuid: {相对路径: 命中次数}}；只统计，不修改。"""
    pairs = _pairs(uuids)
    result = {u: {} for u in pairs}
    for dirpath, _dirnames, filenames in os.walk(world):
        for fname in filenames:
            path = os.path.join(dirpath, fname)
            rel = os.path.relpath(path, world)
            ext = os.path.splitext(fname)[1].lower()
            try:
                if ext in TEXT_EXT:
                    blob = open(path, "rb").read()
                    for u, n in _count_text(blob, pairs).items():
                        if n:
                            result[u][rel] = n
                elif ext in NBT_EXT:
                    blob = open(path, "rb").read()
                    if blob[:2] == b"\x1f\x8b":
                        blob = gzip.decompress(blob)
                    for u, n in _count_bytes(blob, pairs).items():
                        if n:
                            result[u][rel] = n
                elif ext == ".mca" and include_regions:
                    with open(path, "rb") as fh:
                        raw = fh.read()
                    for _index, ctype, payload in region.read_entries(raw):
                        data = region.decompress(ctype, payload)
                        for u, n in _count_bytes(data, pairs).items():
                            if n:
                                result[u][rel] = result[u].get(rel, 0) + n
            except Exception:
                continue
    return result


def leftovers(world: str, uuids, include_regions: bool = True) -> dict:
    """只看"还有没有残留"，用于迁移后验收。"""
    return {u: v for u, v in references(world, uuids, include_regions).items() if v}
