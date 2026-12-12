# 架构说明（当前实现 vs 原规划 vs sapper-v2）

> 写于 2026-12-12。回答三个问题：**原规划是什么 → 中途为什么改 → 现在跑的到底是什么。**
> 读这份文档之前不需要读别的；它把 `docs/multi-agent-design.md`（原规划）和
> `agent/commander/COMMANDER.md`（现在的条令）串成一条线。

---

## 一、原规划：调度器 + 车道 + 黑板（`docs/multi-agent-design.md`）

原设计的出发点是一句容量账：

```
平台限的是「环境数 3」，不是「agent 数」
```

于是结构是**四条以上车道 + 一个不推理的调度器**：

```
                调度器 main.py（唯一时钟：队列·租约·预算·硬超时·收口）
                                  │  派活/抢活
   slot-1   slot-2   slot-3   offline-1  offline-N
   持环境   持环境   持环境    不占车位   不占车位
        └──────── 共享文件：board/facts.jsonl · claims/*.lock · handoff.md ────────┘
```

三个协调件全是文件：

| 件 | 作用 | 关键规则 |
|---|---|---|
| `board/facts.jsonl` | 事实 / 意图 / 失败，只追加 | `fact` 只写验证过的客观结论，猜测写 `intent` |
| `claims/<uc>.<worker>.lock` | **抢**活而不是派活 | 原子创建即抢到；TTL 20 分钟，不续期可被抢（抢前先读对方 fact） |
| `notes/<uc>/handoff.md` | 弃题交接三段（已确认/已排除/下一步） | 重派时拼进新 agent 的 prompt 前缀 |

明确列了五条反模式：每题起新 agent、同题 best-of-3、单上下文角色扮演、agent 自由对话、常驻 Observer。
度量四个指标：`flags/有效分钟`、`abandon 率`、`tokens/flag`、`重复劳动率`。

**这套设计的隐含前提是**：worker 是常驻的、能自己抢活、能自己判时间、能自己换题。

---

## 二、中途发生了什么：sapper-v2 改变了架构

`sapper-v2`（第三届腾讯云智能攻防挑战赛线上赛第一，634 队 / 80.18 分 / 8 小时无人值守 / 10.3 亿 token）
不是"更聪明的单 agent"，而是**多 agent 编排机制**。它的关键主张与我们原规划不同：

| 维度 | 原规划（本仓 `multi-agent-design.md`） | sapper-v2 |
|---|---|---|
| 谁做决策 | **调度器脚本**：队列 + 租约 + 超时，不推理 | **AI 指挥官**：读战况、判断、派人、封存，从不自己动手 |
| 协调方式 | 共享黑板（worker 之间不直接说话） | **worker 之间可以直说**（`msg` 往对方输入框打字），共享图只是"历史档案" |
| worker 生命周期 | 常驻车道，抢活 | **一次性 pane**：派一个任务书、跑完就死；死人多开几个 |
| 记忆 | `state.json` + `facts.jsonl` + `handoff.md` | **分层 fact-intent 图**（标题/摘要/证据三层）+ 指挥官自己的 `commander-state.md` |
| 看护 | 调度器管时钟 | **零策略 watchdog**：重启死掉的 pane、轮换 key、到点收口 |
| 成本控制 | 无 | **模型分层**：聪明脑子（指挥官/将军）少而贵，便宜脑子（士兵/侦察）多而贱 |

sapper-v2 的三个运行时窗口才是它真正的形态：

```
commander（读 board → 判断 → 派活，绝不下场）
legion（tmux 里一排 pane，每个 pane 一个 worker）
watchdog（纯脚本：pane 死了重启、key 用完轮换、到点收口，零策略）
```

它的工具面就是 `worker.sh`：`spawn / kill / msg / peek / list / board / hint`，
退出码语义化（`3` = 平台环境满，`4` = pane 满），并且有**唯一的升级阶梯表**（4.6 表）
和**半场审计**（预算过半时检查"聪明脑子用得太少"）。

我们的项目**采信了 sapper 的"指挥官 + 工位 + 零策略看护"这套骨架**，但没有照搬它的载体。

