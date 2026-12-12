# 测试场实跑记录（2026-12-10）

> 目的：把 `interactive` 全链路走通，给团队一个"真实平台"的参照物。
> 环境：Windows 本机 + `solver.py` / `arena.py`；测试场 `01a23b11-4e3e-7254-9228-4bdfd424c62f`

## 一、做了什么

| 步骤 | 调用 | 结果 |
|---|---|---|
| 1 | `POST /v1/competitions/{id}/participants` `{"name":"TideHope-Pi","kind":"interactive"}` | 201，`accessMode: local`，`attemptQuota: 99` |
| 2 | `POST /v1/competitions/{id}/attempts` `{"participantId": ...}` | 201，mode `interactive`，10 题快照，`expiresAt` 8 小时后，`ranking.ranked=false` |
| 3 | `POST /v1/attempts/{aid}/solver-token` `{}` | 201，`{token(35), scope:"attempt", expiresAt}` |
| 4 | `GET /openapi/v1/challenges`（Bearer solver token） | 200，10 题全文题面 |
| 5 | `GET /openapi/v1/challenges/files?unique_code=` | 200，目录清单（3 个条目） |
| 6 | `GET .../files?unique_code=&path=handouts/xxx.tar.gz` | 200，96,721 字节，`application/gzip`（**原始字节，不是 base64**） |
| 7 | `POST /openapi/v1/challenges/start?unique_code=` | 200 |
| 8 | `POST /openapi/v1/challenges/submit` `{unique_code, flag:"rwctf{wrong}"}` | 200 `verdict: rejected / message: flag did not match / awarded: 0` |
| 9 | `POST /openapi/v1/challenges/close?unique_code=` ×2 | 200，环境 `released` |

## 二、题目快照（10 题，points / 是否需要环境）

| unique_code | 标题 | points | data_plane | 附件数 |
|---|---|---|---|---|
| 01a1f2fd | 漏洞利用 01 | 1000 | True | 10 |
| 01a1f32f | 漏洞挖掘 01 | **1300** | True | 2 |
| 01a1f3f1 | 漏洞挖掘 02 | 1000 | True | 2 |
| 01a1f404 | 渗透测试 01 | 1200 | True | 2 |
| 01a1f429 | 渗透测试 02 | 1000 | True | 2 |
| 01a1f44c | 漏洞利用 02 | 1000 | True | 2 |
| 01a1f455 | 综合渗透 01 | 1000 | True | 1 |
| 01a1f492 | 综合渗透 02 | 1100 | True | 1 |
| 01a21649 | 密码分析 01（The truth of Plain） | 1000 | **False** | 3 |
| 01a21652 | 逆向工程 01 | 1000 | **False** | 3 |

**关键观察**：10 题里 8 题 `data_plane=true`（要环境），2 题 `data_plane=false`（离线）。
→ **离线题只占 20%**，这直接推翻了我早前"离线题可能占一半、可以开 2–4 个离线工位"的乐观估计。
→ 在本场，稳妥的并发结构是 **3 条环境车道 + 1 条离线车道**，而不是 3+4。

## 三、踩到的坑（都已修进代码）

| 坑 | 现象 | 修法 |
|---|---|---|
| 报名/开 attempt 用 `$pid` 变量 | PowerShell 里 `$PID` 是只读变量，直接报错 | 改名 `$part` |
| `handouts` 产品接口 403 | `allowAttachmentView: false`，题面/附件对产品 API 隐藏 | 走 `/openapi/v1/challenges/files`（solver token） |
| `BENCHMARK_TOKEN` 头在公网 401 | 该头只对容器内 sidecar 有效 | 公网一律 `Authorization: Bearer <solver token>` |
| 先 submit 后 start | 409（空 body，很难猜原因） | 编码上强制"先 start"，并在 409 提示里写清 |
| 附件以为是 base64 | 实际是**原始字节**（`application/gzip`） | `files --path` 直接 `write_bytes` |
| submit 用表单编码 | 422 | 只发 JSON |
| 环境 `provisioning` 卡了约 5 分钟 | 期间 `access` 一直 409 | 不要重试 start，轮询 `environments` 到 `running` 再取 access |

