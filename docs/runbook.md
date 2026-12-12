# 开赛运行手册（Runbook）

> 场景：Real World CTF × Agent Challenge 正式赛，hosted_agent，25 题，5 小时
> 前提：平台只启动一次、无人可干预、超时 SIGTERM→1s→SIGKILL

---

## 时间轴（T = 开赛/发起答题的瞬间）

| 时间 | 阶段 | 谁在做 | 关键动作 | 写哪个文件 |
|---|---|---|---|---|
| **T-24h** | 冻结 | 全员 | 镜像定稿、队列模板、报名审核确认 | — |
| **T-10m** | 自检 | 调度器 | 校验 `state.json` 不存在或已归档；`solver.py list` 通 | `state.json` 初始化 |
| **T+0** | 开局 | 分诊者 | 读 25 道题面（`solver.py list` 已把 `challenge.md` 落盘） | `queue.json` |
| **T+0~10m** | 分诊 | 分诊者 | 打标签：`needs_env` / 方向 / 预估分钟 / 优先级 | `queue.json`、`board/facts.jsonl` |
| **T+10m** | 开工 | 调度器 | 拉起 3 个环境执行者 + 1 个离线执行者 | `claims/*.lock` |
| **T+10m~4h30** | 主循环 | 4 条车道 | 见下"单题生命周期" | 全部文件 |
| **T+4h30** | 停新 | 调度器 | 不再派新题；`tick.py` 报 `stop-new` | `state.json` |
| **T+4h40** | 结账 | 各执行者 | 把未提交的 flag 全交一遍；关环境 | `state.json`、`log.jsonl` |
| **T+4h50** | 收工 | 调度器 | 写总结；`solver.py finish` | `summary.md` |
| **T+5h** | 平台拉闸 | — | 即使没做完也会被杀 | — |

> 实测：环境 provisioning ≈ 5 分钟，起环境要算进预算；**离线题也必须先 start 才能 submit**。

---

## 单题生命周期（每个执行者都在跑这个循环）

```
① 认领     读 queue.json → 挑优先级最高且无有效租约的题 → 建 claims/<uc>.<me>.lock
② 读记忆   读 state.json + notes/<uc>/notes.md（有就给 prompt 前缀）
③ 起环境   solver.py start <uc>           ← 离线题也要 start
             （data_plane=true 才会真的分配容器，约 5 分钟）
④ 摸条件   solver.py files <uc> --all → 附件落盘
             首轮只做 3 分钟侦察：读题面/看附件/curl 首页/看响应头
⑤ 打      每轮只做 1 个动作，结果写回 notes/<uc>/notes.md
             大输出落盘，上下文只留结论
⑥ 交       solver.py submit <uc> <flag>
             accepted → 环境自动释放，写 state.json 的 solved/submitted
             rejected → 读 message，换思路，不许原样重试
⑦ 收尾     删自己的锁；写一行 fact（成功）或 handoff.md（失败）
```

**节拍（每轮开头必做）**：`tick.py` → 按 `>>> ADVICE:` 执行

| ADVICE | 含义 | 动作 |
|---|---|---|
| `continue` | 正常 | 继续当前题一个动作 |
| `abandon` | 单题超时 | 写 handoff，标记 given_up，换题 |
| `stop-new` | 剩余 ≤30m | 不再认领新题 |
| `wrapup` | 剩余 ≤20m | 全量补交 + 关环境 |
| `finish` | 剩余 ≤10m | 写 summary，退出 |

---

## 四个角色，各自在整个流程里做什么

### 1. 调度器（1 个，不推理）

| 全程在干什么 | 输出 |
|---|---|
| 维护唯一时钟与全局预算 | `state.json` 的 `start_ts/window_s/finished_ts` |
| 按 `queue.json` 派活，管 3 个环境车位与 1 个离线工位 | `claims/` 目录 |
| 回收过期租约，把题重新入队 | 黑板追加 `kind=fail` 说明接管原因 |
| 观测资源：内存 >70% / load >3.5 / 429 比例 | 降并发阈值 |
| 到 T-30 停派、T-20 广播结账、T-10 收工 | 阶段切换 |

**它绝不做**：不做题、不读题面内容、不改别人的结论。

### 2. 环境执行者（3 个，占车位）

一名守一个车位，手里永远有一道"要环境的题"。

