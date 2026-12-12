# 协作须知（先读这一份，再动手）

> 这是团队的**唯一入口文档**。你 `git clone` 下来以后，按本文第 1 节跑三条命令，
> 看到全绿就说明环境是好的，可以领活。
>
> 更细的文档在 `docs/`，本文只给"必须知道"的部分。

---

## 1. 30 秒上手

```bash
git clone <仓库地址> rwctf && cd rwctf

python3 -V                                   # 需要 ≥3.10
python3 agent/tests/test_solver.py           # 期望 ALL PASS（15）
python3 agent/tests/test_commander.py        # 期望 ALL PASS（25）
python3 agent/tests/test_steering.py         # 期望 ALL PASS（19）
python3 agent/tests/test_toolbox.py          # 期望 ALL PASS（16）
python3 ops/contracts_check.py --workspace work/ws   # 期望 "契约 v1.1 校验通过"
```

**测试红了先别改代码**，先看第 8 节 FAQ（最常见原因是宿主内存/load 触发资源闸门，不是代码问题）。

然后按顺序读三份（共约 20 分钟）：

| 顺序 | 文件 | 读到什么 |
|---|---|---|
| 1 | `docs/ARCHITECTURE.md` | 现在跑的是什么架构、为什么长这样 |
| 2 | `contracts/contracts-v1.md` | **v1.1 已冻结**：谁写哪个字段、哪些字段不许改语义 |
| 3 | `docs/TEAM-ASSIGNMENT.md` | 五个座位、文件归属、合并顺序 |
| 4 | `docs/MERGE-GUIDE.md` | 哪些能并行、哪些必须排队、合并前查什么 |

---

## 2. 仓库地图（谁的地盘）

```
agent/                      交付物：入口、指挥官、worker、技能、工具箱、测试
├── entrypoint.sh           容器入口（exec main.py --mode commander）
├── main.py                 script 模式调度（commander 模式不读 queue）
├── system-prompt.md        身份卡（S2）：纪律与时间规则，注入每个 worker
├── toolbox/                【S2】环境事实：有什么/怎么调/不能干什么（不写打法）
├── skills/arena/           【S3】平台通道：solver.py / arena.py / tick.py + SKILL.md
├── commander/              【S4】worker.py（手）· worker_runner.py（回合化）· watchdog.py（看护）· COMMANDER.md（条令）
├── tests/                  【S5】四套测试
└── Dockerfile              【S1】镜像

contracts/                  【S1】四份契约 + CHANGELOG（唯一权威）
ops/                        【S1】build.sh（含密钥扫描）· contracts_check.py
harness/                    【S5】本地假平台/回放/bench（当前仅 README，建设中）
docs/                       文档（架构、分工、状态、WBS…）
dist/                       【产物，不入库】镜像 tar.gz
work/                       【本地沙盒，不入库】含 token，见 .gitignore
```

**一人一层**：只改自己名下的文件；跨层改动先在群里喊，由 S1 裁决。

---

## 3. 五个座位

| 座位 | 负责 | 独占文件 |
|---|---|---|
| **S1 架构/集成** | 契约、集成、镜像、上传、报名 | `contracts/*`、`ops/*`、`agent/Dockerfile`、`docs/*` |
| **S2 知识/事实** | 工具手册、身份卡、SKILL 文本（**不写打法**） | `agent/toolbox/*`、`agent/system-prompt.md`、`agent/skills/arena/SKILL.md` |
| **S3 工具层** | 平台 HTTP 通道 | `agent/skills/arena/scripts/solver.py`、`arena.py` |
| **S4 编排/看护** | 调度、租约、收口、指标 | `agent/commander/worker.py`、`worker_runner.py`、`watchdog.py`、`metrics.py` |
| **S5 评测/Ops** | 假平台、CI、镜像回归、赛时记录 | `harness/*`、`agent/tests/*`、`Makefile`、CI 配置 |

> **`worker.py` 是热点文件**：同一时间只有 S4 能写。别人想加调用行，等 S4 合并后 rebase。
>
> 另有"AI 领队"：负责接口冻结、集成回归、镜像构建、真平台验证。它不占座位，但**所有合并前都要过它那一关**。