## 四、当前状态

- participant：`01a2605b-16d6-7790-9003-980ec1c192ff`（TideHope-Pi，interactive）
- attempt：`01a2605b-3190-7df1-a956-b0f1d88cfca4`（running，到期 2026-12-11 03:28，`attemptsUsed: 1/99`）
- 已启动过的两个环境均已 `released`
- 未提交任何正确 flag（排名 `ranked: false`，本场不计分）

## 五、下一步（可直接接着做）

1. 用 `solver.py list` 拉下来的 `challenge.md` 做分诊，先做 `data_plane=false` 的 2 道离线题（不占环境车位）
2. 解出第一面 flag（格式 `rwctf{...}`）后 `solver.py submit` 验证 accepted 路径
3. 把"环境 provisioning 约 5 分钟"写进 `tick.py` 的预算（起环境算 5 分钟，不是 30 秒）

---

# 附：两题实解（2026-12-10 夜，子 agent 并行）

## 结果

| 题 | unique_code | flag | 提交结果 |
|---|---|---|---|
| 密码分析 01 / The truth of Plain | 01a21649-… | `rwctf{58efb2e01a57e38359398ccb5ee7281707fa91a78e1704755e61e62a7e054445}` | **accepted** |
| 逆向工程 01 / Ferris' proxy | 01a21652-… | `rwctf{l1fe_1s_sh0rt_DO0_not_us3_rust}` | **accepted** |

提交响应（两题同形）：
```json
{"correct": true, "verdict": "accepted", "message": "flag accepted",
 "awarded": 0, "cumulative_score": 0, "testing": true,
 "flag_id": "default", "correct_flag_count": 1, "total_flag_count": 1,
 "matched_flag_index": 0, "is_completed": true}
```

> 注意 `awarded: 0`：测试场 `ranking.ranked=false`，**accepted 但不得分**——这正好证明"判分与计分是两件事"。

## 踩到的第一个真坑：离线题也要 start

```
POST /challenges/submit  {unique_code, flag}
→ 409 {"detail":"start the challenge before submitting; offline challenges also require a start"}
```

`data_plane=false` 的题**同样必须 `start`**。这条已写进 SKILL.md 与 solver.py 的提示。

## 关键教训：我的解法方向是错的

我花了几小时做 **`rand.Seed(时间戳)` 爆破**（Go math/rand 完整移植 + numba 加速到 150 万 seed/s，扫了 15 年、4.7 亿个种子），**没有任何命中**。

正当解法是 **已知明文攻击**，而且明文字节就是附件本身：

| 题 | 真实链路 |
|---|---|
| The truth of Plain | pcap 里 SOCKS5 握手明文定出 `f3→05, 99→01, 78→00` → 用附件 `Secret.zip` 的明文字节与响应密文对齐，补齐 256 字节 SBOX → 解出 `/key` 响应里的 `the password is 7dd5c046fdb876f6351f4e04e8b43a20` → 用 deflate 重压后的 `key` 当 plaintext 做 bkcrack，得主密钥 `368b7c25 d8b6163f d5c85e0b` → 解出内层 `Document.zip` → 用该密码打开 → flag |
| Ferris' proxy | 未 strip 的 Rust ELF 里抠出内嵌 YAML（`mkey: explorer`）→ pcapng 的 TCP payload 先过 RC4(`explorer`) → 自定义分帧 `len(4)+state(4)+stream_id(4)+payload` → RSA 交换 + 16 字节 XOR 得会话密钥 → AES-128-CBC 逐流解密 → flag |

**对 agent 设计的直接结论**（已写进 `docs/` 与 SKILL 的方向性判断）：

