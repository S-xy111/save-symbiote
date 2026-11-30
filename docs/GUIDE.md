# Symbiote 逐步操作手册

> 面向"把存档从 A 主机搬到 B 主机"的完整流程。每一步都写清楚：**做什么、敲什么、看到什么算对、错了怎么退**。
> 先读第 0 节，它决定了后面所有命令的参数。

---

## 0. 先搞清楚：这个存档是哪种形态

Minecraft 里"你是谁"由三套完全不同的机制决定，搞错这一层，后面 UUID 算得再对也没用。

| 形态 | 玩家数据存在哪 | 谁决定"你是你" |
|---|---|---|
| **单人 / 局域网**（PCL、HMCL 直接开世界） | `level.dat` 的 `Data.Player` | 主机玩家是谁，进去的人就是谁，**与账号 UUID 无关** |
| **专用服务器**（server.jar / Forge 服务端） | `playerdata/<uuid>.dat` | 登录时服务端分配的 UUID |
| **代理 / 正版验证服**（Velocity、BungeeCord、FastLogin、AuthMe） | `playerdata/<uuid>.dat` | 代理或登录插件决定，可能是 Mojang UUID，也可能是 v3 离线 UUID |

三条结论，记住就不会再踩坑：

1. **单人档只有一份玩家数据**。你在单人世界里"换成另一个人的背包"，唯一办法是改 `level.dat`，游戏内做不到。
2. **专用服务器不读 `level.dat:Data.Player`**。把单人档直接丢给服务端，主机玩家会"清空"——数据还在 `level.dat` 里，但没人读它。
3. **离线服里，玩家改名 = 换 UUID = 换人**。`v3("OfflinePlayer:" + 名字)` 对名字大小写敏感，`Samsara` 和 `SamsaRa` 是两个 UUID。

用一条命令判断你手上是哪一种：

```bash
symbiote inspect "<世界路径>"
```

输出末尾出现 `⚠ 这是单人存档：level.dat 里存着主机玩家 …` 就是第 1 种；没有这行就是第 2/3 种。

---

## 1. 准备

### 1.1 安装

需要 Python ≥ 3.9，纯标准库，没有第三方依赖。

```bash
git clone https://github.com/S-xy111/save-symbiote.git
cd save-symbiote
python -m pip install -e .
symbiote --version
```

不想装也可以，把 `python -m symbiote` 当作 `symbiote` 用即可（在仓库根目录执行）。

Windows 上路径带空格或中文，一律用双引号包住：

```powershell
symbiote inspect "D:\mc\幸运方块.3\...\saves\新建文件夹\world"
```

### 1.2 停机

- 单人：完全退出游戏（退到标题界面不算，`level.dat` 还在被写）。
- 服务器：控制台 `stop`，等服务端进程真正退出；确认没有自动重启（面板、计划任务、Docker `restart` 策略）。
- 联机穿透（樱花/frp）：顺手断开，避免迁移过程中有人登录，生成新的 `playerdata`。

工具会自己检查 `session.lock` 能不能被独占。**被占用时 `apply` / `host` 直接中止**，不会硬写。

### 1.3 备份

`apply` 会自己做整体备份，但**第一次操作前建议再手工备一份到另一块盘**：

```powershell
robocopy "D:\srv\world" "E:\backup\world-before" /E /COPY:DAT /R:1 /W:1
```

`apply` 的自动备份落在世界目录旁边：

```
<世界路径>.symbiote-backup-20261130-201500\
    symbiote-backup.json      # 文件清单 + 每个文件的 sha256
    symbiote-manifest.json    # 本次改了什么（映射、命中数）
    ...（世界完整副本）
```

注意：`--backup-dir` 指定的目录**必须不存在**，工具不会往已有目录里覆盖。

---

## 2. 看清现状：`inspect`

```bash
symbiote inspect "<世界路径>"
```

样例：

