# 并行与合并指南（2026-12-12）

> 回答三个问题：**哪些能并行、哪些必须排队、合并时看什么**。
> 配套：`docs/WORK-BREAKDOWN.md`（任务清单）、`docs/TEAM-ASSIGNMENT.md`（谁做）。

---

## 一、并行矩阵

图例：✅ 可同时进行 · ⚠️ 可开工但验收要等对方 · ❌ 必须排队

| | S2 toolbox | S3 solver | S4 worker/runner | S5 harness/tests | S1 契约/集成/镜像 |
|---|---|---|---|---|---|
| **S2 toolbox** | — | ✅ | ✅ | ✅ | ✅（S1 只读） |
| **S3 solver** | ✅ | — | ✅（不同文件） | ⚠️ 假平台要按契约 ⑦ 模拟 401/429，最终验收等 S3 | ✅ |
| **S4 worker/runner** | ✅ | ✅ | — | ⚠️ 测试断言要跟 S4 的新行为对齐 | ❌ S1 的集成必须等 S4 合并 |
| **S5 harness/tests** | ✅ | ⚠️ | ⚠️ | — | ✅ |
| **S1 集成** | ✅ | ✅ | ❌ | ❌ | — |
| **镜像重建** | ❌ | ❌ | ❌ | ❌ | 独占（一次重建吃 10+ 分钟） |

**一句话**：S2/S3/S4/S5 四流互不阻塞，**只有 S1 的集成和镜像重建要等 S4**。

---

## 二、必须串行的三件事（不是流程洁癖，是物理约束）

### 1. 同一个文件只能一个人写

| 热点文件 | 独占者 | 谁会想改 | 处理 |
|---|---|---|---|
| `agent/commander/worker.py` | S4 | S1（接 metrics/收口）、S2（原计划接 playbook） | S1 等 S4 合并后 rebase 加一行；S2 不写代码（toolbox 由我接好了） |
| `agent/commander/worker_runner.py` | S4 | S1（心跳续租若由 S1 加） | 归 S4，S1 不改 |
| `agent/skills/arena/scripts/solver.py` | S3 | S1（想加 finish 参数） | S1 只调用 CLI，不改文件 |
| `agent/tests/test_solver.py` | S3 + S5 共管 | S3 加断言、S5 加回归 | **只加不改**；删改已有断言需 S5 同意 |
| `agent/tests/test_commander.py` / `test_steering.py` | S5 共管 | S4 加断言 | 同上：只加不改 |
| `agent/Dockerfile`、`ops/build.sh` | S1 | 全员 | 新顶层目录要 COPY 才进镜像 → 找 S1 |
| `contracts/*` | S1 | 全员 | 加字段可以，改语义不行 |

> `agent/commander/`、`agent/toolbox/`、`agent/skills/` 下的**新增文件不需要改 Dockerfile**（整目录 COPY）。新增顶层目录才需要。

### 2. 语义依赖：接口没冻结就不能并行

已经冻结（v1.1）：`state.json` 新段、`metrics.json`、`inbox.seq`、`queue` 双文件、租约三态、`summary.md` 四段、solver 401/429、toolbox 规范。
**这七条已定死，四流可以放心开工。**

还没定、需要 S1 拍板的：`triage` 的 category 判定规则、`metrics` 的具体算法口径。
→ 这两个谁先做谁提出方案，S1 当天回。

### 3. 验证依赖：谁的改动要谁的测试证明

| 改动 | 必须由谁证明 |
|---|---|
| S4 改 worker/runner 行为 | S4 自己加断言（S5 评审），并跑 `test_commander` + `test_steering` |
| S3 改 solver 重试 | S3 在 `test_solver.py` **加**一组 401/429 断言 |
| S5 改 harness | 不影响 agent 行为，只需自己的 `--selftest` |
| S1 改契约 | `contracts_check.py` + 四套测试全绿 |

---

## 三、合并顺序（拓扑序，照这个走不会返工）

```
第 1 批（可同时合并，互不依赖）
  ├─ S3 solver 重试            → 只动 solver.py + test_solver 新增
  ├─ S5 fake_sidecar + make    → 只动 harness/ 与 Makefile
  └─ S2 toolbox 版本同步        → 只动 toolbox/*.md

第 2 批（等第 1 批落地后再合，因为要跑全量）
  └─ S4 租约/收口/metrics       → 动 worker.py / runner / watchdog / metrics.py

第 3 批（只能由 S1 做，且必须等 S4）
  └─ S1 集成：把 metrics 与收口接进 worker.py / watchdog.py
       └─ 重建镜像 → 上传 → hosted 首跑
```