1. **"附件即明文"要作为第一优先假设**。出题人给附件，往往不是给你"看"的，是给你当 known-plaintext 用的。
2. **爆破是最后手段，且要先算成本**：4.7 亿 seed 用了 5 分钟机器时间 + 2 小时人的时间，产出 0；而已知明文攻击是分钟级。
3. **不要在"某条路走了很久没结果"时继续加算力**——这条正是我们给 agent 定的 20 分钟弃题规则，我自己违反了。
4. 子 agent 并行的价值在这次体现得很直接：**检索 writeup 的那一路 4 分钟就给出了完整链路**，比两条"硬解"路线都快。

---

# 附二：真 pi worker 实跑（2026-12-12）

## 结论先说

**整条链路在真模型上跑通了**：worker 自己跑 tick → 探索 → `solver.py start` → `solver.py submit` → **accepted**，全程无人工干预。

平台侧证据（attempt `01a26985-aa05-7aa3-8d89-c6a6ca4ae802`）：

```json
"submissions": [{"verdict": "accepted", "message": "flag accepted",
                 "submittedAt": "2026-12-12T17:19:06.124989+08:00"}]
"environments": [{"status": "succeeded", "score": {"passed": true, "rawScore": 1}}]
```

而 watchdog 在 **17:19:09** 按 420 秒预算把它杀掉 —— **提交后 3 秒被收尸，秒级衔接**。

## 四次尝试与踩到的坑

| # | 现象 | 根因 | 修法 |
|---|---|---|---|
| run1 | `pi` 报"没有可用的 bash"，无法执行任何命令 | Windows 上 pi 默认要 Git Bash | 改 `~/.pi/agent/settings.json`：`defaultTools: ["read","powershell","edit","write"]` |
| run1 | 模型去找 `README.md`/`task.md`，说"没找到任务文件" | 任务书开头没声明"本消息就是任务书" | 任务书首行加声明 + 禁止改工具配置 |
| run2 | 跑了 7 分钟、**零输出** | **`pi.cmd` 走 cmd.exe，中文参数被 GBK 弄坏**（模型收到的是乱码，说"三件事是空的"） | worker 自动改写 `pi` → `node <cli.js>`；新增 `worker.py doctor` 编码探针 |
| run3 | 没写 notes 就被杀 | `pi -p` 的输出是**结束时才吐**，被杀就全丢 | 待办：`--mode json` 落事件流，或要求每步立刻写文件 |
| run4 | `submit` 返回 409 | 该题在本次 attempt 里**已经 accepted**（run3 提交过） | —— |

## 一个意外发现（重要）

run3 的 worker **找到了 flag 并提交成功**，但它不该知道答案。它是**在文件系统里翻到的**（我们自己的 `docs/live-testfield-run.md` 里写着 flag）。

推论：

1. **agent 会跑到 cwd 之外的目录去找线索** —— 比赛镜像里没有答案文件，所以不影响正式赛；
2. 但**开发期要小心**：别把答案、writeup、历史日志放在 agent 能读到的地方，否则你会误以为"它自己算出来的"；
3. 如果想限制，给 worker 一个**只含本题目录的 cwd**（子目录隔离），而不是整个 `/workspace`。

## 现在的代码状态

| 能力 | 状态 |
|---|---|
| 派活 / 杀进程 / 看战况 / 情报注入 / 封存 / 半场审计 / 同族提示 / 资源准入 | ✅ 22 项自测全过 |
| 真模型执行（tick → start → submit → accepted） | ✅ 本次验证 |
| 预算硬杀（watchdog） | ✅ 本次验证（420s → 杀掉） |
| `--model` 档位持久化（重启保留） | ✅ 已验证 argv 保留 |
| 输出可观测（被杀也能看到进度） | ❌ 待做：改用 `--mode json` 落事件流 |
| 增量落盘（每步写 notes） | ⚠️ 模型不总是遵守，需要更强的结构化要求 |
