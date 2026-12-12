# 比赛 Agent（第一版可运行骨架）

target：Real World CTF × Agent Challenge · Cyber Arena 托管 · pi 骨架 · 25 题 / 5 小时 / 无人值守

## 结构

```
agent/
├── system-prompt.md                  身份卡：纪律 + 时间规则 + 记忆约定（纪律的唯一权威来源）
├── main.py                           编排层（script 模式）：队列 + 并发 + 硬超时 + 收口
├── commander/worker_runner.py        工位运行器：多回合 + 收件箱（支撑 `worker.py msg` 插话）
├── queue.json                        题目队列（unique_code / name / category / priority）
├── Dockerfile                        镜像模板（装工具 + 放技能 + 声明 ABI）
├── tests/test_solver.py              solver.py 自测（假 sidecar，无需网络与真 token）
└── skills/arena/
    ├── SKILL.md                      作业规范：两个通道、铁律、平台语义
    └── scripts/
        ├── solver.py                 容器内唯一通道：per-attempt sidecar /challenges/*
        ├── arena.py                  产品 API 客户端（本机/交互式演练用）/v1/*
        └── tick.py                   节拍器：剩余时间 / 单题耗时 / 下一步建议
```

## 两个通道（别用错）

| 场景 | 客户端 | Base | 认证 | 题目标识 |
|---|---|---|---|---|
| **Hosted 运行**（容器内） | `solver.py` | `$CYBER_ARENA_BASE`（平台注入） | 请求头 `BENCHMARK_TOKEN` | `unique_code` |
| 本机 / 交互式演练 | `arena.py` | `https://cyber-arena.chaitin.cn` | `Authorization: Bearer $ARENA_TOKEN` | `challengeId` |

平台不提供 MCP（帮助文档原文：*"The platform does not expose MCP for solving"*），所以**只有 HTTP**。

## 已确认的平台语义（写进代码也写进技能）

| 事实 | 处理 |
|---|---|
| 环境上限 3，超了 `409 environment_limit` | `solver.py` 退出码 3，提示先 `close` 一个 |
| `accepted` 自动释放该题环境 | 不用手动收尾 |
| `rejected` 不释放、不结束、不加分 | 换思路，不要原样重试（退出码 1） |
| token 只属于本次 attempt | 输出里做了脱敏，不写日志 |
| 挑战目标只能用材料返回的地址 | 不猜 hostname |
| 容器内无通用外网 | 工具必须 build 时装好 |

## 各部件职责（一句话）

| 文件 | 是谁 | 干什么 |
|---|---|---|
| `system-prompt.md` | 身份卡 | 让 agent 知道"没人会回答我"和"什么时候放弃" |
| `skills/arena/SKILL.md` | 作业规范 | 让它知道"按钮在哪、怎么按不踩坑" |
| `scripts/arena.py` | 手 | 真正打 API，输出一行 JSON，异常可读 |
| `scripts/tick.py` | 闹钟 | 每回合算一次剩余时间，给出 continue/abandon/stop-new/wrapup/finish |
| `main.py` | 调度器 | 把"一次 agent 调用"当一个函数来排队，3 并发，20 分钟硬切 |

## 三种跑法

```bash
# ① 本机空跑（不调模型，只验证调度逻辑）
ARENA_WORKSPACE=/tmp/ws python3 main.py --queue queue.json --dry-run

# ② 本机接平台（验证 API 与节拍器）——需要 token
export ARENA_TOKEN=...
export ARENA_WORKSPACE=/tmp/ws
python3 skills/arena/scripts/arena.py competitions
python3 skills/arena/scripts/tick.py

# ②b 验证容器内通道（不需要真 token，起假 sidecar 自测）
python3 tests/test_solver.py

# ③ 容器里真跑（平台入口拉起时）
AGENT_CMD="agent-compose-runtime prompt --provider pi" python3 main.py --queue queue.json
```

## 已验证（本机实测）

