# VBE 底层引擎与评测指标审计

审计日期：2026-12-31

> **2026-12-31 source-alignment update (supersedes the "toy model" state below):**
> The six parity drafts from `native-parity-implementation-1331` have been integrated into `vbe/` as `native_layout.py`, `native_resources.py`, and `native_zombie.py`, and `vbe/sim.py` was rewritten to drive them with a tick engine.
> - Initial sun is now `0`; no debug sun by default.
> - Plantern cannot be purchased; it requires a dropped `COIN_USABLE_SEED_PACKET`.
> - Sun/seed coins are clickable, fall, and expire; seed packets can be lost.
> - Cherry Bomb uses the permanent SeedBank card with 5000-tick recharge.
> - Layout uses the native weighted grid + MTRand order.
> - Zombies walk at native `PickRandomSpeed`/`_ground` average speed and eat plants; Jack uses `10 → 110` countdown and 3×3 pot opening; Gargantuar has smash + Imp throw.
> - New tests: `tests/test_native_semantics.py`; bench default `--init-sun 0`; full mode now preserves sun and Cherry cooldown across stages and marks right-censoring.
> - **Still open:** no legal `main.pak`/`properties`, so no native runtime golden trace yet. All results remain `source-aligned-diagnostic` and not leaderboard-eligible. Gate 0/2 remain unpassed; Gate 3 policy legality is now enforced; Gate 4 label is `source-aligned-diagnostic`.


## 0. 审计对象与证据边界

- 当前仓库：`pvz-vbe`，审计提交 `dcbf4c3`（`Add native PvZ-Portable smoke check, VBE parity harness, and test pipeline`）。
- 被审计实现：`vbe/sim.py`、`vbe/solver.py`、`scripts/run_vbe_bench.py`。
- 对照源码：`external/PvZ-Portable`，pin `46d936bb8784b6820c6870bb5066245dcabbc068`。
- 本地原生构建：`build/pvz-portable/pvz-portable`，Mach-O arm64，3,448,432 bytes。
- 运行 `python3 scripts/smoke_check.py` 的结果：`READY_BUILD_ONLY_MISSING_MAIN_PAK`；所有已检查路径均没有合法的 `main.pak` 和 `properties/`。

因此本次审计只能做**本仓代码审计 + 原生源码级核对**，不能做原版运行时逐 tick 对拍。任何“原版等价”“可上榜合法成绩”的结论都必须等 Gate 0–3 通过后再谈。

---

## 1. 结论

**当前底层引擎不是原版游戏，不能产生可上榜的合法成绩。**

`vbe/sim.py` 是一个 T0 事件级近似模型（toy model），不是 PvZ-Portable 的规则移植，也不是原版 VBE 的等价实现。它只保留了部分静态数量（35 个罐子、7×5 区域、植物/僵尸配比、阶段巨人增量等），但在**合法初始状态、阳光、卡片、开罐、僵尸运动、小丑爆炸、巨人攻击、时间轴和 RNG**上均与原版不同。

最直接的硬伤：原版 VBE 初始阳光为 `0`，本仓 `VBEGame` 默认 `sun=150`，`run_vbe_bench.py` 默认 `init_sun=150`，外部评测材料还使用 `10000` 的调试阳光。**仅这一条就已经不是合法初始状态。**

在 Gate 0–4 通过之前，所有分数只能标记为 `toy-diagnostic`，不能进入“原版/合法成绩”榜单。

---

## 2. 静态上对得上的部分（但只证明数量，不证明动态）

