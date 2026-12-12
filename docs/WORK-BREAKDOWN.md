# 并行工作分解（WBS）—— 2026-12-12

> 用法：每人领一条工作流（WS），**只改自己名下的文件**；跨流改动走接口变更流程。
> 判口：每条流都有"验收命令"，跑不过不算完成。

---

## 0. 硬约束（先看这条，否则并行必冲突）

| 规则 | 说明 |
|---|---|
| **单写者** | 一个文件同一时间只有一个 owner。`worker.py` 是热点，只给一个人。 |
| **共享层改动要跑全量测试** | 动 `worker.py` / `solver.py` / `watchdog.py` / 契约 → 必须 `test_solver.py` + `test_commander.py` + `test_steering.py` 全绿。 |
| **不改语义只加字段** | 契约 v1 未冻结，任何人不得改已有字段语义；新增字段先在 `contracts/CHANGELOG.md` 记一行。 |
| **不碰镜像产物** | `dist/`、`ops/build.sh` 的构建流程由 S1 独占；别人只读。 |
| **每人一条分支** | `git switch -c ws/<名字>`，合并前 rebase 到 main 并跑三套测试。 |
| **禁止** | 不要改 `agent/tests/*` 里别人的断言来"让自己过"；要改断言先找 S1。 |

---

## 1. 剩余工作总览

| # | 工作 | 价值 | 估时 | 依赖 | 可并行 |
|---|---|---|---|---|---|
| A | 收口链路：自动写 `summary.md` + 调 `solver.py finish` | 高（唯一必须做对一次的动作） | 4h | 无 | ✅ |
| B | 租约 TTL：续期 / 过期 / 抢占 / 重复劳动率 | 高（契约 ③ 只兑现 1/4） | 6h | 无 | ✅ |
| C | 分诊落地：题面 → `queue.json`（`needs_env`/方向/优先级） | 高（25 题 5 小时靠它） | 6h | 无 | ✅ |
| D | playbooks 五份（web/pwn/crypto/rev/misc）+ 接进任务书 | 中高（决定"会不会打"） | 1–2 天 | 接口点由 B 提供 | ✅（内容可独立写） |
| E | harness 三件套：`fake_sidecar.py` / `replay.py` / `bench.py` | 中（省开发期时间） | 1 天 | 无 | ✅ |
| F | CI：pytest 入口 + 一键回归 + 构建前检查 | 中 | 3h | 无 | ✅ |
| G | `solver.py` 健壮性：token 过期自动重换、429 退避 | 中高（长赛程必然遇到） | 4h | 无 | ✅ |
| H | 指标面板：`flags/分钟`、`abandon 率`、`tokens/flag`、`重复劳动率` | 中（复盘与调参） | 4h | B（重复劳动率） | ⚠️ 半并行 |
| I | 观测增强：`peek` 显示工具调用摘要、`board --json` 加字段 | 低 | 2h | 无 | ✅ |
| J | 契约冻结：未决点 A/B/C 拍板 + 签字 | 治理 | 1h | 队长决策 | ❌ 需人 |
| K | 上传镜像 / 建狩猎镜 / hosted 首跑五项 | 阻塞性 | 1h（人工） | 镜像构建完 | ✅ 与开发无关 |
| L | 赛前 24h 检查清单（配置复查、白名单、报名状态） | 高（避免临场踩坑） | 2h | 无 | ✅ |
| M | 真环境题实战 + 离线题端到端（我这边跑） | 验证 | 1h | 平台 token | ✅ |

---

## 2. 五条工作流（文件不重叠，可直接分给五个人）

### WS1 · 收口与看护（owner: S4 编排）

**文件白名单**：`agent/commander/watchdog.py`、新增 `agent/commander/closeout.py`

| 任务 | 做法 | 验收 |
|---|---|---|
| A1 写 `summary.md` | 到点把 `state.json` + 黑板统计渲染成人读 md（解了几题、每题耗时、弃了几题、退了几次） | `WINDOW_S=120 WRAPUP_S=60 watchdog.py --once` 后 `summary.md` 存在且含四段 |
| A2 调 `solver.py finish` | 收口时对**当前 attempt** 调一次 `finish`；失败只记日志不阻塞 | 用假 solver（返回 200）验证被调用一次；返回 4xx 时不重试 |
| A3 收口顺序 | 先杀 worker → 再补交未提交（调 solver submit）→ 再 finish → 再写 summary | 顺序有测试断言（可用假 solver 记录调用序） |