```
UUID                                   名字             类型           来源    判定
------------------------------------------------------------------------------------------
14b3b591-4643-43a1-8325-80abc45487ee   XiLuo987       online-v4    4       正版候选（加 --online 核对）
8c483fd9-ea46-3ec2-987b-d6e3bc5d1bd4   28540          offline-v3   4       离线 UUID（与名字吻合）
c83dd4cd-2546-348a-a806-c616745eede9   Samsara        offline-v3   4       离线 UUID（与名字吻合）
```

怎么读：

- **名字**：来自 FTB Teams 的 `player_name` → `usercache.json` → 服务器日志（`--logs <logs目录>`）。三者都没有就是 `?`。
- **类型**：只看版本位，v3 像离线、v4 像正版，**不是身份证明**。
- **判定**：把名字按离线规则重算一遍去比对；`--online` 时再查 Mojang。
- **来源**：这个 UUID 在几类文件里出现过（`playerdata`、`advancements`、`stats`、`ftbteams`、`level.dat`）。

只发现**存档里真有数据**的 UUID。实例目录 `usercache.json` 里别的服务器的玩家不会混进来。

常用参数：

| 参数 | 作用 |
|---|---|
| `--logs <目录>` | 从服务端日志补 `UUID of player X is …` |
| `--online` | 联网核对 Mojang（需要能访问 api.mojang.com） |
| `--json` | 机器可读输出，方便自己写脚本 |

---

## 3. 生成映射

映射表就是"旧 UUID → 新 UUID"。有两种生产方式，**推荐第一种**。

### 3.1 记事本名单（推荐）

```bash
symbiote roster "<世界路径>" --out players.txt
```

得到一份 UTF-8 BOM、CRLF 的文本，双击用记事本打开：

```
# 列：旧UUID  旧名字  新名字  模式(offline/online/skip，可留空)
14b3b591-4643-43a1-8325-80abc45487ee	XiLuo987	XiLuo987
5da00c51-c7ed-483b-b997-b8a455eb8cd9	0025md6	0025md6
8c483fd9-ea46-3ec2-987b-d6e3bc5d1bd4	28540	28540
```

**只需要改第 3 列**：

| 第 3 列 | 含义 |
|---|---|
| 留空 | 沿用旧名字 |
| 写成新名字 | 按新名字重算 UUID（离线服改名就是换身份） |
| `<未知>` | 必须填成真实登录名，否则 `plan` 报错 |

第 4 列（模式）可留空，表示用 `--policy` 的默认值；也可以逐行指定：

| 模式 | 效果 |
|---|---|
| `offline` | `v3("OfflinePlayer:" + 名字)` |
| `online` | 查 Mojang（需要 `--online`） |
| `keep` | 保留旧 UUID，不动 |
| `skip` | 这个玩家完全跳过 |

改完保存，生成映射：

```bash
symbiote plan "<世界路径>" --names players.txt --out map.csv
```

### 3.2 策略模式（不写名单，批量算）

```bash
symbiote plan "<世界路径>" --policy offline --out map.csv        # 全员离线
symbiote plan "<世界路径>" --policy online  --out map.csv --online # 全员正版
symbiote plan "<世界路径>" --policy mixed --roster roster.csv --out map.csv --online
```

`roster.csv` 是另一套简写，两列，`名字,premium|offline` 或 `名字,<UUID>`：

```csv
Alice,premium
28540,offline
Bob,5da00c51-c7ed-483b-b997-b8a455eb8cd9
```

### 3.3 `plan` 什么时候会拒绝

以下情况返回码 2，并且不会生成可用映射：

- UUID 格式不是 8-4-4-4-12；
- 同一个旧 UUID 出现两次；
- **两个旧 UUID 指向同一个新 UUID**（会把两个人的背包合并，最危险）；
- 名单里某个 UUID 没有名字，无法算离线 UUID；
- 选 `online` 但查不到正版记录。

输出的 `警告:` 不阻断，但要人看一眼，例如"新旧相同，属于空操作"、"旧 UUID 不在存档里"。

### 3.4 只修一个玩家（服务器已经在跑，只有一个人掉数据）

这是最常见的线上事故：服务器换了登录方式或名字，只有某个玩家的背包空了，其他人正常。**不要重跑整份映射**，只给这一个人写两行 CSV。

