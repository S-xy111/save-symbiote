# Symbiote · 存档 UUID 迁移共生体

[![CI](https://github.com/S-xy111/save-symbiote/actions/workflows/ci.yml/badge.svg)](https://github.com/S-xy111/save-symbiote/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

迁移 Minecraft 存档时，让"谁是谁"始终对得上：**检查 → 映射 → 执行 → 验收 → 回滚**，每一步可验证、可退回。

这个工具来自一次真实事故：世界从旧主机搬到新主机，UUID 替换看起来成功了，玩家进游戏却发现**背包是别人的**。原因不是替换算法不努力，而是漏掉了四件事：

| 坑 | 现象 | Symbiote 的处理 |
|---|---|---|
| 单人档的主机玩家存在 `level.dat` 里 | 你是 A，进去却是 B 的 150 级存档 | `host show/set/clear` 直接管 `Data.Player` |
| 大多数工具只扫 `dat/mca`，跳过 `.snbt` | FTB 任务、队伍、领地全留在旧 UUID 上 | 文本 / NBT / 区域文件一起处理，`.snbt`、`.cosarmor` 都覆盖 |
| 单向替换"算不出来就静默跳过" | 命令返回成功，实际 0 替换 | 先 `plan` 出完整映射并校验，`apply` 后自动 `verify` |
| 映射写错一行 | 两个人的数据合并成一份 | 旧/新 UUID 双向唯一性强制校验，重复直接拒绝 |

## 安装

纯标准库，Python ≥ 3.9：

```bash
git clone https://github.com/S-xy111/save-symbiote.git
cd save-symbiote
python -m pip install -e .
symbiote --version
```

不安装也能用：在仓库根目录执行 `python -m symbiote`。

## 60 秒上手

```bash
# 1) 看清里面是谁（只读）
symbiote inspect "<世界路径>"

# 2) 生成一份记事本可编辑的名单：一行一个玩家，只改第 3 列“新名字”
symbiote roster "<世界路径>" --out players.txt

# 3) 生成映射（先 --dry-run 看会改哪些文件）
symbiote plan  "<世界路径>" --names players.txt --out map.csv
symbiote apply "<世界路径>" --map map.csv --dry-run

# 4) 正式执行：自动备份 + 替换 + 验收
symbiote apply "<世界路径>" --map map.csv
```

`apply` 结束后会打印备份与清单位置；验收失败会以非 0 退出。

## 命令一览

| 命令 | 作用 |
|---|---|
| `symbiote inspect <world>` | 只读：玩家、名字来源、UUID 类型、主机玩家 |
| `symbiote roster <world> --out players.txt` | 生成记事本名单（UTF-8 BOM + CRLF） |
| `symbiote plan <world> --names players.txt --out map.csv` | 按名单生成映射 |
| `symbiote plan <world> --policy offline\|online\|mixed\|keep` | 按策略批量生成映射 |
| `symbiote apply <world> --map map.csv [--dry-run]` | 备份 → 替换 → 改名 → 清单 → 验收 |
| `symbiote verify <world> --map map.csv` | 只读：检查旧 UUID 是否还有残留 |
| `symbiote rollback <world> --backup <dir> --yes` | 整体回滚（当前目录改名保留） |
| `symbiote host show\|set\|export\|clear <world>` | 单人档主机玩家：查看 / 切换 / 导出到 playerdata / 删除 |

完整参数、场景配方、故障排查见 **[逐步操作手册](docs/GUIDE.md)**。

## 它保证什么

- 只替换映射表里列出的 UUID，不做模糊匹配、不做猜测；
- 替换是**同时**进行的（一次正则扫描），不会 A→B 之后又被 B→C 二次命中；
- 旧 UUID / 新 UUID 双向唯一，重复直接拒绝；
- 区域文件重建后逐区块回读比对，解不开就报错；
- 每个动作都有备份和机器可读清单；
- 重复执行幂等，第二次命中数为 0。

## 它不做什么

- 不连数据库：LuckPerms、经济、领地插件的 SQLite/H2/MySQL 需要按各自文档处理；
- 不判断"谁该是正版"——策略由你给，工具只负责算得准、改得全；
- 不认识模组自定义二进制格式，遇到就跳过并在 `plan` 里提示；
- 不做"反向重跑"式撤销，回滚只认备份。

## 设计要点

- **UUID 只按固定长度替换**：16 字节二进制、36 字符带连字符、32 字符十六进制，三种形态一次覆盖；NBT 里 `UUIDMost/UUIDLeast`、`[I; …]`、`TAG_String` 都能命中。
- **区域文件按区块处理**：只重压缩真正命中的区块，其余保持原字节，重建后逐块校验。
- **`level.dat` 嫁接**：直接把 `playerdata/<uuid>.dat` 的玩家 compound 原样搬进 `Data.Player`，不做 NBT 重序列化，避免丢类型信息。
- **名字来源有优先级**：FTB Teams `player_name` → `usercache.json` → 日志；都没有就报错，不猜。

## 开发

```bash
python -m pip install -e . pytest
python -m pytest -q      # 26 个测试，含合成世界端到端
```

CI 覆盖 Ubuntu 3.10–3.13 与 Windows 3.9–3.13。

## 文档

- [完全新手版](docs/BEGINNER.md) —— 不会命令行也能照着做：帮一个玩家找回背包
- [逐步操作手册](docs/GUIDE.md) —— 从判断形态到回滚，每个场景的命令与验证点
- [仓库与发布](docs/GITHUB.md) —— SSH 443 配置、推送、发版

## 许可

MIT
