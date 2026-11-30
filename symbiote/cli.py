"""命令行入口：symbiote inspect / plan / apply / verify / rollback / host。"""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, apply as apply_mod, host, mapping as mapping_mod, scan, uuidutil


def _print_players(info, online=False, resolver=None):
    players = info["players"]
    print("%-38s %-14s %-12s %-5s %s" % ("UUID", "名字", "类型", "来源", "判定"))
    print("-" * 92)
    for uuid in sorted(players):
        p = players[uuid]
        name = p.get("name") or "?"
        verdict = ""
        if name != "?":
            if uuid == uuidutil.offline_uuid(name):
                verdict = "离线 UUID（与名字吻合）"
            elif resolver is not None and resolver.lookup(name, online) == uuid:
                verdict = "正版 UUID（与 API 吻合）"
            elif uuidutil.version(uuid) == 4 and resolver is None:
                verdict = "正版候选（加 --online 核对）"
            else:
                verdict = "与名字不吻合，需人工确认"
        else:
            verdict = "缺名字来源（需 usercache/日志/ftbteams）"
        print("%-38s %-14s %-12s %-5d %s" % (
            uuid, name, uuidutil.kind(uuid), len(p["sources"]), verdict))
    host_uuid = info.get("host")
    print()
    if host_uuid:
        print("⚠ 这是单人存档：level.dat 里存着主机玩家 %s。" % host_uuid)
        print("  单人/局域网进入时，游戏永远加载这份数据，与登录账号的 UUID 无关。")
        print("  要跑专用服务器请执行：symbiote host clear <world>")
    else:
        print("level.dat 里没有 Data.Player：适合专用服务器。")


def cmd_inspect(args):
    info = scan.discover(args.world)
    resolver = uuidutil.MojangResolver() if args.online else None
    if args.logs:
        for uuid, name in scan.logs_names(args.logs).items():
            entry = info["players"].setdefault(uuid, {"name": None, "sources": []})
            if "logs" not in entry["sources"]:
                entry["sources"].append("logs")
            entry["name"] = entry["name"] or name
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=1))
        return 0
    _print_players(info, online=args.online, resolver=resolver)
    return 0


def cmd_roster(args):
    info = scan.discover(args.world)
    if args.logs:
        for uuid, name in scan.logs_names(args.logs).items():
            entry = info["players"].setdefault(uuid, {"name": None, "sources": []})
            entry["name"] = entry["name"] or name
    count = mapping_mod.write_names(args.out, info["players"], header=not args.no_header)
    print("名单已写入：%s（%d 个玩家）" % (args.out, count))
    print("用记事本改第 3 列（新名字），然后：")
    print('  symbiote plan "%s" --names "%s" --out map.csv' % (args.world, args.out))
    return 0


def cmd_plan(args):
    info = scan.discover(args.world)
    resolver = uuidutil.MojangResolver()
    roster = mapping_mod.load_roster(args.roster) if args.roster else {}
    assume = {}
    for item in args.assume or []:
        if "=" not in item:
            print("--assume 需要 名字=UUID 形式：%s" % item, file=sys.stderr)
            return 2
        name, uuid = item.split("=", 1)
        assume[name.strip()] = uuid.strip()
    try:
        if args.names:
            rows = mapping_mod.load_names(args.names)
            result = mapping_mod.build_from_names(rows, default_policy=args.policy,
                                                  resolver=resolver, use_network=args.online)
        else:
            result = mapping_mod.build(info["players"], args.policy, roster=roster,
                                       resolver=resolver, use_network=args.online, assume=assume)
    except (OSError, ValueError) as exc:
        print("名单读取失败：%s" % exc, file=sys.stderr)
        return 2
    if args.out:
        result.to_csv(args.out)
        print("映射表已写入：%s（%d 条）" % (args.out, len(result)))
    for e in result.entries:
        flag = "" if uuidutil.normalize(e.old) != uuidutil.normalize(e.new) else "  [空操作]"
        print("%-38s -> %-38s %-12s %s%s" % (e.old, e.new, e.player, e.note, flag))
    for w in result.warnings:
        print("警告: " + w)
    for p in result.problems:
        print("错误: " + p, file=sys.stderr)
    if result.problems:
        return 2
    return 0


def cmd_apply(args):
    table = mapping_mod.Mapping.from_csv(args.map)
    mapping_mod.validate(table)
    for w in table.warnings:
        print("警告: " + w)
    for p in table.problems:
        print("错误: " + p, file=sys.stderr)
    if table.problems:
        return 2
    try:
        report = apply_mod.apply(args.world, table, backup_dir=args.backup_dir,
                                 dry=args.dry_run)
    except apply_mod.MigrateError as exc:
        print("中止: %s" % exc, file=sys.stderr)
        return 3
    print(json.dumps(report["totals"], ensure_ascii=False, indent=1))
    for err in report["errors"]:
        print("错误: " + err, file=sys.stderr)
    if report.get("manifest"):
        print("备份与清单：%s" % report["manifest"])
    if args.dry_run:
        print("（dry-run，未写入任何文件）")
        return 0
    if report["errors"]:
        return 4
    result = apply_mod.verify(args.world, table, include_regions=not args.no_regions)
    left = {k: v for k, v in result["remaining"].items() if v}
    if left:
        print("验收失败，仍残留旧 UUID：", file=sys.stderr)
        for uuid, refs in left.items():
            print("  %s -> %d 个文件" % (uuid, len(refs)), file=sys.stderr)
        return 5
    print("验收通过：旧 UUID 已全部消失（区域文件%s）" % ("已扫描" if not args.no_regions else "未扫描"))
    return 0


