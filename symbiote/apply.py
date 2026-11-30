"""迁移执行：备份 → 预检 → 替换 → 改名 → 验收 → 清单。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time

from . import nbt, region, scan, uuidutil

TEXT_EXT = scan.TEXT_EXT
NBT_EXT = scan.NBT_EXT


class MigrateError(Exception):
    pass


def is_locked(world: str) -> bool:
    """session.lock 能被独占锁定就说明没有进程在写。"""
    path = os.path.join(world, "session.lock")
    if not os.path.exists(path):
        return False
    try:
        fh = open(path, "r+b")
    except OSError:
        return True
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fh, fcntl.LOCK_UN)
        return False
    except OSError:
        return True
    finally:
        fh.close()


def _hash_tree(root: str) -> dict:
    out = {}
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            path = os.path.join(dirpath, f)
            rel = os.path.relpath(path, root)
            h = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            out[rel] = h.hexdigest()
    return out


def backup(world: str, dest: str | None = None, do_hash: bool = True) -> str:
    dest = dest or "%s.symbiote-backup-%s" % (world.rstrip("\\/"), time.strftime("%Y%m%d-%H%M%S"))
    if os.path.exists(dest):
        raise MigrateError("备份目录已存在：%s" % dest)
    shutil.copytree(world, dest)
    meta = {"source": os.path.abspath(world), "created": time.strftime("%Y-%m-%d %H:%M:%S")}
    if do_hash:
        meta["sha256"] = _hash_tree(dest)
    with open(os.path.join(dest, "symbiote-backup.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    return dest


def _lookup(mapping) -> dict:
    table = {}
    for e in mapping.active():
        old, new = uuidutil.normalize(e.old), uuidutil.normalize(e.new)
        old_hex, new_hex = old.replace("-", ""), new.replace("-", "")
        table[old.encode()] = new.encode()
        table[old_hex.encode()] = new_hex.encode()
        table[old.upper().encode()] = new.encode()
        table[old_hex.upper().encode()] = new_hex.encode()
        table[bytes.fromhex(old_hex)] = bytes.fromhex(new_hex)
    return table


class Transformer:
    def __init__(self, table):
        self.table = table
        self.text_table = {k: v for k, v in table.items() if len(k) in (32, 36)}
        self.text_re = re.compile(
            b"|".join(re.escape(k) for k in sorted(self.text_table, key=len, reverse=True))
        ) if self.text_table else None
        self.all_re = re.compile(
            b"|".join(re.escape(k) for k in sorted(table, key=len, reverse=True))
        ) if table else None

    @staticmethod
    def _sub(regex, table, data):
        if regex is None:
            return data, 0
        counter = [0]

        def repl(match):
            counter[0] += 1
            return table[match.group(0)]

        return regex.sub(repl, data), counter[0]

    def text(self, data: bytes):
        return self._sub(self.text_re, self.text_table, data)

    def binary(self, data: bytes):
        return self._sub(self.all_re, self.table, data)


def apply(world: str, mapping, backup_dir: str | None = None, dry: bool = False,
          progress=print) -> dict:
    entries = mapping.active()
    report = {
        "world": os.path.abspath(world),
        "mapping": [{"old": e.old, "new": e.new, "player": e.player} for e in entries],
        "dry_run": dry, "text": {}, "nbt": {}, "region": {}, "renamed": [],
        "errors": [], "backup": None,
    }
    if not entries:
        report["errors"].append("映射里没有需要执行的条目")
        return report
    if not os.path.isdir(world):
        raise MigrateError("世界目录不存在：%s" % world)
    if is_locked(world):
        raise MigrateError("session.lock 被占用：服务器/游戏仍在运行，先完全停机")
    if not dry:
        report["backup"] = backup(world, backup_dir)
        progress("备份完成：%s" % report["backup"])

    table = _lookup(mapping)
    trans = Transformer(table)

    for dirpath, _dirs, files in os.walk(world):
        for fname in files:
            if fname.endswith(".symbiote-tmp") or fname == "symbiote-backup.json":
                continue
            path = os.path.join(dirpath, fname)
            rel = os.path.relpath(path, world)
            ext = os.path.splitext(fname)[1].lower()
            try:
                if ext in TEXT_EXT:
                    blob = open(path, "rb").read()
                    new, n = trans.text(blob)
                    if n:
                        report["text"][rel] = n
                        if not dry:
                            _atomic_write(path, new)
                elif ext in NBT_EXT:
                    blob = open(path, "rb").read()
                    is_gzip = blob[:2] == b"\x1f\x8b"
                    if is_gzip:
                        import gzip as _g
                        data = _g.decompress(blob)
                    else:
                        data = blob
                    new, n = trans.binary(data)
                    if n:
                        report["nbt"][rel] = n
                        if not dry:
                            import gzip as _g
                            _atomic_write(path, _g.compress(new, 6) if is_gzip else new)
                elif ext == ".mca":
                    result = region.rewrite(
                        path,
                        lambda data: trans.binary(data),
                        dry=dry,
                    )
                    if result["hits"]:
                        report["region"][rel] = result["hits"]
            except Exception as exc:  # 单个文件失败不影响其余文件，但要记下来
                report["errors"].append("%s: %r" % (rel, exc))

    renames = _plan_renames(world, table)
    report["renamed"] = [{"from": a, "to": b} for a, b in renames]
    if not dry:
        for src, dst in renames:
            if os.path.exists(dst):
                report["errors"].append("改名冲突：%s -> %s 已存在" % (src, dst))
                continue
            os.replace(src, dst)

    report["totals"] = {
        "text_files": len(report["text"]), "text_hits": sum(report["text"].values()),
        "nbt_files": len(report["nbt"]), "nbt_hits": sum(report["nbt"].values()),
        "region_files": len(report["region"]), "region_hits": sum(report["region"].values()),
        "renames": len(renames),
    }
    if not dry and report["backup"]:
        manifest = os.path.join(report["backup"], "symbiote-manifest.json")
        try:
            with open(manifest, "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=1)
            report["manifest"] = manifest
        except OSError as exc:
            report["errors"].append("清单写入失败: %r" % exc)
    return report


def _plan_renames(world: str, table) -> list[tuple[str, str]]:
    text_keys = {k.decode(errors="ignore"): v.decode(errors="ignore")
                 for k, v in table.items() if len(k) in (32, 36)}
    out = []
    for dirpath, _dirs, files in os.walk(world):
        for fname in files:
            new_name = fname
            for old, new in text_keys.items():
                if old in new_name:
                    new_name = new_name.replace(old, new)
            if new_name != fname:
                out.append((os.path.join(dirpath, fname), os.path.join(dirpath, new_name)))
    return out


def _atomic_write(path: str, data: bytes) -> None:
    tmp = path + ".symbiote-tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def verify(world: str, mapping, include_regions: bool = True) -> dict:
    olds = [e.old for e in mapping.active()]
    left = scan.leftovers(world, olds, include_regions=include_regions)
    return {"old_uuids": olds, "remaining": left, "ok": not left}


def rollback(world: str, backup_path: str) -> dict:
    if not os.path.isdir(backup_path):
        raise MigrateError("备份目录不存在：%s" % backup_path)
    if is_locked(world):
        raise MigrateError("session.lock 被占用：先停掉服务器/游戏")
    aside = "%s.replaced-%s" % (world.rstrip("\\/"), time.strftime("%Y%m%d-%H%M%S"))
    os.replace(world, aside)
    shutil.copytree(backup_path, world)
    return {"restored": os.path.abspath(world), "aside": aside}