| 项目 | 本仓 | 原生源码 |
|---|---|---|
| 罐子总数 | 35 | 6+2+1+2+5+1+1+1 植物 + 1 阳光 + 8/5/1/1 僵尸 = 35，`Challenge.cpp:3724-3742` |
| 可放罐区域 | 5 行 × 列 2..8 | `ScaryPotterDontPlaceInCol(0/1)` 后剩余 35 格，`Challenge.cpp:3727-3728` |
| 植物配比 | 6 Leftpeater / 2 Snowpea / 1 Peashooter / 2 Threepeater / 5 Squash / 1 Potato Mine / 1 Wall-nut / 1 Plantern | 一致，`Challenge.cpp:3729-3736` |
| 阳光罐 | 1 个，`1..3` 个阳光 | `Rand(3)+1`，`Challenge.cpp:3497-3500`、`3737` |
| 绿罐 | 2 个，且都是植物罐 | `ScaryPotterChangePotType(..., 2)`，`Challenge.cpp:3742` |
| 巨人增量 | `clamp(stage // 10, 0, 8)` | `std::clamp(mSurvivalStage / 10, 0, 8)`，`Challenge.cpp:3726` |
| 无割草机 | 未建模割草机 | VBE 只有泥地，不生成割草机，`Board.cpp:1624-1633` |
| Cherry Bomb 价格/冷却常量 | `150` | 定义 `mSeedCost=150, mRefreshTime=5000`，`Plant.cpp:52` |
| Plantern 定义价格 | `25` | 定义 `mSeedCost=25`，`Plant.cpp:75`，但 VBE 不能花阳光购买，见 §3.2 |

这些测试只覆盖静态不变量。`tests/test_vbe_parity.py` 没有验证任何逐 tick 行为，不能作为“原版等价”证据。

---

## 3. 已确证的原版语义偏差

### 3.1 初始阳光错误（P0）

- 本仓：`VBEGame.sun` 默认 `150`（`vbe/sim.py:181-188`），`run_vbe_bench.py --init-sun` 默认 `150`（`scripts/run_vbe_bench.py:66`）。
- 原生：`GAMEMODE_SCARY_POTTER_*` 进入 `Board::InitLevel` 时 `mSunMoney = 0`（`external/PvZ-Portable/src/Lawn/Board.cpp:1365-1369`）。
- 影响：初始可用的 Cherry Bomb 次数、`sun_delta`、清关率、整个策略空间全部偏移。调试用 `10000` 阳光更不属于原版合法状态。

### 3.2 凭空购买 Plantern（P0，非法动作）

- 本仓：`reveal_plantern()` 没有手牌 Plantern 时，只要 `sun >= 25` 就扣 25 并计入 `plantern_spend`（`vbe/sim.py:225-241`）。
- 原生：VBE 的种子银行只有 1 张常驻 Cherry Bomb（`Board.cpp:1516-1520`）；Plantern 只能从植物罐中开出，作为 `COIN_USABLE_SEED_PACKET` 掉落，玩家点击拾取后手动种植，不能从商店/银行购买（`Challenge.cpp:3736`、`3880-3881`；`Coin.cpp:1249-1255`）。
- 影响：`plantern_spend` 在原版合法 VBE 中应恒为 0；本仓策略使用了原版不存在的动作，属于非法策略。

### 3.3 Cherry Bomb 无冷却、自动释放（P0）

- 本仓：`_resolve_lane()` 在 `lane_threat > 0 and sun >= 150` 时自动扣 150 并直接对 3 行造成 1800 伤害（`vbe/sim.py:300-305`），没有 5000 tick 冷却、没有手动放置位置、没有动作时机。
- 原生：Cherry Bomb 定义 `mSeedCost=150, mRefreshTime=5000`（`Plant.cpp:52`）；使用后进入卡片刷新，必须玩家手动选卡并放在格子上，不是按行自动释放。
- 影响：`cherry_spend`、`cleared`、`sun_delta` 全部不是原版语义。

### 3.4 开罐结算被简化成“立即自动到账/自动部署”（P0）

- 本仓：
  - 阳光罐：立即 `self.sun += sun_count * 25`（`vbe/sim.py:253-256`）。
  - 植物罐：种子直接进 `hand_plants`，Leftpeater/Snowpea/Peashooter/Threepeater/Wall-nut 立即自动转成 `lane_defense`（`vbe/sim.py:257-262`）。
  - 僵尸罐：只把 `ZOMBIE_HP` 加到 `lane_threat`（`vbe/sim.py:263-274`）。
- 原生：
  - 阳光罐：在罐子位置生成 `1..3` 枚 `COIN_SUN`，需要玩家点击收集；硬币有消失计时（`Challenge.cpp:3886-3893`；`Coin.cpp:560-590`、`1498-1517`）。
  - 植物罐：生成 `COIN_USABLE_SEED_PACKET`，需要点击拾取、手动放置，且种子包会过期（`Challenge.cpp:3880-3881`；`Coin.cpp:1249-1255`、`1374-1384`、`1507-1509`）。
  - 僵尸罐：在罐子所在格生成对应僵尸，初始位置为罐子像素坐标，然后按真实 tick 行走、吃植物/砸罐（`Challenge.cpp:3883-3885`）。
