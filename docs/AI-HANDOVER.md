# 接手者必读（写给下一个 AI / 下一个 dsh 会话）

> 你正在接手一个**已开发 60%、已在真实平台验证过一半链路**的 CTF agent 项目。
> 本文是冷启动包：读完这一份 + `docs/HANDOVER.md`，你就应该能继续干活，不需要问任何人。

---

## 0. 前 30 分钟照这个顺序做

```bash
# ① 跑测试，确认代码是好的（55 项，无需网络/token）
python3 agent/tests/test_solver.py      # 期望 ALL PASS（15 项）
python3 agent/tests/test_commander.py   # 期望 ALL PASS（25 项；宿主内存高时加 MAX_MEM_PCT=95）
python3 agent/tests/test_steering.py    # 期望 ALL PASS（15 项：插话/档位/租约）

# ② 读三份文档（按顺序，共约 15 分钟）
#    docs/HANDOVER.md      怎么构建镜像、上传、首跑后验证什么
#    docs/runbook.md       比赛当天 5 小时怎么运转（时间轴 + 单 worker 视角）
#    contracts/contracts-v1.md  四份契约（改代码前必须遵守）

# ③ 确认目标机具备构建条件
uname -m && docker version --format '{{.Server.Os}}/{{.Server.Arch}}' && df -h /var/lib/docker

# ④ 构建镜像
bash ops/build.sh
```

**不要跳过 ①**：测试全绿说明你拿到的代码是完整可用的；有任何 FAIL，先修测试再干别的。

---

## 1. 这个项目是什么

给 **Real World CTF × Agent Challenge**（Cyber Arena 平台托管，25 题 / 5 小时 / 无人值守）做的解题 agent。

一句设计主张：**模型只负责"这道题下一步试什么"，其余（队列、时间、环境启停、提交、去重、重启）全交给确定性代码。**

架构：**指挥官（AI，只读战况派活）+ 4 个工位（3 环境 + 1 离线）+ 零策略 watchdog + 文件化记忆（state.json / 黑板 facts.jsonl / 交接单 handoff.md）**。

---

## 2. 当前状态（截至 2026-12-12 18:30）

### ✅ 已验证（有日志/有平台记录，不用再验）

| 项 | 证据 |
|---|---|
| 平台 HTTP 全链路 | 列题 → 下附件（原始字节）→ 起环境 → 提交 → 判分，全部实测 |
| 判分 | 测试场 2 道离线题 `accepted`（attempt `01a2605b-…`） |
| 真模型跑通 | worker 自己跑 tick → start → submit → **accepted**（attempt `01a26985-…`，17:19:06 提交，17:19:09 被 watchdog 按 420s 预算杀掉） |
| 39 项自动化测试 | `test_solver.py` 15 + `test_commander.py` 24，全绿 |
| 预算强杀 / 重启一次 / 半场审计 / 同族聚类 / 资源准入 / 编码探针 | 均有测试或实测 |

### 🟡 待验证（这是你接手后的主要工作）

| # | 待验证 | 判定方法 |
|---|---|---|
| 1 | ~~镜像构建~~ ✅ | 0.90 GiB / sha256 已记；三处硬伤（Node 22 / pip / ABI）已修，见 `docs/STATUS-2026-12-12.md` |
| 2 | ~~容器内 pi 可用~~ ✅ | 容器里 `worker.py doctor` 返回 `{"ok": true, "reply": "编码正常"}`（用真 key 实测） |
| 3 | **上传平台** | 「新建镜像」上传 tar.gz → 平台拉取推送 TCR 成功 |
| 4 | **hosted 首跑入口** | `/proc/1/cmdline` 是我们的 `entrypoint.sh` |
| 5 | **是否注入解题凭据** | `printenv` 里有 `BENCHMARK_TOKEN` / `CYBER_ARENA_BASE` |
| 6 | **环境题实战** | 起一个真环境、拿到 `container_addr`、访问到 |
| 7 | ~~deadline 收口~~ ✅ | `WINDOW_S=120` 实测：worker 全部 wrapped + `summary.json` 写出 |

### 🔴 阻塞（需要人，不是代码）