---

## 三、当前架构：sapper 的骨架 + 本场比赛的载体

```
/opt/agent/entrypoint.sh
      │  exec python3 /opt/agent/main.py --mode commander
      ▼
main.py  ──（后台）──►  watchdog.py          零策略：死亡标记 / 预算杀 / 重启一次 / 到点收口
      │
      └──（前台）────►  指挥官 agent（pi --append-system-prompt commander/COMMANDER.md -p）
                            │  只做四件事：开人、传情报、关人、封存
                            │  工具只有 worker.py 与 solver.py
                            ▼
                       worker.py（指挥官的手）
                            │  spawn：写任务书 → Popen 一个 pi 子进程 → 记 status.json + 挂牌
                            │  kill / peek / board / hint / intel / park / sync / audit / doctor
                            ▼
                       worker = 一次性 pi 子进程（不是常驻 pane）
                            │  任务书里带着：黑板事实、handoff、intel、时限
                            ▼
                       skills/arena/scripts/{solver.py, tick.py}
                            │  solver.py：唯一解题 HTTP 通道（per-attempt sidecar）
                            │  tick.py  ：唯一时钟（continue/abandon/stop-new/wrapup/finish）
                            ▼
                       文件记忆：state.json · board/facts.jsonl · claims/*.lock · notes/<uc>/
```

### 3.1 三个角色，各管一段

| 角色 | 谁 | 能看到什么 | 绝不做什么 |
|---|---|---|---|
| **指挥官** | AI（`COMMANDER.md` 条令） | 只读 `board`（战况）、`solver list`（平台进度）、自己的 `commander-state.md` | 不做侦察、不读题面全文、不自己交 flag |
| **工位（worker）** | 一次性 `pi` 进程 | 只知道自己那道题：任务书 + 该题的黑板行 + handoff + intel | 不知道全局时间（只能通过 `tick.py`）、不知道队友在干什么 |
| **看护（watchdog）** | 纯脚本 | `runs/*/status.json`、`state.json` | 不选题、不派活、不改任务书 |

这条"信息边界"是刻意的：worker 若知道全局，就会替指挥官做决策；指挥官若读了题面，就会变成第四个 worker。

### 3.2 每拍（3–5 分钟）的数据流

```
worker.py board
   ├─ state.json        → 已解/已交/已弃/封存/情报/半场是否到
   ├─ runs/*/status.json → 每个工位 running/exited/timeout/killed + 预算 + 重启次数
   ├─ runs/*/stdout.log  → 最近一行事件（peek 用的同一解析器）
   ├─ claims/*.lock      → 谁挂着哪道题
   └─ challenges.json    → 同族聚类（"漏洞挖掘 1/2" 这种）

指挥官判断 → 行动（一次只做一类）
   spawn --name w2 --challenge <uc> --budget 900 --mission "换角度：源码审计"
   hint  <uc> "e 系列 WAF 绕过可用：<payload>"
   intel "同版本 nginx alias 穿越可用"
   park  <uc> --reason "20 分钟无进展，payload 全被过滤"
   kill  w1 --close
```

派工时任务书自动拼三段**继承材料**（`build_mission()`）：
该题最近的 8 条黑板事实 → `notes/<uc>/handoff.md` 全文（≤1500 字）→ 最近 5 条 intel。
这是"失败可继承"的唯一实现，等价于 sapper 的"接班者读图"。

### 3.3 记忆分四层

| 层 | 文件 | 谁写 | 语义 |
|---|---|---|---|
| 全局进度 | `state.json` | solver.py / worker.py / watchdog.py | `start_ts/current/solved/submitted/given_up/parked/intel/audit` |
| 事实黑板 | `board/facts.jsonl` | 所有 worker（只追加） | `fact/intent/fail/handoff`，单条 ≤200 字 |
| 租约 | `claims/<uc>.<name>.lock` | worker.py spawn / kill | `worker/ts/ttl` 三行文本 |
| 单题笔记 | `notes/<uc>/notes.md`、`handoff.md`、`artifacts/` | 该题 worker | 人读笔记 + 落盘产物 + 交接单 |