- 影响：本仓不存在“玩家是否及时点到阳光/种子包”“种子包过期”“手动放置位置”“僵尸从哪一列开始走”等原版核心决策，因此不能用于合法策略评测。

### 3.5 僵尸被压成静态血量，没有运动/攻击/时间轴（P0）

- 本仓：僵尸只贡献 `lane_threat`，`ZOMBIE_HP` 为固定值；没有位置、速度、行内碰撞、啃食、攻击间隔、护甲、减速、巨人砸击/投小鬼、小丑行进。
- 原生：
  - 僵尸初始化在 `780 + Rand(ZOMBIE_START_RANDOM_OFFSET)` 附近并随机速度（`Zombie.cpp:162-166`、`240`）。
  - `PickRandomSpeed()` 对普通/路障/巨人等走默认 `RandRangeFloat(0.23, 0.37)`，小丑为 `0.66..0.68`（`Zombie.cpp:1170-1231`）。
  - 僵尸按 tick 移动、吃植物、触发攻击；VBE 中巨人还会砸罐/扔小鬼（见 §3.7）。
- 影响：`lane_defense` 与 `lane_threat` 是自造的静态战斗抽象，不是原版战斗结果。

### 3.6 小丑爆炸实现错误（P0）

- 本仓：开罐时以 `35%` 概率立即爆炸，并对 3×3 罐子递归连锁（`vbe/sim.py:265-273`）。
- 原生：
  - VBE 中小丑初始化 `mPhaseCounter = 10`（`Zombie.cpp:512-515`）。
  - 更新时先从 `RUNNING` 转 `POPPING` 并把 `mPhaseCounter` 设为 `110`（`Zombie.cpp:2036-2048`）。
  - 计数到 0 后，在自身位置调用 `KillAllZombiesInRadius`、`KillAllPlantsInRadius`，然后才 `ScaryPotterJackExplode(aPosX, aPosY)` 打开 3×3 范围内罐子（`Zombie.cpp:2050-2081`；`Challenge.cpp:3927-3940`）。
- 影响：爆炸时机、是否先移动、影响半径与连锁逻辑都不是 35% 即时概率；`jack_explosions` 无原版含义。

### 3.7 巨人/小鬼状态机完全缺失（P0）

- 本仓：巨人只是 `3000 HP` 的 `lane_threat`，没有投小鬼，没有砸罐/砸植物。
- 原生：
  - 巨人 `mBodyHealth=3000`、`mHasObject=true`（`Zombie.cpp:416-429`）。
  - 血量低于一半且投掷距离满足条件时进入 `PHASE_GARGANTUAR_THROWING`，在动画事件点生成 `ZOMBIE_IMP` 并计算落点/速度（`Zombie.cpp:2156-2216`、`2230-2235`）。
  - 砸击时在 `PHASE_GARGANTUAR_SMASHING` 的定时事件中砸植物，并在 VBE 中打开当前格的罐子（`Zombie.cpp:2085-2153`）。
- 影响：缺少小鬼和砸罐会让“巨人最后处理/卡位/用 Squash 应对”等核心策略结果完全失真。

### 3.8 植物/僵尸数值与战斗抽象不是原版数值（P0）

- 本仓：`ZOMBIE_HP` 只有 4 个值，`PLANT_VALUE` 是作者自定的“有效伤害”（`vbe/sim.py:39-56`），例如 Wall-nut 250、Peashooter 140、Squash 1800。
- 原生：植物有真实血量、攻击间隔、子弹伤害/飞行时间、僵尸护甲/速度/攻击间隔；例如 Plant 定义中 `mLaunchRate` 与 `mRefreshTime` 是独立参数（`Plant.cpp:49-82`），僵尸路障/铁桶是独立护甲（`Zombie.cpp` 初始化逻辑）。
- 影响：`lane_defense` 不是原版可比的战斗模型，不能据此推导真实通关率。