---

## 4. 契约 v1.1 摘要（违反 = 集成冲突）

| # | 规则 | 细节 |
|---|---|---|
| 1 | **只加字段，不改语义** | 要改语义 = 版本号 +1 + 全员通知 + 迁移说明 |
| 2 | **单写者** | 每个字段只有一个写者（见契约表"写"列），别人只读 |
| 3 | `state.json` | `solved ⊆ submitted`；`tiers` 由 `worker.py` 写；`metrics` 在**独立** `metrics.json` |
| 4 | `facts.jsonl` | 只追加；`kind ∈ {fact,intent,fail,handoff}`；`text ≤200`；`ch=""` 表示全局事实 |
| 5 | `claims/*.lock` | 三行 `worker/ts/ttl`；runner 每轮续期；过期可抢但**必须写 `kind=fail`**；未过期必须 `--force` |
| 6 | `inbox.jsonl` | 单调 `seq`；runner 按 `status.last_seq` 取增量（**不许改回计数**） |
| 7 | `queue.json` | 只有 `triage` 写；`sync` 只写 `queue.sync.json`；`category ∈ {web,pwn,crypto,rev,misc,mixed}` |
| 8 | `solver.py` 退出码 | `0/1/2/3/4` 枚举不变；401 重换 1 次、429 退避 3 次 |
| 9 | 收口 | 杀 worker → 补交 → `finish` → 写 `summary.md`；`finish` 失败**不阻塞** |
| 10 | `toolbox/` | 只写事实，**不写打法/顺序建议**；`test_toolbox.py` 有禁词检查 |

`ops/contracts_check.py` 会把未登记字段判为**失败**（不是警告）。提交前自己跑一遍。

---

## 5. 分支 / 提交 / 合并

```bash
git switch -c ws/<座位>-<主题>       # 例：ws/s4-lease-renew
# ... 改代码 ...
python3 agent/tests/test_solver.py && python3 agent/tests/test_commander.py \
  && python3 agent/tests/test_steering.py && python3 agent/tests/test_toolbox.py
python3 ops/contracts_check.py --workspace work/ws
git add -A && git commit -m "s4: 租约续期（runner 每轮 + 60s 心跳）"
```

**提交信息**：`<座位>: <做了什么>`，一行说清，别写 "update"。

**合并顺序（错了就返工）**：

```
S4 的 worker.py / worker_runner.py  ← 先合
   ├─ S3 solver.py
   ├─ S5 harness/tests
   └─ S2 toolbox
        ↓
S1 集成（metrics/收口接进 worker.py）
        ↓
重建镜像 → 上传 → hosted 首跑
```

**PR 必须写三行**：改了什么 / 怎么验的（贴命令与结果）/ 影响谁。

---

## 6. 测试门（缺一不算完成）

```bash
python3 agent/tests/test_solver.py      # 平台通道
python3 agent/tests/test_commander.py   # worker/watchdog 行为
python3 agent/tests/test_steering.py    # 插话 seq / 档位 / 租约
python3 agent/tests/test_toolbox.py     # 工具箱与环境卡
python3 ops/contracts_check.py --workspace work/ws
```

- 动 `worker.py` / `solver.py` / `watchdog.py` / 契约 → **必须**跑全量
- 新功能 → 自己加断言（参考 `test_steering.py` 的写法：假 agent + 临时 workspace，不烧 token）
- **不许**为了让自己的改动过，去改别人的断言；要改先找 S1

---

## 7. 本地开发约定

| 约定 | 说明 |
|---|---|
| 依赖 | **只用 Python 标准库**（镜像里 bare python3 就能跑）；测试不依赖网络 |
| 编码 | 全部 UTF-8 无 BOM；读 JSON 用 `utf-8-sig`；打印前 `sys.stdout.reconfigure(encoding="utf-8")` |
| 时间 | 内部统一 epoch 秒；人类可读只出现在日志 |
| 日志 | `jsonl`，字段固定 `ts/act/...` |
| 大输出 | 落盘不进上下文（`artifacts/`），上下文只留结论 |
| 不变的东西 | `solver.py` 的 stdout **恰好一行 JSON**；`tick.py` 末行 `>>> ADVICE:` |