| 阶段 | 它做什么 |
|---|---|
| 开局 | 领第一道 web/pwn 题 |
| 打的过程中 | 起环境（等约 5 分钟）→ 侦察 3 分钟 → 迭代打点 → 交 flag |
| 一题结束 | accepted 则直接领下一题；abandon 则写交接条再领 |
| 车位被占满时 | **不抢**，等调度器分配；409 `environment_limit` 时先关自己手里已解的环境 |
| T-20 之后 | 关掉自己启动的环境，转去补交 flag |

### 3. 离线执行者（1 个，不占车位）

吃 `data_plane=false` 的题（crypto/rev，本次实测只占 20%）。

| 阶段 | 它做什么 |
|---|---|
| 开局 | 直接领 crypto/rev；不需要等环境 |
| 打的过程中 | 下载附件 → 本地分析（已知明文/反推 > 爆破） |
| 空闲时 | 帮环境执行者做"不用环境"的活：看响应头、解附件、算哈希、格式化输出 |
| T-20 之后 | 同样转补交 |

### 4. 分诊者（1 个，只跑一次）

| 何时 | 做什么 | 交付 |
|---|---|---|
| T+0~10m | 读 25 道题的题面 → 给每题打 `needs_env`、方向、预估分钟、优先级 | `queue.json` |
| 全程 | 不再参与 | — |

**为什么它值钱**：10 分钟的分类，能给全队省 30 分钟的乱撞。**跳过它 = 让三个执行者各自摸一遍 25 道题。**

### 5. 验收（脚本，不是 agent）

- 提交前查 `state.json` 的 `submitted` 去重
- 校验 flag 形态（`rwctf{...}`）
- 记录 `verdict/awarded/cumulative_score`
- **不重试、不换思路** —— 那是执行者的事

### 6. 队长（你）在赛时

| 能做 | 不能做 |
|---|---|
| 看 attempt 状态、分数、日志 | 改运行中的容器（stdio 只读） |
| 记录时间线、截图（申诉用） | 给 agent 发指令 |
| 判断是否要提前收口（也只能通过 agent 内规则） | 改镜像（已定稿） |

**赛时你的工作主要是"记录"，不是"操作"。**

---

## 异常分支（都会发生，提前定好谁处理）

| 现象 | 谁处理 | 动作 |
|---|---|---|
| `409 environment_limit` | 环境执行者 | 关掉自己已解的环境 → 重试 start |
| start 后长时间 `provisioning` | 环境执行者 | 不重复 start；轮询到 `running`（实测约 5 分钟） |
| `409 start the challenge before submitting` | 执行者 | 先 start（**离线题也一样**） |
| `rejected` | 执行者 | 读 `message`，换思路；同一假设最多 3 次 |
| 租约被抢占 | 被抢者 | 读黑板 + 交接条，改做被分配的下一题 |
| 进程被杀 / OOM | 调度器 | 从 `state.json` 恢复，重派该题（带交接条） |
| 417/429 限流 | 调度器 | 并发降到 2 |
| 剩余 < 20 分钟 | 全员 | 停止打题，转补交与关环境 |

---

## 赛后 10 分钟（不要省）

1. `solver.py list` 存一份（含 `is_completed`）→ 归档
2. `state.json` / `log.jsonl` / `summary.md` 打包
3. 记录：解了几题、每题耗时、弃了几题、退了几次、token 花多少
4. 若对判分有异议：保留 attempt id + 时间线 + 截图，按规则向裁判组申诉

---

# 附：单个执行者视角（一个 worker 的完整内部循环）

场景：slot-2，环境车道，被分到「漏洞挖掘 01」（`unique_code=01a1f32f…`, 1300 分, web）。

## 每个回合固定四步（无一例外）

```
读记忆 → 判时间 → 只做一个动作 → 立刻落盘
```

## 回合 0：认领与恢复记忆

| 动作 | 具体命令 | 拿到什么信息 | 写到哪 |
|---|---|---|---|
| 挑题 | 读 `queue.json` | 24 道题的 `id/name/category/needs_env/priority` | — |
| 挂牌 | 建 `claims/01a1f32f.slot-2.lock` | 抢占成功/失败 | claims 目录 |
| 看自己进度 | 读 `state.json` | `solved/submitted/given_up` 列表 | — |
| 看队友留的疤 | `grep '01a1f32f' board/facts.jsonl` | 别人在这题上的 fact/intent/fail | — |
| 看交接单 | 读 `notes/01a1f32f/handoff.md` | 已确认 / 已排除 / 下一步 | — |