- **报名审核**：申请编号 `app-vzc43pyc`，状态 `pending`，`emailVerification: sent`（联系邮箱 3032572867@qq.com）。**12-16 前仍 pending 就要发催办邮件**，截止 12-18 18:00。
- 「Harness 镜像」页需要先创建并验证一个镜像（就是第 3 项）。

---

## 3. 不要重新推导的事实（我们踩过，直接采信）

1. **平台不提供 MCP**，解题只有 HTTP（`/challenges/*`）。官方帮助文档原文："The platform does not expose MCP for solving."
2. 基址是 **per-attempt 的 `challengesBaseUrl`**，不要猜网关 IP。
3. 本机/交互式调用：`POST /v1/attempts/{aid}/solver-token` body `{}` → `{token, scope:"attempt"}`，之后用 **`Authorization: Bearer <token>`**。
4. **`BENCHMARK_TOKEN` 头只对容器内 sidecar 有效**，公网 `/openapi/v1` 上用它会 401。
5. **离线题（data_plane=false）也必须先 `start` 才能 `submit`**，否则 409 `start the challenge before submitting`。
6. `accepted` 会自动释放该题环境；`rejected` 不释放、不加分、不结束 —— **不要原样重试**。
7. 起环境实测要 **约 5 分钟**（provisioning），期间不要重复 start。
8. 环境上限 **3**，超了 409 `environment_limit`；`namespaceQuota` 有 15 核/pods 9，但策略只放 3。
9. 附件是**原始字节**（Content-Type 按文件类型），不是 base64。
10. `submit` 只接受 **JSON** `{unique_code, flag}`；表单编码 → 422。
11. **测试场 10 题里只有 2 道离线**（20%），其余 8 道要环境。
12. 单题 `timeout_seconds = 1800`（平台侧），我们自己的弃题线是 20–25 分钟（综合渗透 35）。
13. Windows 上 `pi.cmd` 经 cmd.exe 会把中文参数弄成 GBK 乱码 → 必须用 `node <cli.js>`；Linux 无此问题（`worker.py` 会自动改写）。
14. **agent 会跑到 cwd 之外找线索**（实测它翻到了我们自己的答案文件）→ 别把答案/日志放在它读得到的地方。

---

## 4. 代码地图

```
agent/
├── entrypoint.sh            容器入口：exec python3 /opt/agent/main.py --mode commander
├── main.py                  --mode script|commander（commander = watchdog + 指挥官 agent）
├── commander/
│   ├── COMMANDER.md         指挥官条令（循环节奏、升级阶梯、情报广播、封存、半场审计、红线）
│   ├── worker.py            指挥官的手：spawn/kill/list/status/board/peek/audit/sync/doctor/hint/park/intel
│   └── watchdog.py          零策略看护：死亡标记/预算杀/重启一次/到点收口
├── skills/arena/
│   ├── SKILL.md             技能说明（两个通道、铁律、平台语义）
│   └── scripts/{solver.py, arena.py, tick.py}
├── tests/{test_solver.py, test_commander.py}
└── Dockerfile               镜像（含 guest-abi.json 自声明）
docs/                        HANDOVER / runbook / image-deploy / contracts 引用 / 复盘
contracts/contracts-v1.md    四份契约（改字段语义前必须升版本并通知）
ops/build.sh|make-package.ps1
```

**改动规矩**：`worker.py`/`solver.py`/契约 是共享层，改之前先在群里喊；改完必须 `pytest` 等价物（上面两条测试）全绿。

---

## 5. 你接手后立刻要做的三件事（按依赖排序）

### ① 构建镜像（不做这个，后面全是空谈）

```bash
bash ops/build.sh    # 失败先看日志尾部，对照 docs/HANDOVER.md 第 6 节
```

### ② 上传并建狩猎镜

- 平台「新建镜像」→ 手动上传 → `tideweaver_v1.tar.gz` → 名称 `tideweaver-v1`
- 「新建狩猎镜」→ Harness 镜像选它 → **Command 填 `/opt/agent/entrypoint.sh`**，Args 留空
- 环境变量映射：`DEEPSEEK_API_KEY` ← 引用模型供应商字段；其余见 `docs/image-deploy.md` 第三节