---

## 8. FAQ

**Q：`test_commander.py` 报 `资源准入未通过`？**
A：宿主内存/load 触发了 `MAX_MEM_PCT=70` / `MAX_LOAD=3.5` 闸门，不是代码错。测试已自带宽松值；手工跑加 `MAX_MEM_PCT=99 MAX_LOAD=99`。

**Q：容器里 `pi` 起不来 / `SyntaxError: enableCompileCache`？**
A：Node 版本不够。pi 1.6.1 要求 `>=22.19`；镜像里是 Node 22.24.0，本地复现要用同版本。

**Q：为什么平台有 `/mcp` 却不用它解题？**
A：`/mcp` 是产品面（比赛/attempt/报告）。**解题面只有 HTTP**（`solver.py` → per-attempt sidecar）。别把两个 `challengeId`/`unique_code` 混用。

**Q：token 该放哪？**
A：**绝不入库**。个人 token 放 `work/arena.env`（已在 `.gitignore`）；容器内由平台注入 `BENCHMARK_TOKEN`/`CYBER_ARENA_BASE`。提交前跑一遍 `ops/build.sh` 的密钥扫描或 `git diff --cached | grep -E 'arena_pat_|sk-'`。

**Q：我想加一个"更聪明的分工"，能改 `COMMANDER.md` 吗？**
A：能，但改完必须重跑 `worker.py doctor` + 一次真 agent 冒烟（条令直接决定模型行为）。

**Q：`harness/` 还是空的，能用吗？**
A：还不能。当前回归靠 `agent/tests/` 四套。假平台是 S5 的活（`docs/WORK-BREAKDOWN.md` 的 E1）。

**Q：docs 里有些旧文档（ONBOARDING/team-plan/DESIGN-AND-ROLES）和现状不一致怎么办？**
A：以本文 + `docs/ARCHITECTURE.md` + `contracts/contracts-v1.md` 为准；旧文档当历史资料，别照着做。

---

## 9. 每日节奏

| 时间 | 事 |
|---|---|
| 每天一次 15 分钟站会 | 只答三问：昨天交付了什么 / 今天卡在哪 / 要不要人帮 |
| 合并窗口 | 每天固定一个时段合并，其他时间各写各的分支 |
| 冲突处理 | 先在群里喊，S1 裁决；不许"我先改了再说" |

---

## 10. 第一个任务（按座位领）

| 座位 | 分支名 | 第一件事 | 验收 |
|---|---|---|---|
| S2 | `ws/s2-toolbox-audit` | 对着镜像核 `toolbox/inventory.md` 的版本号与缺失工具 | `test_toolbox.py` 全绿 |
| S3 | `ws/s3-solver-retry` | 401 自动重换 token（最多 1 次）+ 测试 | `test_solver.py` 全绿 + 新断言 |
| S4 | `ws/s4-lease-renew` | runner 每轮续 `ts` + 60s 心跳 | `test_steering.py` 新增租约断言 |
| S5 | `ws/s5-fake-sidecar` | `harness/fake_sidecar.py` 骨架（7 个端点） | `python3 harness/fake_sidecar.py --selftest` |
| S1 | — | 冻结契约（已完成 v1.1）、上传镜像、报名催办 | `contracts_check.py` + 镜像 sha256 |

---

## 11. 禁止清单（碰了就是事故）

1. 不许把任何 token / key 写进代码、镜像、文档、提交历史
2. 不许改 `agent/tests/*` 里别人的断言来"让自己过"
3. 不许同时两人改同一文件
4. 不许在 `hosted` 运行期试图从外部干预容器（stdin 只读，改不了）
5. 不许攻击平台 API / 评分系统 / 其他队伍，只碰题目环境地址
6. 不许对同一 flag 重复提交（`solver.py` 会查 `state.json` 去重）
7. 不许 `close` 不带 `unique_code`（等于结束整场 attempt，不可恢复）