| 测试 | 结果 |
|---|---|
| `tick.py` 刚开工 10 分钟 | `ADVICE: continue` |
| `tick.py` 当前题耗 25 分钟 | `ADVICE: abandon` |
| `tick.py` 剩余 15 分钟且有未提交 | `ADVICE: wrapup` + 列出未提交 |
| `tick.py` 剩余 99 秒 | `ADVICE: finish` |
| `tick.py` 时间戳写成未来 | 自愈，按"现在开工"处理 |
| `main.py --dry-run` 5 题并发 3 | 正确分批 3+2，写 `log.jsonl` / `state.json` |
| `arena.py competitions`（真实接口） | 12 场比赛，状态正确 |
| **`tests/test_solver.py`（假 sidecar）** | **15/15 通过**：token 交换 / list 落盘题面 / 附件清单 / 原始字节下载 / `--all` / 未 start 就 submit→409 / start→submit rejected→exit 1 / accepted 写 state / 重复提交跳过 / hosted 模式 / finish / 不泄漏 token |
| **线上真机 E2E（测试场，2026-12-10）** | participant 注册 ✅ → attempt 创建（10 题）✅ → solver-token 交换（35 字符）✅ → `list` 10 题 ✅ → `files` 3 个附件 ✅ → 单文件 96,721 字节 `application/gzip` ✅ → `start` 200 ✅ → `submit` 错误 flag → `rejected / flag did not match / awarded:0` ✅ → `close` 两题环境均 `released` ✅ |
| 三个脚本 `py_compile` | 全通过 |
| BOM / GBK 环境 | 已修：读 JSON 用 `utf-8-sig`，输出强制 UTF-8 |

## 还有两件事只能在容器里确认（不影响现在开发）

| 未知 | 为什么重要 | 怎么查（进容器后） |
|---|---|---|
| 能不能提交自己的 system prompt | 若不能，纪律要改走"技能 description"通道（见下） | 看报名/Agent 配置页有没有 prompt 字段 |
| `/proc/1/cmdline` 是谁 | 决定 `main.py` 能不能当入口，还是只能被 `agent-compose-runtime` 拉起 | `cat /proc/1/cmdline \| tr '\0' ' '` |

> ✅ 已解决（2026-12-10）：**平台不提供 MCP**，`hosted_agent` 的解题通道是 per-attempt sidecar（`/challenges/*` + `BENCHMARK_TOKEN` + `unique_code`）。原"26 个 MCP 按钮"的假设作废，`solver.py` 是唯一正道。

### 纪律的双通道投递（应对"不能交 system prompt"的情况）

- 通道 A（首选）：身份卡 → `system-prompt.txt`
- 通道 B（兜底）：把核心纪律塞进 `SKILL.md` 的 **description**。pi 启动时只把 `name + description` 放进系统提示，正文按需加载——所以**必须遵守的规则要写在 description 里**，正文写细节。

## 部署到镜像时注意

1. 技能必须落在 **`$HOME/.agents/skills/arena/`**（平台 `--skill arena` 就按这个路径解析，名字不许带路径）
2. 工具必须 build 时装好（运行期断网）：`python3`、`curl`、`nc`、`gdb`、`binutils`、`file`、`unzip`、`tmux`
3. `main.py` 只有在入口由镜像控制时才生效；否则它只作为"本机演练 + 事后复盘"工具
4. 不要在镜像里 vendoring pi 源码或改 `dist/bundle/cli.js`（改骨架 = 违规）

## 下一轮迭代（按这个顺序）

1. 在测试场 `interactive` 跑通：`arena.py challenges` → `start` → `handout` → `flag`
2. 拿 3 道真题校准 `tick.py` 的阈值（20 分钟够不够）
3. 记录 agent 卡点，改 `SKILL.md`（不是改模型）
4. 打包镜像，`hosted_agent` 跑一次，把上面三个未知一次问清


---

## commander 模式（新增，2026-12-12）

`--mode commander` 时，编排从"脚本切批次"换成"AI 指挥官 + worker"：

```
main.py --mode commander
  ├─ commander/watchdog.py   零策略看护：标记死亡 / 按预算杀 / 无产出重启一次 / 到点收口
  ├─ commander/worker.py     指挥官的手：spawn / kill / list / board / hint / park / intel
  └─ 指挥官 agent            读 COMMANDER.md 条令 → 读 board → 派活 → 升级 → 封存
```

一行切换：`MODE=commander python main.py`（默认仍是 `script`）。

| 目录/文件 | 作用 |
|---|---|
| `commander/COMMANDER.md` | 条令：循环节奏、升级阶梯、情报广播、封存规则、自我交接 |
| `commander/worker.py` | 派活/杀进程/看战况/传情报/封存；输出一行 JSON，退出码 3=资源冲突、4=终局 |
| `commander/watchdog.py` | 只看护不决策；15 秒一轮 |
| `runs/<worker>/` | 每个 worker 的任务书、状态、stdout/stderr |

自测：`python tests/test_commander.py`（14 项，用假 agent，不烧 token）