> 注意：`solver.py finish` 会结束本次 attempt，**测试里必须用假 solver**，别对真平台调。

### WS2 · 调度与租约（owner: S3 工具）

**文件白名单**：`agent/commander/worker.py`（**独占**）、`agent/commander/worker_runner.py`

| 任务 | 做法 | 验收 |
|---|---|---|
| B1 租约续期 | worker 每 `ttl/2` 重写 `claims/<uc>.<name>.lock` 的 `ts`（runner 每轮开始时续） | 运行 3 轮后 lock 的 `ts` 变大 |
| B2 过期可抢 | 抢占前判断 `now - ts > ttl`；抢到后往黑板追加 `kind=fail`（接管原因） | 测试：伪造过期锁 → spawn 允许并写黑板 |
| B3 重复劳动率 | 统计"同一 uc 被两个不同 worker 写 fact"的比例，落 `state.metrics` | `board` 能显示该数字 |
| B4 分诊对接 | `spawn` 支持 `--dry-run`？不必；改为读取 `queue.json` 的 `ttl_s` 覆盖默认预算 | 有 `ttl_s` 时 budget 按其取值 |

> WS2 与 WS3（playbooks 接入）会同时想改 `build_mission`：**约定 WS2 先合并**，WS3 之后 rebase 加一行。

### WS3 · 工具事实手册（owner: S2 知识）

**已定案（2026-12-12）**：**不写打法**。大模型自己会发散，写死打法反而限制思路；
`playbooks/` 已改名 `toolbox/`，只写"有什么 / 怎么调 / 不能干什么"。

**文件白名单**：`agent/toolbox/*.md`

| 任务 | 做法 | 验收 |
|---|---|---|
| D1 版本同步 | 镜像升级后回写 `inventory.md` 的版本号与新增工具 | `python3 agent/tests/test_toolbox.py` 全 PASS |
| D2 选型补充 | 按实测遇到的新工具/新坑补 `inventory.md` / `limits.md`（**只写事实**） | 新条目可复制执行 |
| D3 禁打法检查 | CI 里跑禁词检查（"先扫端口/建议先/优先尝试"…） | `test_toolbox.py` 的禁词断言 |

### WS4 · 评测与回归（owner: S5 评测）

**文件白名单**：`harness/*`、`agent/tests/test_playbooks.py`（新建）、`Makefile`、`.github/workflows/*`

| 任务 | 做法 | 验收 |
|---|---|---|
| E1 `fake_sidecar.py` | 独立假平台，实现 solver 的 7 个端点（含 409/422 分支） | `python3 harness/fake_sidecar.py --port 0` 起得来，`solver.py list` 打它返回 200 |
| E2 `replay.py` | 把真实 attempt 响应存成 JSON 回放 | 回放一次 `list`，输出与录制一致 |
| E3 `bench.py` | 并发 1/2/4 的 flags-per-minute 对比（用假 agent） | 产出 `harness/reports/*.json` |
| F1 CI | `make test` = 三套测试；`make build` = 密钥扫描 + build | 本地 `make test` 全绿；CI 同样 |
| F2 测试自带闸门 | 所有测试固定 `MAX_MEM_PCT/MAX_LOAD`，不依赖宿主 | 在 load 4.0 的机器上仍全绿 |

### WS5 · 平台通道（owner: S3 或 S2，与 WS2 不同人）

**文件白名单**：`agent/skills/arena/scripts/solver.py`、`arena.py`、`SKILL.md`

| 任务 | 做法 | 验收 |
|---|---|---|
| G1 token 过期重换 | 401 且配置了 `ARENA_TOKEN+ATTEMPT_ID` → 重新换 solver token，重试一次 | 用假平台返回一次 401 → 第二次成功，测试断言"只重试一次" |
| G2 429 退避 | 429 → 指数退避（1s/2s/4s，最多 3 次），日志记一条 | 假平台连返 429 → 最终退出码 1 且耗时可测 |
| G3 `close` 安全 | 无 `unique_code` 必须拒绝（已有），补测试 | 测试覆盖 |
| H1 指标 | 新增 `commander/metrics.py`，从 `state.json` + `log.jsonl` 算四个指标；`board` 调它（**`board` 在 worker.py，需 WS2 合并后再加一行**） | `worker.py board` 多一行指标 |

