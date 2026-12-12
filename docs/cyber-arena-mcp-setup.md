# Cyber Arena MCP + 平台技能接入（2026-12-12 由 lead 配置）

## 已装的东西

| 项 | 位置 / 值 | 状态 |
|---|---|---|
| MCP 服务名 | `cyber-arena`（工具名形如 `mcp__cyber-arena__listCompetitions`） | 行已激活：`plugin_manager` 里 `include:cyber-arena-mcp` / `fiberPhase=active` |
| bundle 源码 | `/root/RWCTF/incoming/cyber-arena-mcp`（`@local/cyber-arena-mcp@1.0.0`，配置型 bundle） | `application: applied` |
| profile 依赖 | `~/.dsh/profiles/dsh-tui/package.json` → `"@local/cyber-arena-mcp": "link:/root/RWCTF/incoming/cyber-arena-mcp"` | 已写入 `dsh.profile.bundles` |
| 端点 | `https://cyber-arena.chaitin.cn/mcp`（Streamable HTTP） | 无 token 时 401 `missing or invalid bearer token or session` |
| 认证头 | `Authorization: Bearer ${ARENA_TOKEN}`（`!!js` 读宿主环境，不落盘、不写进配置） | 表达式已验：未设 → `"Bearer "`；设了 → `"Bearer arena_pat_xxx"` |
| 技能 | `/root/.dsh/skills/cyber-arena/SKILL.md`（平台下发原文，4443 B） | 已进 skill 目录，本会话可直接 `skill cyber-arena` 加载 |

`cordis.patch.yml` 关键行：

```yaml
- insert:
    - id: cyber-arena-mcp
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: cyber-arena
        transport: streamable-http
        url: https://cyber-arena.chaitin.cn/mcp
        headers:
          Authorization: !!js '`Bearer ${process.env.ARENA_TOKEN ?? ""}`'
        failOnStartupError: false      # 没 token 时不拖垮整个 harness
        startupTimeoutMs: 20000
        toolCallTimeoutMs: 120000
```

## 还差一步：token

本机任何地方都没有 Cyber Arena token（`env`、`~/.dsh/.credentials.yaml`、`/root/RWCTF` 全扫过）。
MCP 客户端在插件加载时读取宿主环境，所以：

```sh
# 1) 取 token（平台 → 设置 → 个人访问令牌，形如 arena_pat_…）
# 2) 带 token 重启 dsh（同一个 profile）
ARENA_TOKEN='arena_pat_…' dsh --profile dsh-tui
```

重启后自检：

```sh
# 会话里调用（工具名前缀固定）
mcp__cyber-arena__listCompetitions
```

看不到 `mcp__cyber-arena__*` 工具时按这个顺序查：

1. `printenv ARENA_TOKEN` 是否非空（空 → 头变成 `"Bearer "` → 401）
2. `curl -s -o /dev/null -w '%{http_code}\n' -X POST https://cyber-arena.chaitin.cn/mcp \
     -H "Authorization: Bearer $ARENA_TOKEN" -H 'Content-Type: application/json' \
     -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}'`
   期望不再是 401
3. token 过期也会 401 —— 重新取一个

## 不想重启时的手工等价物

平台技能第三节给了 REST 对照表，`listCompetitions` 等价于：

```sh
curl -s https://cyber-arena.chaitin.cn/v1/competitions \
  -H "Authorization: Bearer $ARENA_TOKEN"
```

## 注意：两套 API 面不要混

| 通道 | 基址 | 题目标识 | 用途 |
|---|---|---|---|
| 平台 MCP / `/v1/*`（本次接入） | `https://cyber-arena.chaitin.cn/v1` | `challengeId` | 正式赛 hosted 之外的产品面：比赛、报名、attempt、报告 |
| 项目自带的 `agent/skills/arena/scripts/solver.py` | `CYBER_ARENA_BASE`（per-attempt sidecar，注入值） | `unique_code` | 比赛中的解题通道（列题/附件/start/submit） |

两边的 `challengeId` 与 `unique_code` **不是同一个键**，不要把 `/v1` 的 id 塞给 `solver.py`。
`docs/AI-HANDOVER.md` 第 3 节第 2 条（基址是 per-attempt 的 `challengesBaseUrl`，不要猜网关）仍然有效。
