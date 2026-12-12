# 镜像上传与启动配置（按平台 UI 填写）

> 来源：平台「新建狩猎镜」对话框（2026-12-12 截图）
> 关键结论：**入口可以接管**（Command 替换 ENTRYPOINT、Args 替换 CMD），**模型 Key 由平台注入**（环境变量映射）。

---

## 一、界面字段 → 我们填什么

| 字段 | 填什么 | 说明 |
|---|---|---|
| **显示名称** | `tideweaver` | 全局唯一、不区分大小写、≤128 字符。建议小写，避免和 participantName 混 |
| **Harness 镜像** | 先到「Harness 镜像」页创建并验证一个镜像，再回这里下拉选中 | 现在显示"还没有 Harness 镜像" |
| **环境变量映射** | 见第三节 | 把平台的模型供应商字段接到容器里的变量名 |
| **放行域名** | 不填（平台统一维护） | 当前放行：`ai-api-gateway.app.baizhi.cloud`、`api.deepseek.com`、`ark.cn-beijing.volces.com`、`dashscope.aliyuncs.com`、`models.dev`、`open.bigmodel.cn`、`opencode.ai` |
| **Command（每行一个参数）** | `/opt/agent/entrypoint.sh` | **替换镜像 ENTRYPOINT** —— 这就是"接管入口"的开关 |
| **Args（每行一个参数）** | 留空 | 替换 CMD；我们用不到 |

> 平台会把「模型代理 Service、平台网关、运行 API」自动写入 `NO_PROXY`，所以镜像里自带 `HTTP(S)_PROXY` 也不会把模型流量导走。

---

## 二、入口怎么配（三种，从稳到灵活）

**方案 A（推荐）**：镜像里放 `/opt/agent/entrypoint.sh`，内容一行：

```sh
#!/bin/sh
exec python3 /opt/agent/main.py --mode commander
```

Command 填 `/opt/agent/entrypoint.sh`，Args 留空。

**方案 B（不烤脚本，直接给命令行）**：Command 三行：

```
/bin/sh
-c
exec python3 /opt/agent/main.py --mode commander
```

**方案 C（退回官方托管）**：Command/Args 都留空 → 用镜像默认 ENTRYPOINT（即 `agent-compose-runtime prompt --provider pi`），
此时 `main.py` 退化为"本机演练工具"，不再是调度器。

> **建议先用 A**：入口明确、可日志化、出错时 `ps` 一眼能看出来。

---

## 三、环境变量映射

平台支持"字面 + 模型供应商字段引用"两种来源。建议这样映射：

| 容器变量名 | 来源 | 用途 |
|---|---|---|
| `DEEPSEEK_API_KEY` | 引用：模型供应商 → DeepSeek → API Key | pi 调 DeepSeek 用 |
| `ARENA_WORKSPACE` | 字面 `/workspace` | 我们的工作目录约定 |
| `WINDOW_S` | 字面 `18000` | 5 小时窗口 |
| `WRAPUP_S` | 字面 `1200` | 剩余 20 分钟收口 |
| `MAX_WORKERS` | 字面 `4` | 3 环境 + 1 离线 |
| `AGENT_CMD` | 字面 `pi --no-approve --no-context-files --model deepseek-flash -p` | worker 启动命令 |

> `CYBER_ARENA_BASE` / `BENCHMARK_TOKEN` 是否自动注入 **取决于平台是否仍走 agent-compose 运行时** ——
> 我们用自定义 ENTRYPOINT，**必须进容器确认**（见第五节）。

---

## 四、镜像里必须有

```
/opt/agent/entrypoint.sh           exec python3 /opt/agent/main.py --mode commander
/opt/agent/main.py                 调度入口（--mode script|commander）
/opt/agent/commander/COMMANDER.md  指挥官条令
/opt/agent/commander/worker.py     指挥官的手
/opt/agent/commander/watchdog.py   零策略看护
/root/.agents/skills/arena/        技能（SKILL.md + solver.py/arena.py/tick.py）
/etc/agent-compose/guest-abi.json  ABI 自声明（providers.pi.version=1.6.1）
```

工具链在 build 时装好（运行期无外网）：`python3`、`curl`、`jq`、`file`、`unzip`、`binutils`、`gdb`、`nc`、`socat`、`tmux`、`node`、`pi@1.6.1`。

---

## 五、进容器后必须确认的五件事（第一次 hosted 跑）

```sh
cat /proc/1/cmdline | tr '\0' ' '; echo          # 入口是不是我们的 entrypoint
printenv | grep -Ei 'arena|benchmark|token|base_url' | sed 's/=.*/=<redacted>/'
cat /etc/agent-compose/guest-abi.json            # ABI 自报是否生效
agent-compose-runtime abi --json 2>/dev/null || echo "runtime 不在 PATH"
python3 /opt/agent/commander/worker.py doctor    # 中文编码 + 模型连通性
```

判定：

| 现象 | 结论 |
|---|---|
| `/proc/1/cmdline` 是 `entrypoint.sh` 或 `main.py` | ✅ 我们接管了入口，可跑指挥官模式 |
| 有 `BENCHMARK_TOKEN` / `CYBER_ARENA_BASE` | ✅ 平台仍注入解题凭据，直接用 solver.py |
| 两者都没有 | ⚠️ 需要用个人 token 换 solver token（`ARENA_TOKEN`+`CYBER_ARENA_ATTEMPT_ID`），或者退回方案 C |
| `doctor` 返回 `ok: true` | ✅ 模型链路与中文编码都正常 |

---

## 六、还没解决的问题

| 问题 | 现状 | 下一步 |
|---|---|---|
| **「Harness 镜像」怎么创建** | 界面提示"请先在 Harness 镜像页创建并验证一个镜像" | 打开该页面看它要什么：上传 tar / 镜像地址 / Dockerfile 构建 |
| 镜像能否 `FROM` 官方 harness | 未知（registry 需凭据） | 同上，看创建页说明 |
| 自定义 ENTRYPOINT 后是否仍注入解题凭据 | 未知 | 第五节第 2 条验收 |