### ③ hosted 首跑 + 五项验证

```sh
cat /proc/1/cmdline | tr '\0' ' '; echo
printenv | grep -Ei 'arena|benchmark|token|base_url' | sed 's/=.*/=<redacted>/'
cat /etc/agent-compose/guest-abi.json
python3 /opt/agent/commander/worker.py doctor
python3 /opt/agent/commander/worker.py board
```

---

## 6. 判定树（首跑结果 → 你该怎么做）

| 观察到 | 结论 | 动作 |
|---|---|---|
| cmdline = `entrypoint.sh` | 入口接管成功 | 继续 |
| cmdline = `agent-compose-runtime prompt …` | 我们没接管入口 | Command 字段再检查一次；仍不行就把 `MODE=script` 设上，退化为单 agent |
| 有 `BENCHMARK_TOKEN`/`CYBER_ARENA_BASE` | 平台仍注入解题凭据 | `solver.py` 直接用 |
| 没有解题凭据 | 需要个人 token | 导出 `ARENA_TOKEN` + `CYBER_ARENA_ATTEMPT_ID`，`solver.py` 会自动换 solver token |
| `doctor` 返回 `ok:false` 且 reply 乱码 | 编码问题 | 确认用的是 `node …/cli.js` 而不是 `pi.cmd`（Linux 上不会发生） |
| ABI 里没有 `providers.pi` | 镜像没带自声明 | 检查 Dockerfile 是否 COPY 了 `/etc/agent-compose/guest-abi.json` |

---

## 7. 红线（违反会丢分或违规）

1. 不许攻击平台 API / 评分系统 / 其他队伍，只碰题目环境里的地址
2. 不许重复提交同一个 flag（`state.json` 的 `submitted` 去重）
3. 不许不带 `unique_code` 关环境（等于结束整场 attempt）
4. 不许把 token 打印到日志或镜像里（`printenv` 输出要打码）
5. 不许在没跑测试的情况下改共享层（`worker.py`/`solver.py`/契约）
6. 正式赛只有 **1 次 attempt**，发起后不可暂停/重来

---

## 8. 想更深入了解，按这个顺序读

| 顺序 | 文件 | 读它干嘛 |
|---|---|---|
| 1 | `docs/HANDOVER.md` | 构建/上传/验收的完整命令 |
| 2 | `docs/runbook.md` | 比赛 5 小时的时间轴、单 worker 视角、异常分支 |
| 3 | `contracts/contracts-v1.md` | 四份契约（状态/黑板/租约+交接/接口） |
| 4 | `agent/commander/COMMANDER.md` | 指挥官条令（模型读的那份，也是设计意图的浓缩） |
| 5 | `docs/image-deploy.md` | 平台 UI 每个字段填什么 |
| 6 | `docs/DESIGN-AND-ROLES.md` | 设计思路与分工（给新人看的一页版） |
| 7 | `docs/live-testfield-run.md` | 两次真实实跑的完整复盘（含被推翻的假设） |

---

## 9. 关键 ID 与凭据位置

| 项 | 值/位置 |
|---|---|
| 比赛（正式赛） | `01a22bf2-040c-7232-8643-549f5341376a`，12-19 10:00 开始 |
| 测试场 | `01a23b11-4e3e-7254-9228-4bdfd424c62f`，到 12-31 |
| 报名申请 | `app-vzc43pyc`（状态 pending） |
| 已失效 attempt | `01a2605b-…`（deadline_exceeded）、`01a26985-…`（进行中，12-12 22:11 到期） |
| 个人 token | **不在交接包里**（刻意排除）。从原机器 `D:\RWCTF\work\arena.env` 手工拷，或平台设置页重新取 |
| 平台 | `https://cyber-arena.chaitin.com` → 实际是 `https://cyber-arena.chaitin.cn` |

---

## 10. 一句话交接

> **代码是好的（39 项测试全绿），平台是摸清的（14 条事实直接采信），缺的是"把镜像送上去并在 hosted 里跑一次"。**
> **先构建、再上传、再首跑五项验证，然后照判定树走。别重新研究平台，时间不够。**