### 3.9 RNG 与布局生成不等价（P0）

- 本仓：用 Python `random.Random`，种子为 `(seed * 1000003 + stage * 9176) & 0xffffffff`，再用 `rng.shuffle` / `rng.sample` / `rng.randint`（`vbe/sim.py:107-152`、`199-202`）。
- 原生：全局 MTRand（`Sexy::Rand()` / `Sexy::SRand()`，`src/SexyAppFramework/Common.cpp:86-103`），罐子通过 `PvzpPickFromWeightedGridArray` 按权重抽样（`Challenge.cpp:3482-3502`、`3535-3550`），阳光数量用 `Rand(3)+1`，绿罐用 `PvzpPickArrayItemFromWeightedArray`。
- 影响：即使固定同一个整数 seed，布局和后续随机事件也不可能与原版一致；“固定 seed 可复现”只是本仓 toy 内部可复现，不是原版可复现。

### 3.10 没有真实时钟/动作合法性状态机（P0）

- 本仓：`steps` 只统计破罐/用 Plantern 次数，没有 tick、没有冷却、没有种子包过期、没有阳光币过期、没有僵尸移动时间。
- 原生：游戏以固定更新节拍推进；卡片刷新、硬币消失、僵尸相位、小丑倒计时、巨人动画事件全部依赖 tick（`Zombie.cpp:2036-2082`、`2156-2216`；`Coin.cpp:560-590`）。
- 影响：`flags_per_sec`、`steps` 无法对应原版操作速度或通关时间，也不能证明策略可执行。

---

## 4. “可上榜合法成绩”的验收门禁

建议把“原版适配”拆成 5 个硬门禁；**任何一门未通过，都不允许把分数写进原版/合法榜**。

### Gate 0：合法资产与版本

- 用户自备合法 PC GOTY `main.pak` 与 `properties/`，记录文件哈希；仓库不分发素材/可执行文件。
- 固定 `PvZ-Portable` commit、构建参数、二进制哈希。
- 当前状态：**未通过**（`smoke_check.py` 报 `READY_BUILD_ONLY_MISSING_MAIN_PAK`）。

### Gate 1：原生初始化等价

- 同一合法 `main.pak` 下，从原版 VBE 第 0 关开始，不注入调试阳光。
- 断言：`mSunMoney == 0`；种子银行只有 1 张活跃 Cherry Bomb；35 个罐子类型/位置/绿罐/阳光数完全一致；RNG 初始状态与调用顺序可记录。
- 当前状态：**未通过**（无运行时；源码审计已发现 `sun=150`、布局 RNG 不等价）。

### Gate 2：逐 tick 状态轨迹对拍

- 相同初始状态、相同 seed、相同合法动作序列下，对每个 tick/事件比较：
  - tick、RNG 调用序列、`mSunMoney`、每张种子包状态/冷却、每枚 coin 的位置/类型/剩余消失时间；
  - 每个罐子的 grid/type/state/内容；
  - 每只僵尸的类型/行/x/y/phase/hp/护甲/速度/倒计时；
  - 每株植物的类型/行/列/hp/攻击计时；
  - 关卡阶段、胜负、结束原因。
- 至少覆盖：阳光罐点击/未点击、植物种子包拾取/过期/手动种植、Cherry 冷却、小丑 10→110→爆炸、巨人砸罐/扔小鬼、Squash/Potato Mine/Plantern、多行同时事件、阶段 0/10/80 边界。
- 当前状态：**未通过**（只有源码级静态测试；无 native trace）。

### Gate 3：策略合法性与可重放

- 动作轨迹必须来自盲观测，不能读取隐藏罐内容；动作只允许原版合法操作（点击、选卡、种植、等待等）。
- 用独立 validator 检查动作合法性；每个成绩保存 `commit + seed + policy hash + action trace + native trace hash`。
- 当前状态：**未通过**（`BlindHeuristicPolicy` 调用了非法 `reveal_plantern` 购买路径）。

### Gate 4：评测与榜单隔离

- 只有通过 Gate 0–3 的 run 才能标记 `native-parity`。
- toy 模型结果必须标记 `toy-diagnostic`，不得与 native 结果混排、不得作为上榜/记录依据。
- 当前状态：**未通过**（`README`/`TESTING`/`vbe/sim.py` 仍以 parity 命名）。