**信息边界**：此时它只知道"这道题存在、多少分、要不要环境"，**不知道题面内容**。

## 回合 1：起环境 + 拿题面（约 5 分钟）

```
tick.py           → >>> ADVICE: continue   剩余 4.7h  当前题 0min
solver.py start 01a1f32f
                  → 200
                  环境状态 stopped → provisioning → available（实测约 5 分钟）
solver.py files 01a1f32f --all
                  → entries: [{name,path,type,size,url}]  （清单）
                  → 每个文件按原始字节落盘到 artifacts/
                  → challenge.md 内含题面 markdown 与 flag 格式
```

**等待期不许重复 start**，改做不依赖环境的事：读题面、解附件、看附件里的源码。

**拿到的关键字段**（来自 `GET /challenges`）：
`unique_code / title / description / points / data_plane / container_status / container_addr / attachments / files_url / is_completed`

## 回合 2：三分钟侦察（不做重活）

| 它看什么 | 期望得到什么 | 举例 |
|---|---|---|
| `container_addr` | 靶场地址 | `10.201.0.33:80` |
| 一次 `curl -i` 首页 | 状态码、`Server`、框架特征、`Set-Cookie`、跳转 | `302 → /login.php`，`Server: nginx/1.20` |
| 3–5 个常见路径 | 后台、备份、robots、目录列表 | `/robots.txt`、`/backup.zip` |
| 附件里的源码/配置 | 路由、参数名、已知漏洞点 | `index.php` 里 `include($_GET['page'])` |

**产出**：`notes.md` 里 3–6 行结论 + 黑板 1–2 条 `fact`。

## 回合 3…N：主循环（每轮只做一件事）

```
① 读 notes.md 末尾 20 行（当前假设与已试项）
② tick.py → continue / abandon
③ 一个动作：验证一个假设（一次 curl / 一次上传 / 一次注入）
④ 结果：<=3 行进上下文，完整响应落盘 artifacts/
⑤ 写回 notes.md + 黑板（fact 或 fail）
```

**换假设的触发条件**：同一假设失败 **3 次**，或 tick 报 `abandon`。

## 提交回合

```
solver.py submit 01a1f32f 'rwctf{...}'
```

成功响应（实测字段）：
```json
{"correct":true,"verdict":"accepted","message":"flag accepted","awarded":0,
 "cumulative_score":0,"flag_id":"default","correct_flag_count":1,
 "total_flag_count":1,"matched_flag_index":0,"is_completed":true}
```

- **accepted**：solver 自动写 `state.solved/submitted`；平台自动释放该题环境；删锁；黑板写一条 `fact`；领下一题。
- **rejected**：读 `message`（如 `flag did not match`），黑板写 `fail`，回主循环换思路。**不许原样重试**。

## 收尾回合（放弃）

```
写 notes/<uc>/handoff.md（三段齐全）
solver.py close 01a1f32f        # 释放车位
state.given_up += [uc]；删锁
```

## 它知道什么 / 不知道什么（信息边界）

| 知道 | 不知道 |
|---|---|
| 自己那道题的题面、附件、地址 | 其他 24 道题的题面 |
| 自己的笔记 + 黑板里这道题的行 | 其他执行者的上下文与推理 |
| 全局剩余时间（只能通过 `tick.py`） | 其他执行者的实时状态 |
| 已解/已交的数量（读 `state.json`） | 平台侧的排队与调度内幕 |
| 提交判定结果 | 真实得分（测试场 `awarded: 0`） |

**这条边界是刻意的**：worker 不该知道全局，否则它会替调度器做决策。

## 上下文预算（防止"记忆爆掉"）

| 进上下文（每轮） | 落盘（不进上下文） |
|---|---|
| 题面摘要 ≤10 行 | 完整题面 `challenge.md` |
| tick 输出 ≤5 行 | 扫描结果、目录树 |
| 动作返回 ≤3 行 | 完整 HTTP 响应、二进制、反汇编 |
| notes 末尾 ≤20 行 | `artifacts/` 下所有文件 |

**判断标准**：任何"下次可能要重看"的内容都落盘；任何"只需要结论"的内容才进上下文。