### 3.4 时间模型：只有一个时钟

- `state.start_ts` + `WINDOW_S`（默认 18000）= 全局墙钟，只有 `tick.py` / `board` / `watchdog` 能算
- `tick.py` 五档建议：`continue / abandon(单题 20 min) / stop-new(剩 30 min) / wrapup(剩 20 min) / finish(剩 10 min)`
- worker 的任务书里给了预算秒数，到点被**外部强杀**（watchdog 按 `status.json.budget_s`）
- 收口：`watchdog` 剩余 ≤ `WRAPUP_S` 时杀全部 worker + 写 `summary.json`

### 3.5 失败处理：三层兜底

| 层 | 机制 |
|---|---|
| 进程层 | watchdog：pid 不在 → 标 `exited`；超预算 → `timeout` + kill；无产出退出 → **重启一次**（`restarts=1`） |
| 题目层 | `tick.py` 报 `abandon` → worker 写 handoff + 标记 given_up；指挥官 `park` 封存 |
| 全局层 | 到点 watchdog 强杀全部 + 写 summary；`solver.py` 退出码 4 = attempt 已结束，指挥官停手 |

### 3.6 与平台的两个通道（最容易踩错的地方）

| 通道 | 客户端 | 基址 | 认证 | 题目标识 |
|---|---|---|---|---|
| hosted 解题 | `solver.py` | `CYBER_ARENA_BASE`（每 attempt 注入） | 头 `BENCHMARK_TOKEN` | `unique_code` |
| 本机/交互 | `solver.py`（换 token）或 `arena.py` | `https://cyber-arena.chaitin.cn/openapi/v1` / `/v1` | `Authorization: Bearer` | `unique_code` / `challengeId` |

平台**不提供 MCP 解题通道**；`/mcp` 是产品面（比赛/attempt/报告），不是比赛内的解题面。

---

## 四、sapper-v2 → 本项目的映射表（保留了骨架，换了载体）

| sapper-v2 的件 | 我们对应 | 保留 / 替换 | 说明 |
|---|---|---|---|
| `commander`（AI，读 board 派活） | 指挥官 agent + `COMMANDER.md` | ✅ 保留 | 条令结构几乎照抄：固定事实、循环、工具、条令、自我管理、失败处理、红线 |
| `worker.sh spawn/kill/msg/peek/board/hint` | `worker.py` 同名子命令（含 `msg`） | ✅ 保留 | `msg` 的实现方式不同，见下条 |
| tmux pane + `send-keys` 注入 | **一次性子进程 + 任务书**（2026-12-12 起补上 `msg`：收件箱 + 回合化 runner） | ⚠️ 已部分补齐 | sapper 靠常驻 TUI 中途"传话"；我们没有 tmux，改成 `worker_runner.py` 多回合 + `runs/<name>/inbox.jsonl`，`worker.py msg` 给当前轮发 SIGINT 让它立刻收尾、带插话开下一轮 |
| 分层 fact-intent 图（标题/摘要/证据） | 扁平 `facts.jsonl` + `notes.md` + `handoff.md` | ⚠️ 简化 | 层级被压成"黑板一行 + 文件全文"，代价是图查询能力为零 |
| `commander-state.md`（指挥官自己的续命文件） | 同名，条令 §5 要求每 5 拍重写 | ✅ 保留 | 但**没有强制机制**，靠模型自觉 |
| `watchdog`（重启 pane / 轮 key / 到点收口） | `watchdog.py` | ⚠️ 部分 | 有：死亡标记、预算杀、重启一次、到点收口；**没有**：key 轮换、配额感知 |
| 模型分层（聪明/便宜两档 brain） | `spawn --tier flash\|smart` + 配额闸门 | ✅ 已落地（2026-12-12） | `TIER_FLASH_MODEL=deepseek-flash` / `TIER_SMART_MODEL=deepseek-v4-pro`；`SMART_MAX_CONCURRENT=2`、`SMART_MAX_SPAWNS=6`，`board` 显示用量；账记在 `state.json.tiers` |
| 升级阶梯（4.6 表） | `COMMANDER.md` §4.3 表 | ✅ 保留（数字本地化） | sapper 23 槽位分钟/题 → 我们 36 槽位分钟/题，弃题线 20→30 分钟（综合渗透 40） |
| 半场审计 | `worker.py audit` + board 提示 | ✅ 保留 | 五项检查清单：已解未交、封存复核、人手产出、情报广播、后半程强模型投放 |
| 情报广播 | `intel` + `hint` | ✅ 保留 | 一字不差（"同产品 + 同版本 ⇒ 同漏洞"） |
| KB（离线 CVE 知识库） | 无 | ❌ 缺 | sapper 的核心优势之一，我们只有 `playbooks/`（还空着） |
| 席位/pane 双 cap（exit 3 / exit 4） | `spawn` 返回 3 | ✅ 保留（环境 cap） | pane cap 用 `MAX_WORKERS` 实现；准入还额外加了内存/load/429 闸门 |

