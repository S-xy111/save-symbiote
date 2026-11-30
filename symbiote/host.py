"""单人档主机玩家（level.dat:Data.Player）的查看与切换。

这是"我明明是 0025md6，进去却是别人的背包"的根因：
单人世界永远加载 level.dat 里的那份玩家数据，与登录账号的 UUID 无关。
"""

from __future__ import annotations

import os
import shutil
import time

from . import nbt, uuidutil


class HostError(Exception):
    pass


def show(world: str) -> dict:
    path = os.path.join(world, "level.dat")
    if not os.path.isfile(path):
        raise HostError("找不到 level.dat：%s" % world)
    data = nbt.load(path)
    player = data.get("Data", {}).get("Player")
    info = {"world": os.path.abspath(world), "has_player": bool(player)}
    if player:
        info.update({
            "uuid": nbt.uuid_of(player),
            "level": player.get("XpLevel"),
            "xp_total": player.get("XpTotal"),
            "inventory": len(player.get("Inventory") or []),
            "pos": [round(v, 1) for v in (player.get("Pos") or [])],
            "health": player.get("Health"),
        })
    info["playerdata"] = sorted(
        f[:-4] for f in os.listdir(os.path.join(world, "playerdata"))
        if f.endswith(".dat")
    ) if os.path.isdir(os.path.join(world, "playerdata")) else []
    return info


def resolve_player(world: str, who: str) -> str:
    """who 可以是 UUID，也可以是玩家名（从 playerdata + ftbteams/usercache 里找）。"""
    if uuidutil.is_valid(who):
        uuid = uuidutil.normalize(who)
        if not os.path.isfile(os.path.join(world, "playerdata", uuid + ".dat")):
            raise HostError("playerdata 里没有 %s" % uuid)
        return uuid

    from . import scan
    players = scan.discover(world)["players"]
    hits = [u for u, info in players.items() if (info.get("name") or "").lower() == who.lower()]
    if not hits:
        raise HostError("找不到名字为 %s 的 playerdata（可用 UUID 指定）" % who)
    if len(hits) > 1:
        raise HostError("名字 %s 对应多个 UUID：%s" % (who, ", ".join(hits)))
    return hits[0]


def set_player(world: str, who: str, backup_dir: str | None = None) -> dict:
    uuid = resolve_player(world, who)
    dat = os.path.join(world, "playerdata", uuid + ".dat")
    if os.path.exists(os.path.join(world, "session.lock")):
        from .apply import is_locked
        if is_locked(world):
            raise HostError("世界正在被写入（session.lock 被占用），先完全退出游戏")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    bak = os.path.join(backup_dir or world, "level.dat.host-%s.bak" % stamp)
    shutil.copy2(os.path.join(world, "level.dat"), bak)

    payload = nbt.player_payload(dat)
    nbt.splice_player(os.path.join(world, "level.dat"), payload)
    return {"uuid": uuid, "source": dat, "level_dat_backup": bak}


def clear_player(world: str, backup_dir: str | None = None) -> dict:
    level = os.path.join(world, "level.dat")
    data = nbt.load(level)
    if not data.get("Data", {}).get("Player"):
        return {"changed": False, "reason": "level.dat 里本来就没有 Data.Player"}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bak = os.path.join(backup_dir or world, "level.dat.host-%s.bak" % stamp)
    shutil.copy2(level, bak)
    nbt.remove_player(level)
    return {"changed": True, "level_dat_backup": bak}


def export_player(world: str, force: bool = False) -> dict:
    """把 level.dat 里的主机玩家导出成 playerdata/<uuid>.dat。

    单人档搬专用服务器时的缺口：主机数据常常只存在于 level.dat，
    服务端只读 playerdata，不导出就会"清空"。
    """
    info = show(world)
    if not info["has_player"]:
        raise HostError("level.dat 里没有 Data.Player，没有可导出的数据")
    uuid = info["uuid"]
    payload = nbt.player_payload_from_level(os.path.join(world, "level.dat"))
    folder = os.path.join(world, "playerdata")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, uuid + ".dat")
    backup = None
    if os.path.exists(dest):
        if not force:
            raise HostError("%s 已存在；确认要覆盖请加 --force" % dest)
        backup = dest + ".bak-%s" % time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(dest, backup)

    body = b"\x0a\x00\x00" + payload  # 根 TAG_Compound，名为空
    tmp = dest + ".symbiote-tmp"
    import gzip

    with open(tmp, "wb") as fh:
        fh.write(gzip.compress(body, 6))
    os.replace(tmp, dest)
    return {"uuid": uuid, "written": dest, "backup": backup}