---

## 3. 依赖图（谁等谁）

```
[Phase 0 接口冻结]  S1（2h）
   ├─ 定义 inbox.jsonl / tiers / msg 语义写进 contracts/CHANGELOG.md
   ├─ 定义 summary.md 四段格式、metrics 字段名
   └─ 定义 playbook 文件名与分类映射
        │
        ├──────────────► WS1 收口（S4）        ─┐
        ├──────────────► WS2 租约（S3）        ─┤
        ├──────────────► WS3 playbooks（S2）   ─┼──► [Phase 2 集成] S1
        ├──────────────► WS4 评测/CI（S5）      ─┤      · WS3 接任务书（等 WS2）
        └──────────────► WS5 平台通道（S2/S3）  ─┘      · WS5 metrics 接 board（等 WS2）
                                                        · 跑三套 + 新增测试
                                                              │
                                                     [Phase 3] 重建镜像 → 上传 → hosted 首跑
```

**可以完全并行的**：WS1 / WS2 / WS3（内容部分）/ WS4 / WS5 / K / L / M
**必须串行的**：Phase 0 接口冻结 → 各流；WS2 合并 → WS3 接任务书、WS5 接 board；最后集成回归 → 重建镜像

---

## 4. 冲突热点（谁想改先打招呼）

| 文件 | 现在 owner | 想改的人 | 规则 |
|---|---|---|---|
| `agent/commander/worker.py` | WS2 | WS3（接 playbook）、WS5（接 metrics） | 只允许"加一行调用"，且必须在 WS2 合并后 rebase |
| `agent/commander/COMMANDER.md` | S1 | WS2/WS3 | 改条令影响模型行为，改完要重跑 `doctor` + 一次真 agent 冒烟 |
| `agent/skills/arena/scripts/solver.py` | WS5 | WS1（想调 finish） | WS1 只调用不修改；要改接口先说 |
| `ops/build.sh` / `agent/Dockerfile` | S1 | 无 | 新文件要进镜像，找 S1 加 COPY |
| `contracts/*` | S1 | 全员 | 只加字段，不改语义；先在 CHANGELOG 记一行 |

---

## 5. 每人的第一天（建议）

| 人 | 第一天产出 |
|---|---|
| S1（队长/我） | Phase 0 接口冻结文档；跑 M（真环境题实战）；镜像重建与上传准备 |
| S2 | `playbooks/web.md` 第一版（60 行）+ `crypto.md`/`rev.md` 骨架 |
| S3 | WS2：B1 租约续期 + B2 过期可抢（含测试） |
| S4 | WS1：A1 `summary.md` 渲染 + A3 收口顺序（假 solver 测试） |
| S5 | WS4：F2 测试闸门固化 + `fake_sidecar.py` 骨架 |

---

## 6. 验收总口（S1 把关，缺一不许进下一阶段）

```bash
# 1) 三套旧测试 + 三套新增测试
python3 agent/tests/test_solver.py
python3 agent/tests/test_commander.py
python3 agent/tests/test_steering.py
python3 agent/tests/test_playbooks.py      # WS3
python3 harness/fake_sidecar.py --selftest # WS4
python3 -m commander.closeout --dry-run    # WS1（不调真平台）

# 2) 构建（含密钥扫描）
bash ops/build.sh        # 期望 EXIT=0、包 ≤3GB、sha256 打印

# 3) 容器内五项
docker run --rm --entrypoint sh tideweaver:v1 -c '
  cat /etc/agent-compose/guest-abi.json;
  python3 /opt/agent/commander/worker.py board | head -3;
  python3 /opt/agent/commander/worker.py msg 2>&1 | tail -1'
```

---

## 7. 不在开发范围（别浪费时间）

- 多 agent 自由对话总线、Observer、UI 面板（原设计已判定 ROI 为负）
- 向量库/图数据库替代 `facts.jsonl`（扁平记忆够用，缺的是"有没有人读"）
- 换更聪明的模型当默认（成本账不支持，且平台白名单固定）
- 平台 API 之外的新通道（MCP 已接，但赛事解题面只有 HTTP）