**一句话**：我们把 sapper 的**指挥结构**搬过来了，把它的**执行载体**（tmux 常驻 pane）换成了
"一次性进程 + 任务书"，把它的**记忆载体**（分层图 + KB）简化成了"黑板 + 笔记"。

---

## 五、这套改造的代价（必须知道）

| 代价 | 具体后果 | 现在怎么兜 |
|---|---|---|
| ~~没有中途纠偏~~（已补） | `worker.py msg` + 回合化 runner：插话写收件箱，SIGINT 打断当前轮，下一轮 prompt 顶部就是这条插话 | 仍是"断点续跑"而非真流式注入：当前轮已做的工具调用结果只留在 stdout 日志里，靠 worker 自己落盘 notes |
| **上下文重建成本** | 每个 worker 从零开始读任务书 + 事实 + handoff；sapper 的 pane 是持续的 | handoff/intel 拼接（`build_mission`）把重建压到最小 |
| **没有模型分层与配额池** | sapper 1B token 打赢 4.5B，靠的就是"精英脑子少用"；我们只能手动 `--model` | 条令 §4.3 的"换强模型"是唯一杠杆，且被"容易题队列非空时不许用"限制 |
| **记忆扁平** | 黑板一行 200 字，图上没有"证据层"，复杂链路的推理链容易丢 | `notes/<uc>/notes.md` 全文落盘兜底；但没人强制读 |
| **看护不完整** | key 轮换、配额感知、pane 复活次数都缺失 | watchdog 只做"重启一次"，429 靠准入闸门间接限流 |

---

## 六、原规划里被放弃/降级的部分

| 原规划 | 现状 | 原因 |
|---|---|---|
| 调度器派活 + 租约抢活 | 只剩"写锁文件"，无续期/过期/抢占（契约 ③ 只兑现 1/4） | 指挥官模式取代了调度器，抢活退化成"记录" |
| 4 条以上车道（3 环境 + N 离线） | 只有 `MAX_WORKERS=4` 一个总数，无车道区分 | `needs_env` 没人生产也没人消费（queue.json 还是占位） |
| 分诊者（T0 10 分钟产队列） | 无代码，靠指挥官临场判断 | sapper 用"4 分钟侦察"替代了分诊，我们连侦察任务书都还没固化 |
| 四个度量指标 | 无实现 | 只靠赛后人工算 |
| stall detector（重派时带 handoff） | ✅ 已实现（`build_mission` 拼 handoff） | 这条是原规划里唯一活到现在的 |

---

## 七、用一句话概括当前架构

> **一个只读战况的 AI 指挥官 + 一次性 worker 进程 + 零策略 watchdog + 四层文件记忆；**
> **指挥结构照 sapper，执行载体为适配平台改成"任务书 + 短命进程"，记忆从"分层图"降级为"黑板 + 笔记"。**
>
> 它的强项是**无人值守下的自愈**（进程死了重启、题卡了封存、到点必收口），
> 弱项是**没有中途传话、没有模型经济学、没有知识库** —— 这三样恰好是 sapper 拉开差距的地方。