**为什么不能用按名字重算的模式**：`--policy offline` / `list-to-offline` 会按名字重新算 UUID。如果这个人本来就是离线 UUID，算出来还是原来那个，等于没改；服务器实际给的是另一个 UUID，问题照旧。

步骤：

1. **停服**，并确认进程退出。
2. **查服务器真实 UUID**（`logs\latest.log`）：

   ```powershell
   Select-String -Path ".\logs\*.log*" -Pattern "UUID of player <名字>"
   ```

   得到 `UUID of player Samsara is 0a1b-....`，记下后面那串。

3. **确认存档里的旧 UUID**：看 `world\playerdata\` 下这个人对应哪个文件。常见两种：
   - `c83dd4cd-2546-348a-a806-c616745eede9.dat`（已经按离线规则迁过一次）；
   - `00000000-0000-3007-998f-fd4dd1c8aad4.dat`（更早的旧版存档）。
4. **把服务器自动生成的空档案挪开**（不挪会"改名冲突"）：

   ```
   playerdata\<新UUID>.dat       -> .dat.empty
   playerdata\<新UUID>.cosarmor  -> .cosarmor.empty
   advancements\<新UUID>.json    -> .json.empty
   stats\<新UUID>.json           -> .json.empty
   ```

5. **写 `map.csv`**（两列，一行）：

   ```csv
   c83dd4cd-2546-348a-a806-c616745eede9,<第2步查到的UUID>
   ```

6. **试跑 → 执行 → 验收**：

   ```bash
   symbiote apply "<世界>" --map map.csv --dry-run
   symbiote apply "<世界>" --map map.csv
   symbiote verify "<世界>" --map map.csv
   ```

7. 起服，让当事人登录，核对背包/等级/进度。

注意：目标 UUID 取决于**当前**服务器配置（`online-mode`、代理、登录插件、皮肤站）。以后这些一变，UUID 就变，数据会再次"消失"，需要按同样方法再迁一次。给完全新手看的版本见 [BEGINNER.md](BEGINNER.md)。

---

## 4. 在副本上试跑

**不要跳过这一步。** 副本要放在独立目录，且不要和原世界同时开服。

```powershell
robocopy "D:\srv\world" "D:\test\world" /E /COPY:DAT
```

### 4.1 先看会改哪些文件（不写盘）

```bash
symbiote apply "D:\test\world" --map map.csv --dry-run
```

输出是一段汇总：

```json
{
 "text_files": 7, "text_hits": 990,
 "nbt_files": 13, "nbt_hits": 21,
 "region_files": 41, "region_hits": 4182,
 "renames": 7
}
```

数字为 0 说明映射没命中——先回去检查旧 UUID 是不是存档里真实的那个。

### 4.2 真正执行

```bash
symbiote apply "D:\test\world" --map map.csv
```

过程：备份 → 检查锁 → 文本/NBT/区域文件替换 → 文件改名 → 写清单 → **自动 `verify`**。

最后一行必须是：

```
验收通过：旧 UUID 已全部消失（区域文件已扫描）
```

出现 `验收失败，仍残留旧 UUID` 时，**不要重跑**，先看是哪个文件、为什么。

### 4.3 进服验证

用副本起一次服务器（改端口、别连生产隧道），让每个玩家登录，核对：

- 背包、末影箱、经验等级；
- 进度/成就；
- FTB 任务进度、FTB Chunks 领地；
- 有没有"新玩家出生在出生点、背包为空"的迹象（说明 UUID 没对上）。

没有条件起服时，至少用 `host show` / 手工读 NBT 核对等级和背包格数。

---

## 5. 正式执行

前置条件全部满足才继续：

- [ ] 副本验证通过；
- [ ] 原存档已备份（另一块盘）；
- [ ] 服务端/游戏**完全退出**；
- [ ] 穿透断开；
- [ ] `map.csv` 与副本测试时完全一致（没再改过）。

```bash
symbiote apply "<世界路径>" --map map.csv
```

`apply` 结束后会打印备份与清单路径，例如：

```
备份与清单：<世界路径>.symbiote-backup-20261130-201500\symbiote-manifest.json
```

清单里记录了：映射表、每个文件改了多少处、备份的 sha256。留着，出问题时它就是证据。

---

## 6. 收尾：按部署形态决定

### 6.1 继续单人或局域网

```bash
symbiote host show   "<世界路径>"                    # 看现在主机是谁
symbiote host set    "<世界路径>" --player 0025md6   # 换人（名字或 UUID）
symbiote host export "<世界路径>"                    # 把主机数据导出成 playerdata
symbiote host clear  "<世界路径>"                    # 删掉 Data.Player
```

`set` 会把对应 `playerdata/<uuid>.dat` 的玩家数据**原样**嫁接到 `level.dat`，只动这一段字节，种子、时间、世界设置都不碰。每次都会先备份 `level.dat` 为 `level.dat.host-<时间戳>.bak`。

`export` 是反方向：把 `Data.Player` 写成 `playerdata/<uuid>.dat`。单人档转服务器时，主机玩家的数据经常只存在于 `level.dat`，不导出就会"清空"。

### 6.2 跑专用服务器

```bash
symbiote host show   "<世界路径>"     # 确认主机 UUID，并看 playerdata 里有没有它
symbiote host export "<世界路径>"     # 只在 level.dat 里时，先导出成 playerdata
symbiote host clear  "<世界路径>"     # 再删掉 Data.Player
```

服务端本来就不读 `Data.Player`，删掉可以避免以后误开单人档时"又变成别人"。

### 6.3 正版 + 离线混服

每个玩家的目标 UUID 不同，只能用名单逐个指定：

```bash
symbiote roster "<世界路径>" --out players.txt
# 记事本里给每个人填模式：正版写 online，离线写 offline
symbiote plan "<世界路径>" --names players.txt --online --out map.csv
```

注意：混服能不能成立取决于服务端插件（FastLogin 等），工具只保证"数据跟着 UUID 走"，不保证"服务端会给这个 UUID"。

---

## 7. 常见场景配方

### A. 单人档换主机玩家

```bash
symbiote host show "D:\...\world"
symbiote host set  "D:\...\world" --player DuliuSama
```

进游戏立刻生效：等级、背包、位置都变成 DuliuSama 的。原玩家数据仍在 `playerdata/`，随时 `set` 切回。

### B. 单人档搬去专用服务器

1. `symbiote host clear`（删 `Data.Player`）；
2. `symbiote roster` + 记事本确认名字；
3. `plan --names` → `apply`；
4. 起服，逐个玩家登录核对。

主机玩家要注意：单人档里他的数据常常只在 `level.dat`，`playerdata/` 里没有。`host show` 会把现有 `playerdata` 列出来，如果里面没有主机 UUID：

```bash
symbiote host export "<世界路径>"
```

这会把 `Data.Player` 导出成 `playerdata/<uuid>.dat`（已存在需加 `--force`，覆盖前会先备份）。导出之后再 `host clear`，服务端才读得到主机玩家的背包。

### C. 离线服玩家改名

```bash
symbiote roster "<世界路径>" --out players.txt
# 把该玩家的“新名字”改成新 ID，模式写 offline
symbiote plan "<世界路径>" --names players.txt --out map.csv
symbiote apply "<世界路径>" --map map.csv
```

改名后旧 UUID 的全部数据（背包、任务、领地）迁到新名字的 UUID。

### D. 正版玩家搬到离线服

全部玩家都要从 Mojang UUID 迁到 v3：

```bash
symbiote plan "<世界路径>" --policy offline --out map.csv
symbiote apply "<世界路径>" --map map.csv
```

前提：离线服登录名与名单里的名字**完全一致**（大小写敏感）。

### E. 回滚

```bash
symbiote rollback "<世界路径>" --backup "<世界路径>.symbiote-backup-20261130-201500" --yes
```

当前目录会改名成 `<世界路径>.replaced-<时间戳>` 保留，备份拷回原位。**不要用"反向再跑一次"来撤销**——替换不可逆，反向映射还原不了被误改的内容。

---

## 8. 验证清单

| # | 检查项 | 通过标准 |
|---|---|---|
| 1 | `symbiote verify` | 输出"通过：映射中的旧 UUID 已不存在" |
| 2 | 玩家能进服 | 无 `Failed to load player data`、无 UUID 冲突报错 |
| 3 | 背包 | 主背包/盔甲/副手/末影箱与迁移前一致 |
| 4 | 经验 | 等级、经验条、总经验正确 |
| 5 | 进度 | 已完成成就仍在 |
| 6 | 统计 | 挖掘/击杀计数与历史一致 |
| 7 | FTB 任务 / 领地 | 任务进度、区块认领仍在本人名下 |
| 8 | 权限 | `ops.json`、白名单按新 UUID 生效 |
| 9 | 无重置迹象 | `playerdata` 里没有多出来的空档案 |
| 10 | 抽查 | 随机 1 正版 + 1 离线，确认没有"两人共用一份数据" |

---

## 9. 故障排查

| 症状 | 最可能的原因 | 处理 |
|---|---|---|
| 进单人档却是别人的背包 | 单人档读 `level.dat:Data.Player` | `symbiote host set --player <你>` |
| 进服务器背包全空、出生在出生点 | 服务端给的 UUID 与 `playerdata` 文件名不一致 | `inspect` 看该名字的 UUID，重做映射；确认 `online-mode` 与插件配置 |
| `apply` 报 `session.lock 被占用` | 游戏/服务端没关干净 | 完全退出，确认无 `java` 进程 |
| `verify` 报残留 | 该 UUID 出现在工具没覆盖的地方（如模组数据库） | 看残留文件路径，按插件文档单独处理 |
| `plan` 报"两个旧 UUID 指向同一个新 UUID" | 名单里两个人填了同一个名字 | 改名去重；这是保护，不是 bug |
| `plan` 报"没有名字" | `usercache`/FTB Teams/日志都没有该玩家 | 记事本里把 `<未知>` 填成真实登录名 |
| 迁移后 FTB 任务全没了 | 任务进度在 `.snbt`，旧工具不扫 | Symbiote 会处理；若手工迁移过则检查 `ftbquests/<uuid>.snbt` |
| 正版玩家在离线服变成新号 | 离线服给的是 v3 UUID，存档里却是 Mojang UUID | 按场景 D 全量迁到 v3 |
| 改完名字后 UUID 变了，数据没跟过去 | 离线 UUID 由名字决定 | 用名单把"新名字"写上，重新 `apply` |

---

## 10. 退出码与文件位置

| 退出码 | 含义 |
|---|---|
| 0 | 成功 |
| 1 | `verify` 发现残留 |
| 2 | 映射/参数问题（重复、格式、缺名字） |
| 3 | 预检中止（`session.lock` 被占用、备份目录已存在等） |
| 4 | 有文件处理失败（其余文件仍已处理，看 `错误:`） |
| 5 | `apply` 后自动验收发现残留 |

| 文件 | 位置 |
|---|---|
| 映射 CSV | `--out` 指定 |
| 记事本名单 | `--out` 指定（UTF-8 BOM + CRLF） |
| 自动备份 | `<世界路径>.symbiote-backup-<时间戳>\` |
| 迁移清单 | 备份目录下 `symbiote-manifest.json` |
| 备份哈希 | 备份目录下 `symbiote-backup.json` |
| `level.dat` 单次备份 | `level.dat.host-<时间戳>.bak`（默认在世界目录，或 `--backup-dir`） |

---

## 11. 文件与归档约定

迁移做多了，最大的问题不是技术，而是**同一个存档散成五份，不知道哪份能玩**。下面这套约定配合工具使用：

```
D:\mc\<启动器实例>\.minecraft\versions\<版本>\saves\<世界名>\   ← 唯一“能玩”的存档
D:\MC-Archive\
    backups\<日期>_<原因>\        ← 完整世界备份，一份一个目录
    exports\                      ← 分发包 / 存档压缩包
    packs\                        ← 整合包目录
    level-dat-backups\            ← 历次 level.dat 小备份
    logs\                         ← 迁移日志
    notes\                        ← 映射表、名单
    README.txt                    ← 写清楚每份是什么