**为什么 S3 能先合**：`solver.py` 是独立进程边界，S4 不 import 它，只调 CLI；退出码枚举不变，谁都不会被打断。

**为什么 S4 必须第二**：它是唯一会改"别人正在测试的行为"的流（worker 状态机）。它一改，`test_commander` / `test_steering` 的断言基线就变，其他流此时合并会看到红灯。

---

## 四、合并前检查清单（每个 PR 都要过）

```bash
# 1) rebase 到最新 main（不要 merge main into branch）
git fetch && git rebase origin/main

# 2) 四套测试 + 契约校验
python3 agent/tests/test_solver.py
python3 agent/tests/test_commander.py
python3 agent/tests/test_steering.py
python3 agent/tests/test_toolbox.py
python3 ops/contracts_check.py --workspace work/ws

# 3) 密钥扫描（提交前最后一道）
git diff --cached | grep -nE 'arena_pat_[A-Za-z0-9_-]{16,}|\bsk-[A-Za-z0-9]{24,}' && echo "有密钥，停" || echo "干净"

# 4) 人工看三件事
#    - 有没有动别人地盘的文件（git diff --stat）
#    - 有没有改契约已有字段的语义（有 → 版本号 +1 + 通知）
#    - 有没有把 dist/ work/ logs/ 带进提交
```

**PR 描述三行**：
```
改了什么：<一句话>
怎么验的：<命令 + 结果摘要>
影响谁：<S? 的哪个文件/行为>
```

---

## 五、五类典型冲突与处置

| 场景 | 表现 | 处置 |
|---|---|---|
| 两人改同一函数 | rebase 时同一段代码冲突 | **不许手改对方逻辑**：只保留自己那段，冲突处 @ 对方一起看；或改成"挂接点"（对方提供一行钩子） |
| 同一 JSON 字段两个写者 | `state.json` 丢字段 | 按契约找唯一写者；第二个写者改成"读-改-写"以外的路径（如写独立文件） |
| 测试断言被改 | 合并后绿了但行为回退 | 只允许**加**断言；删改断言必须有 S5 同意并说明理由 |
| Dockerfile 缺 COPY | 镜像里没新文件 | 新增顶层目录找 S1 加一行；`commander/` `toolbox/` `skills/` 下新增文件不需要 |
| 条令/提示词改动 | 测试全绿但模型行为变了 | `COMMANDER.md`、`system-prompt.md`、`SKILL.md` 改动必须额外跑 `worker.py doctor` + 一次真 agent 冒烟（我这边可代跑） |

---

## 六、五条红线（碰了就不是返工，是事故）

1. **不许两人同时在 `worker.py` 上开分支**——要改先在群里喊，排队。
2. **不许改契约已有字段的语义**——要改 = 版本号 +1 + 全员通知 + 迁移说明，由 S1 执行。
3. **不许跳过四套测试**（"我这个小改动不用跑"是最常见的翻车起点）。
4. **不许把 `dist/`、`work/`、`logs/`、任何 token 提交进仓库**（`.gitignore` 已挡，但 `git add -f` 能绕过去）。
5. **不许在合并窗口外直接推 main**——所有改动走 PR/分支。

---

## 七、节奏建议

| 事项 | 频率 | 说明 |
|---|---|---|
| 合并窗口 | 每天 2 次（午前 / 睡前） | 其他时间各写各的分支，减少互相 rebase |
| 全量回归 | 每次合并后 | 谁合并谁跑，结果贴群里 |
| 镜像重建 | 只在 3 个节点：12-14 集成后 / 12-16 上传前 / 12-18 冻结 | 每次 10+ 分钟，不要每个 PR 都建 |
| 站会 | 每天 15 分钟 | 只答三问：交付了什么 / 卡在哪 / 要不要帮 |

---

## 八、什么时候可以"不并行"

如果只剩 **1–2 天**、或者人少于 3 个，正确做法不是硬并行，而是**串行收口**：

```
先让 S3（solver 重试）单独跑完并合并   ← 独立文件，最快见效
再让 S4（租约 + 收口）跑完并合并        ← 唯一热点，独占
最后 S2（toolbox 文本）与 S5（harness）随便什么时候合
```

**理由**：S3 改的是"平台通道"，错一次全场 401，必须最早稳定；S4 改的是"行为"，必须最后合；S2/S5 改的是"内容/工具"，不合也不影响比赛。
