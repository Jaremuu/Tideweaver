# harness/ —— 本地开发与评测台（owner: S5 评测）

> **状态：未实现（P2）**。下面三张表是设计意图，文件都还不存在；
> 现在可用的回归手段是 `agent/tests/` 下的三个测试套件（假 sidecar + 假 agent）。

**不进镜像**，只在开发机跑。

| 文件 | 用途 |
|---|---|
| `fake_sidecar.py` | 假平台：把 solver 的 6 个端点用假数据实现，离线跑通全流程（已在 `agent/tests/test_solver.py` 里有雏形，这里放可复用的独立版本） |
| `replay.py` | 录播：把真实 attempt 的响应存成 JSON，回放给 agent，做回归测试 |
| `bench.py` | 对比：并发 1 / 2 / 4 的 flags-per-minute，用来定并发数 |

## 规则
- 只读 `agent/` 下的代码，不修改
- 产出的报告写到 `harness/reports/`（不入库）