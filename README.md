# Symbiote · 存档 UUID 迁移共生体

> 迁移 Minecraft 存档时，"谁是谁"必须像共生体一样绑死：检查 → 映射 → 执行 → 验收 → 回滚，每一步都能验证、都能退回去。

这个工具是被一次真实的迁移事故逼出来的：世界从旧主机搬到新主机，UUID 映射看起来"成功"了，但玩家一进游戏发现**背包是别人的**。原因不是替换算法不努力，而是漏掉了四件事：

| 坑 | 现象 | Symbiote 的处理 |
|---|---|---|
| 单人档的主机玩家存在 `level.dat` 里 | 你是 A，进去却是 B 的 150 级存档 | `host show/set/clear` 直接管 `Data.Player` |
| 工具只扫 `dat/mca`，跳过 `.snbt` | FTB 任务、FTB 队伍、领地全部留在旧 UUID 上 | 文本/NBT/区域三类一起处理，`.snbt`、`.cosarmor` 都覆盖 |
| 单向替换模式"算不出来就静默跳过" | 命令返回成功，实际 0 替换 | 先 `plan` 出完整映射并校验，`verify` 复查残留 |
| 映射写错一行 | 两个人的数据合并成一份 | 旧/新 UUID 双向唯一性强制校验，重复直接拒绝 |

## 安装

纯标准库，Python ≥ 3.9：

```bash
git clone https://github.com/<you>/save-symbiote.git
cd save-symbiote
python -m pip install -e .
symbiote --version
```

不装也能直接跑：`python -m symbiote ...`。

## 快速开始

### 1. 先看清楚里面是谁（只读）

```bash
symbiote inspect /path/to/world
```

输出每个 UUID、玩家名、名字来源、类型判定，以及一句关键提示：

```
⚠ 这是单人存档：level.dat 里存着主机玩家 5da00c51-…
  单人/局域网进入时，游戏永远加载这份数据，与登录账号的 UUID 无关。
```

名字来源依次取：FTB Teams 的 `player_name` → 服务器 `usercache.json` → 服务器 `logs`（`--logs` 指定）。三者都没有的 UUID 会被标成"缺名字来源"，`plan` 时直接报错，不会瞎猜。

### 2. 生成映射（不碰存档）

**最省事的方式：记事本改名字。** 先让工具生成一份名单：

```bash
symbiote roster /path/to/world --out players.txt
```

`players.txt` 是 UTF-8 BOM + CRLF，双击就能用记事本打开，长这样：

```
# 列：旧UUID  旧名字  新名字  模式(offline/online/skip，可留空)
14b3b591-4643-43a1-8325-80abc45487ee	XiLuo987	XiLuo987
5da00c51-c7ed-483b-b997-b8a455eb8cd9	0025md6	0025md6
8c483fd9-ea46-3ec2-987b-d6e3bc5d1bd4	28540	28540
```

你只需要改**第 3 列**：

- 留空 = 沿用旧名字；
- 改成新名字 = 按新名字重新算 UUID（离线服改名就是换 UUID，这正是 `offline-rename` 场景）；
- 第 4 列写 `skip` = 这个玩家不动；写 `online` = 按正版查；写 `keep` = 保留旧 UUID；
- `<未知>` 表示找不到名字，必须填成真实登录名，否则 `plan` 会报错。

改完保存，直接生成映射：

```bash
symbiote plan /path/to/world --names players.txt --out map.csv
```

也可以不用名单，直接按策略批量算：

```bash
# 新服是纯离线：所有玩家 -> v3("OfflinePlayer:" + 名字)
symbiote plan /path/to/world --policy offline --out map.csv

# 新服是正版服：所有玩家 -> Mojang UUID
symbiote plan /path/to/world --policy online --out map.csv --online

# 正版+离线混合：名单里标注谁有正版
symbiote plan /path/to/world --policy mixed --roster roster.csv --out map.csv --online

# 名单格式（名字,premium|offline 或 名字,<uuid>）
# Alice,premium
# 28540,offline
# Bob,5da00c51-c7ed-483b-b997-b8a455eb8cd9
```

