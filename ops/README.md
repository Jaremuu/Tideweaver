# ops/ —— 镜像与发布（owner: S5）

| 文件 | 用途 |
|---|---|
| `build.ps1` / `build.sh` | 构建镜像，输出 digest |
| `verify-image.md` | 镜像自检清单（三未知项验证命令、工具链清单、`guest-abi.json`） |
| `releases/` | 每次构建的 digest + 变更说明（**不入库**，只留最近三次） |

## 规则
- 镜像里**不许** vendoring pi 源码、不许改 `dist/bundle/cli.js`（改骨架 = 违规）
- 每次构建前必须跑 `node verify-skeleton.mjs`
- digest 记进 `ops/releases/`，赛前把最终 digest 抄进 `docs/runbook.md`