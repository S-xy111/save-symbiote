"""映射表：构建、校验、读写 CSV。

一条硬规则：一个旧 UUID 只能对应一个新 UUID，一个新 UUID 也只能被一个旧 UUID 使用。
两条都违反就会把两个人的背包合并成一份，所以这里一律拒绝，不做"自动修复"。
"""

from __future__ import annotations

import csv
import io
import os
from dataclasses import dataclass, field

from . import uuidutil

HEADER = ["old_uuid", "new_uuid", "player", "note"]


@dataclass
class Entry:
    old: str
    new: str
    player: str = ""
    note: str = ""


@dataclass
class Mapping:
    entries: list[Entry] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def __len__(self):
        return len(self.entries)

    def active(self):
        return [e for e in self.entries if uuidutil.normalize(e.old) != uuidutil.normalize(e.new)]

    def to_csv(self, path: str) -> None:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(HEADER)
        for e in self.entries:
            writer.writerow([e.old, e.new, e.player, e.note])
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(buf.getvalue())

    @classmethod
    def from_csv(cls, path: str) -> "Mapping":
        rows = []
        with open(path, encoding="utf-8-sig", newline="") as fh:
            for row in csv.reader(fh):
                if not row or not any(cell.strip() for cell in row):
                    continue
                if len(row) < 2:
                    continue
                if not uuidutil.is_valid(row[0].strip()) and row[0].strip().lower() in ("old", "old_uuid"):
                    continue
                rows.append(Entry(
                    old=uuidutil.normalize(row[0]),
                    new=uuidutil.normalize(row[1]),
                    player=row[2].strip() if len(row) > 2 else "",
                    note=row[3].strip() if len(row) > 3 else "",
                ))
        return cls(entries=rows)


def validate(mapping: Mapping, world_uuids=None) -> Mapping:
    """就地补全 problems / warnings 并返回自身。"""
    seen_old: dict[str, int] = {}
    seen_new: dict[str, int] = {}
    for idx, e in enumerate(mapping.entries, 1):
        for label, value in (("old", e.old), ("new", e.new)):
            problems = uuidutil.validate(value)
            if problems:
                mapping.problems.append("line %d %s=%s: %s" % (idx, label, value, "; ".join(problems)))
        if e.old in seen_old:
            mapping.problems.append("line %d: 旧 UUID %s 重复（第 %d 行已出现）" % (idx, e.old, seen_old[e.old]))
        seen_old.setdefault(e.old, idx)
        if e.new in seen_new:
            mapping.problems.append("line %d: 新 UUID %s 重复（第 %d 行已出现）——会把两份数据合并" % (idx, e.new, seen_new[e.new]))
        seen_new.setdefault(e.new, idx)
        if uuidutil.normalize(e.old) == uuidutil.normalize(e.new):
            mapping.warnings.append("line %d: %s 新旧相同，属于空操作" % (idx, e.old))
        if uuidutil.version(e.new) not in (3, 4):
            mapping.warnings.append("line %d: 新 UUID 版本位是 %d，不常见" % (idx, uuidutil.version(e.new)))
        if world_uuids is not None and e.old not in world_uuids:
            mapping.warnings.append("line %d: 旧 UUID %s 不在存档里，工具会跳过它" % (idx, e.old))
    return mapping


def build(players: dict, policy: str, roster: dict | None = None,
          resolver=None, use_network: bool = True, assume: dict | None = None) -> Mapping:
    """players: {uuid: {"name": str|None}}；返回候选映射。"""
    roster = {k.lower(): v for k, v in (roster or {}).items()}
    assume = {k.lower(): uuidutil.normalize(v) for k, v in (assume or {}).items()}
    mapping = Mapping()

    for old, info in sorted(players.items()):
        name = info.get("name")
        new = None
        note = ""
        if old == "__host__":
            continue
        if policy == "keep":
            new = old
            note = "keep"
        elif name and name.lower() in assume:
            new = assume[name.lower()]
            note = "assume"
        elif name and name.lower() in roster:
            value = roster[name.lower()]
            if uuidutil.is_valid(value):
                new = uuidutil.normalize(value)
                note = "roster:explicit"
            elif str(value).lower() in ("premium", "online", "true", "1"):
                new = resolver.lookup(name, use_network) if resolver else None
                note = "roster:premium"
            else:
                new = uuidutil.offline_uuid(name)
                note = "roster:offline"
        elif policy in ("offline", "mixed"):
            if not name:
                mapping.problems.append("UUID %s 找不到玩家名，无法生成离线 UUID（用 --assume 名字=UUID 指定）" % old)
                continue
            new = uuidutil.offline_uuid(name)
            note = "offline"
        elif policy == "online":
            if not name:
                mapping.problems.append("UUID %s 找不到玩家名，无法查询正版 UUID" % old)
                continue
            new = resolver.lookup(name, use_network) if resolver else None
            note = "online"
            if not new:
                mapping.problems.append("查询不到 %s 的正版 UUID（名字改过/无正版/网络不可用）" % name)
                continue
        if not new:
            continue
        mapping.entries.append(Entry(old=old, new=new, player=name or "", note=note))

    return validate(mapping)


def load_roster(path: str) -> dict[str, str]:
    """两种写法都认：`名字,premium|offline` 或 `名字,<uuid>`。"""
    roster: dict[str, str] = {}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.reader(fh):
            if len(row) < 2 or not row[0].strip():
                continue
            name, value = row[0].strip(), row[1].strip()
            if name.lower() in ("name", "player"):
                continue
            roster[name] = value
    return roster