def cmd_verify(args):
    table = mapping_mod.Mapping.from_csv(args.map)
    result = apply_mod.verify(args.world, table, include_regions=not args.no_regions)
    left = {k: v for k, v in result["remaining"].items() if v}
    if left:
        for uuid, refs in left.items():
            print("%s 仍出现在 %d 个文件中" % (uuid, len(refs)))
            for rel, n in list(refs.items())[:10]:
                print("   %s x%d" % (rel, n))
        return 1
    print("通过：映射中的旧 UUID 已不存在")
    return 0


def cmd_rollback(args):
    if not args.yes:
        print("将把 %s 替换为备份 %s，当前目录会改名保留。确认请加 --yes" % (args.world, args.backup))
        return 2
    try:
        info = apply_mod.rollback(args.world, args.backup)
    except apply_mod.MigrateError as exc:
        print("中止: %s" % exc, file=sys.stderr)
        return 3
    print("已恢复：%s" % info["restored"])
    print("原目录保留为：%s" % info["aside"])
    return 0


def cmd_host(args):
    try:
        if args.host_cmd == "show":
            print(json.dumps(host.show(args.world), ensure_ascii=False, indent=1))
            return 0
        if args.host_cmd == "set":
            if not args.player:
                print("需要 --player 名字或UUID", file=sys.stderr)
                return 2
            result = host.set_player(args.world, args.player, backup_dir=args.backup_dir)
            print(json.dumps(result, ensure_ascii=False, indent=1))
            return 0
        if args.host_cmd == "clear":
            result = host.clear_player(args.world, backup_dir=args.backup_dir)
            print(json.dumps(result, ensure_ascii=False, indent=1))
            return 0
        if args.host_cmd == "export":
            result = host.export_player(args.world, force=args.force)
            print(json.dumps(result, ensure_ascii=False, indent=1))
            return 0
    except host.HostError as exc:
        print("中止: %s" % exc, file=sys.stderr)
        return 3
    return 2


def build_parser():
    parser = argparse.ArgumentParser(prog="symbiote", description="Minecraft 存档 UUID 迁移共生体")
    parser.add_argument("--version", action="version", version="symbiote " + __version__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("inspect", help="只读：列出存档里的玩家、名字来源与主机玩家")
    p.add_argument("world")
    p.add_argument("--logs", help="服务器 logs 目录，用于补充 名字<->UUID")
    p.add_argument("--online", action="store_true", help="联网核对 Mojang UUID")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser("roster", help="生成记事本可编辑的玩家名单")
    p.add_argument("world")
    p.add_argument("--out", required=True, help="输出 .txt（UTF-8 BOM，记事本直接打开）")
    p.add_argument("--logs", help="服务器 logs 目录，补充名字")
    p.add_argument("--no-header", action="store_true", help="不写注释头")
    p.set_defaults(func=cmd_roster)

    p = sub.add_parser("plan", help="按策略或名单生成映射表 CSV")
    p.add_argument("world")
    p.add_argument("--policy", choices=["offline", "online", "mixed", "keep"], default="offline")
    p.add_argument("--names", help="记事本名单：旧UUID 旧名字 新名字 模式")
    p.add_argument("--out", help="输出 CSV")
    p.add_argument("--roster", help="名字,premium|offline 或 名字,<uuid>")
    p.add_argument("--assume", action="append", help="名字=UUID，强制指定目标 UUID")
    p.add_argument("--online", action="store_true", help="允许联网查询 Mojang")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("apply", help="执行迁移（自动备份 + 验收）")
    p.add_argument("world")
    p.add_argument("--map", required=True)
    p.add_argument("--backup-dir")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-regions", action="store_true", help="验收时不扫区域文件（快）")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("verify", help="只读：检查旧 UUID 是否还有残留")
    p.add_argument("world")
    p.add_argument("--map", required=True)
    p.add_argument("--no-regions", action="store_true")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("rollback", help="用备份整体回滚")
    p.add_argument("world")
    p.add_argument("--backup", required=True)
    p.add_argument("--yes", action="store_true")
    p.set_defaults(func=cmd_rollback)

    p = sub.add_parser("host", help="单人档主机玩家：show / set / export / clear")
    p.add_argument("world")
    p.add_argument("host_cmd", choices=["show", "set", "export", "clear"])
    p.add_argument("--player", help="玩家名或 UUID（set 用）")
    p.add_argument("--force", action="store_true", help="export 时覆盖已存在的 playerdata")
    p.add_argument("--backup-dir")
    p.set_defaults(func=cmd_host)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