```

规则：

1. **能玩的只有一处**（启动器的 `saves`），其余全部进归档区。不要在桌面、下载目录、网盘同步目录里留副本。
2. **备份目录名写清"日期_原因"**，例如 `2026-11-30_before-remap`、`2026-12-05_before-online-mode`。只写 `backup1` 这种名字，一个月后没人知道是哪一步的。
3. **保留最近 3 份完整备份**，更早的删掉或挪到移动硬盘；`level.dat` 小备份很小，可以长期留。
4. **每次迁移后在 `notes\` 留一份当时的 `map.csv`**，并在 `README.txt` 里追加一行：日期、改了什么、映射文件路径。
5. **不要在同步盘里开服**（OneDrive、坚果云、网盘自动同步）。迁移中它一边同步一边写，文件会处于中间状态，`session.lock` 也挡不住。

备份命令（同盘秒完成，跨盘按大小算时间，先确认目标路径）：

```powershell
$src  = "D:\mc\...\saves\新的世界"
$dest = "D:\MC-Archive\backups\2026-12-05_before-online-mode"
robocopy $src $dest /E /COPY:DAT /R:1 /W:1 /NP
if ($LASTEXITCODE -ge 8) { throw "备份失败：$LASTEXITCODE" }
(Get-ChildItem $src  -Recurse -File).Count
(Get-ChildItem $dest -Recurse -File).Count
```

两边文件数一致、`level.dat` 的 `Get-FileHash` 一致，才算备份成功。

---

## 12. 一页速查

| 我要做什么 | 命令 |
|---|---|
| 看存档里有谁、主机是谁 | `symbiote inspect "<世界>"` |
| 生成记事本名单 | `symbiote roster "<世界>" --out players.txt` |
| 按名单出映射 | `symbiote plan "<世界>" --names players.txt --out map.csv` |
| 全员离线/正版 | `symbiote plan "<世界>" --policy offline\|online --out map.csv` |
| 只看会改什么 | `symbiote apply "<世界>" --map map.csv --dry-run` |
| 执行迁移 | `symbiote apply "<世界>" --map map.csv` |
| 查残留 | `symbiote verify "<世界>" --map map.csv` |
| 回滚 | `symbiote rollback "<世界>" --backup "<备份目录>" --yes` |
| 单人档换主机 | `symbiote host set "<世界>" --player <名字或UUID>` |
| 主机数据导出给服务器 | `symbiote host export "<世界>"` |
| 单人档转服务器 | `symbiote host export` → `host clear` |

---

## 附录：文件格式

### `map.csv`

```csv
old_uuid,new_uuid,player,note
14b3b591-4643-43a1-8325-80abc45487ee,c7b4fb74-4690-3540-bcc9-c134f207b847,XiLuo987,offline
```

表头可省略；`player`、`note` 两列只用于人看。

### `players.txt`

```
# 注释行以 # 开头
旧UUID	旧名字	新名字	模式
```

四列用制表符或空格分隔，第 3、4 列可留空。

### `roster.csv`

```csv
名字,premium|offline|<UUID>
Alice,premium
28540,offline
Bob,5da00c51-c7ed-483b-b997-b8a455eb8cd9
```

### `symbiote-manifest.json`（节选）

```json
{
 "world": "D:\\srv\\world",
 "mapping": [{"old": "...", "new": "...", "player": "Samsara"}],
 "text": {"ftbquests/xxx.snbt": 21},
 "nbt": {"level.dat": 1, "playerdata/xxx.dat": 1},
 "region": {"entities/r.-1.-4.mca": 43},
 "renamed": [{"from": "playerdata/old.dat", "to": "playerdata/new.dat"}],
 "totals": {"text_files": 7, "text_hits": 990, "nbt_files": 13, "nbt_hits": 21,
            "region_files": 41, "region_hits": 4182, "renames": 7}
}
```