---

## 5. 当前评测指标逐项审查

以下指标来自 `vbe/sim.py:155-174`、`314-339` 与 `scripts/run_vbe_bench.py`。结论：**在 Gate 0–3 通过前，它们都不能作为原版成绩指标；部分字段连 toy 语义都不严谨。**

| 指标 | 当前含义 | 问题 | 建议 |
|---|---|---|---|
| `cleared` | 所有罐子破完且 `lane_threat` 清零 | 依赖自造 `PLANT_VALUE`/`ZOMBIE_HP`、自动部署、无冷却 Cherry、无僵尸运动；不是原版通关 | 改为原生游戏结算事件 `stage_cleared` + 结束原因 |
| `sun_delta` / `sun_dropped` | `sun_end - sun_start`、阳光罐自动到账 | 原版阳光是掉落硬币，需点击且会过期；本仓没有未拾取损失、没有 `9990` 上限、没有收集延迟 | 拆为 `sun_collected` / `sun_spent` / `sun_expired` / `sun_end`，只从原生 coin 事件统计 |
| `plantern_spend` | 买 Plantern 花费 | 原版 VBE 不能买 Plantern；合法值应恒为 0 | 删除该指标；若出现非 0，直接判动作非法 |
| `cherry_spend` | 自动 Cherry 花费 | 无 5000 tick 冷却、无手动放置、无动作时机 | 记录真实 `cherry_uses`（tick、格子、cost、cooldown 状态） |
| `steps` | 破罐/用 Plantern 次数 | 不是游戏 tick，也不是操作数；没有时间 | 用 `tick`、`action_count`、`wall_time` 分开；吞吐量只作工程指标 |
| `jack_explosions` | 35% 概率立即爆炸次数 | 原版是 10→110 计时与位置半径爆炸 | 记录原生 `jack_pop`/`jack_explode` 事件及受影响罐子 |
| `damage_taken_overrun` | 结束时剩余 `lane_threat` 总和 | 不是原版伤害，且由自造战斗抽象产生 | 删除；改为原版失败原因 + 事件日志 |
| `failure_cause` | `lane_{r}_overrun_{hp}hp` | 自造失败原因；原版有真实僵尸进家/吃穿/关卡失败逻辑 | 使用原生失败事件与最后状态快照 |
| `mean_streak` | 若干 seed 的均值 | 默认仅 5 个 seed；100 轮右截断；无置信区间；不是同一初始状态的原版 streak | 全量分布 + 生存分析 + 预先冻结 seed 集 + 置信区间 |
| `flags_per_sec` | 外部评测吞吐 | 只是 toy 事件循环速度，不是游戏性能/策略质量 | 保留为工程吞吐，不进入成绩榜 |

---

## 6. 统计与评测协议问题（即使引擎修好也要改）

1. **样本量与不确定性**：`run_vbe_bench.py` 默认 `seeds=[42,101,202,303,404]`、`max_rounds=100`，没有置信区间。`0/1000` 不等于“零失败”；按 Clopper-Pearson/Wilson，0/1000 的 95% 上界约 0.37%。需要预先定义目标失败率上界和样本量。
2. **seed 划分**：当前 seed 是手选的，不是预注册的 held-out 集。应在调参前冻结 train/validation/test seed 集，所有 Agent 在同一 test seed 集上配对比较；不能看结果后再挑 seed。
3. **右截断**：`max_rounds=100` 时，活到 100 轮是 censored，不是“通关”或“满分”。必须报告 `censored` 标记，使用 Kaplan–Meier/生存曲线或截断均值，而不是把 100 当真实终点。
4. **分阶段隔离评测**：外部看板按 stage 0/10/.../80 每档 1000 个 seed 独立跑，如果每档都重置为调试阳光 10000，则测的是“给定调试银行的条件通过率”，不是连续 streak。原版合法榜必须从 stage 0、sun 0 连续打，携带真实阳光和 Cherry 冷却状态；分档结果只能标注为 `stage-conditioned diagnostic`。
5. **重复 seed**：外部评测材料中 fast-a 与 fast-b 都使用 `40000..42999`，同一 seed 在不同 Agent 上重复是配对比较，但不能当作独立样本累加；汇总样本量要按唯一 seed 去重，并保留配对结构。
6. **多目标与排名规则**：不能只按 `mean_streak` 排名；应先固定主指标（建议：从 stage 0 起的 full-streak 生存分布），再列次指标（条件通关率、真实阳光净收益、Cherry 使用效率、动作合法性拒绝率、失败原因分布）。权重/判定规则要事前写死。
7. **oracle 隔离**：`OracleBaselinePolicy` 可以读全图，只能作为上界/诊断，不能和盲策略同榜，也不能把 oracle 结果写成 Agent 成绩。
8. **运行凭证**：每次成绩至少保存 `commit`、`PvZ-Portable` pin、`main.pak` 哈希、seed、策略哈希、动作 trace、原生 trace 哈希、开始/结束状态哈希。没有这些，无法复核“合法上榜”。