`plan` 会把校验结果直接打出来：格式、版本位、新旧重复、旧 UUID 是否真的存在于存档。有 `错误:` 就返回非 0，`警告:` 不阻断但要人看一眼。

### 3. 执行（自动备份 + 自动验收）

```bash
symbiote apply /path/to/world --map map.csv --dry-run   # 先看会改哪些文件
symbiote apply /path/to/world --map map.csv
```

执行前会检查 `session.lock` 能否被独占——**服务器/游戏还开着就直接中止**。然后：

1. 整体复制一份备份到 `<world>.symbiote-backup-<时间戳>`（含 sha256 清单）；
2. 文本、NBT、区域文件逐个替换，区域文件是区块级解压→替换→重压缩→重建表头→回读校验；
3. 文件名里的 UUID 一起改名；
4. 写入 `symbiote-manifest.json`（映射、每个文件命中数、备份哈希）；
5. 自动跑一次 `verify`，有残留就返回非 0。

重复执行是幂等的：第二次跑命中数为 0。

### 4. 复查与回滚

```bash
symbiote verify /path/to/world --map map.csv
symbiote rollback /path/to/world --backup /path/to/world.symbiote-backup-20261130-193000 --yes
```

回滚会把当前目录改名成 `*.replaced-<时间戳>` 保留着，再把备份拷回来——不是"反向再跑一次"，因为启发式/批量替换本身不可逆。

### 5. 单人档主机玩家

```bash
symbiote host show  /path/to/world
symbiote host set   /path/to/world --player 0025md6     # 名字或 UUID
symbiote host clear /path/to/world                     # 准备跑专用服务器
```

`set` 会把 `playerdata/<uuid>.dat` 的玩家 compound **原样**嫁接到 `level.dat`，只动这一段字节，种子、时间、世界设置都不碰；`clear` 则是删掉 `Data.Player`，专用服务器本来就不读它。

## 它保证什么、不保证什么

保证：

- 只替换映射表里列出的旧 UUID，不做模糊匹配、不做"猜"；
- 替换是**同时**进行的（正则一次扫描），不会出现 A→B 之后又被 B→C 二次命中；
- 旧 UUID / 新 UUID 双向唯一，重复直接拒绝；
- 区域文件重建后逐区块回读比对，解不开就报错；
- 每一步都有备份和机器可读清单。

不保证（必须另行处理）：

- **SQLite / H2 / MySQL 里的玩家数据**（LuckPerms、经济、领地插件）——工具不连数据库；
- **JSON 文本里的 UUID 选择器**（数据包、命令方块）——它们在文本里会被替换，但语义是否正确要看具体用法；
- **模组自定义二进制格式**——不认识就不动，`plan` 会提示哪些 UUID 没找到引用；
- **正版/离线判定本身**——`plan` 只按你给的策略算，策略错了它不会替你纠正。

## 与 uuid-remapper 的关系

`uuid-remapper` 是启发式查找替换，靠扩展名列表和 NBT 模式匹配；本工具走同一条路，但多做了三件事：**先出完整映射并校验**、**覆盖 `.snbt`/`.cosarmor` 与区域文件**、**把单人档主机玩家当成一等公民**。两者可以配合：uuid-remapper 处理标准文件，Symbiote 负责计划、验收，以及 `level.dat` 那一份。

## 开发

```bash
python -m pytest -q          # 22 个测试，含合成世界端到端
```

测试自己构造 `level.dat`、`playerdata`、`.snbt`、`.mca`（含 0 字节占位区域），覆盖：离线 UUID 向量、NBT 嫁接、区块重建、重复映射拒绝、幂等、回滚、锁检测。

CI 在 `.github/workflows/ci.yml`：Ubuntu + Windows × Python 3.9–3.13。

## 许可

MIT