---

## 7. 建议的下一步（按优先级）

1. **P0（阻塞）**：取得合法 `main.pak` + `properties/`，完成 `smoke_check.py --require-pak`；否则任何“原版等价”都只能停留在源码级。
2. **P0**：基于 `PvZ-Portable` 做 headless adapter 或确定性状态 dump，实现 `trace_schema` 与首个分歧比较器；至少先跑通“初始化 + 开一个阳光罐/植物罐/普通僵尸罐 + 小丑 + 巨人”的 golden trace。
3. **P0**：在原生 trace 未通过前，将 `vbe/sim.py` 与看板明确标成 `toy-diagnostic`，禁止把 toy 分数与 native 分数混排。
4. **P1**：按第 5 节重写指标采集：只从原生事件统计 sun/cherry/seed packet/zombie/plant/stage；删除 `plantern_spend`、`damage_taken_overrun` 等自造字段。
5. **P1**：按第 6 节冻结 seed 集与统计协议，再跑基线；先证明动作合法性和可重放，再比较策略强度。

---

## 8. 本次复现命令与观察

```bash
python3 scripts/smoke_check.py
# -> status: READY_BUILD_ONLY_MISSING_MAIN_PAK

python3 -m unittest discover -s tests -v
# -> 4 tests OK（只覆盖 toy 静态数量/确定性/盲观测隔离，不是原版等价测试）

python3 scripts/run_vbe_bench.py --mode sanity --policy blind --dump-board
python3 scripts/run_vbe_bench.py --mode sanity --policy oracle
# -> toy sanity 可运行；结果不得作为原版/上榜成绩
```

原生源码锚点汇总：

- `external/PvZ-Portable/src/Lawn/Board.cpp:1365-1369`：VBE 初始 `mSunMoney=0`
- `external/PvZ-Portable/src/Lawn/Board.cpp:1516-1520`：VBE 种子银行仅 Cherry Bomb
- `external/PvZ-Portable/src/Lawn/Board.cpp:1624-1633`：VBE 无割草机
- `external/PvZ-Portable/src/Lawn/Challenge.cpp:3497-3500`：阳光罐 `Rand(3)+1`
- `external/PvZ-Portable/src/Lawn/Challenge.cpp:3724-3742`：无尽配比/阶段巨人/绿罐
- `external/PvZ-Portable/src/Lawn/Challenge.cpp:3874-3898`：开罐生成种子包/僵尸/阳光币
- `external/PvZ-Portable/src/Lawn/Challenge.cpp:3927-3940`：小丑 3×3 开罐
- `external/PvZ-Portable/src/Lawn/Zombie.cpp:499-519`：小丑 VBE 初始相位 `mPhaseCounter=10`
- `external/PvZ-Portable/src/Lawn/Zombie.cpp:2036-2082`：小丑 10→110→爆炸
- `external/PvZ-Portable/src/Lawn/Zombie.cpp:2085-2235`：巨人砸罐/投小鬼
- `external/PvZ-Portable/src/Lawn/Zombie.cpp:1170-1231`：僵尸速度随机分布
- `external/PvZ-Portable/src/Lawn/Coin.cpp:560-590,1249-1255,1374-1384,1498-1517`：硬币/种子包消失与拾取
- `external/PvZ-Portable/src/Lawn/Plant.cpp:52,75`：Cherry/Plantern 定义价格与冷却
