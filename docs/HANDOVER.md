> **如果你是接手的 AI/新会话：先读 docs/AI-HANDOVER.md（冷启动包），再回到本文。**

# 交接文档：到 Linux 上构建并上传镜像

> 读者：在 Linux 机器上操作的人 / 你自己换机后
> 目标：把工作区变成平台能接收的镜像包（`tar.gz`，≤3 GB），并完成 hosted 首跑的五项验证

---

## 1. 包里有什么 / 没有什么

**有**（都在 `dist/workspace-handover-*.tar.gz` 里）：

```
agent/      交付物：入口、调度、指挥官、worker、技能、Dockerfile、测试
docs/       全部文档：契约、运行手册、镜像部署、报名材料、复盘
ops/        构建脚本 build.sh / make-package.ps1、镜像自检清单
contracts/  四份契约（权威版本）
harness/    本地假平台与评测工具
set-arena-token.mjs  verify-skeleton.mjs    两个独立小工具
```

**没有**（刻意排除）：

| 排除项 | 原因 |
|---|---|
| `work/` | 个人沙盒：实验产物、附件、**含明文 token 的 `arena.env`** |
| `research/`、`bundles/` | 只与本机调试相关 |
| `node_modules/`、`__pycache__/`、`*.log`、`dist/` | 可重建的垃圾 |

> 打包脚本 `ops/make-package.ps1` 会**先做密钥扫描**，发现 `arena_pat_` 形式的真实 token 就直接中止。

---

## 2. 目标机前置

| 项 | 要求 | 检查命令 |
|---|---|---|
| 架构 | **x86_64**（镜像要 `linux/amd64`） | `uname -m` |
| Docker | ≥ 20.10，且能 `docker build` | `docker version --format '{{.Server.Os}}/{{.Server.Arch}}'` |
| 磁盘 | **≥ 20 GB 可用**（构建缓存 + 导出） | `df -h /var/lib/docker` |
| 内存 | ≥ 4 GB | `free -g` |
| 网络 | 能到 `deb.debian.org`、`registry.npmjs.org`、`pypi.org` | `curl -sI https://deb.debian.org >/dev/null && echo ok` |
| 权限 | 在 `docker` 组，或能 `sudo` | `docker ps` |

---

## 3. 十条命令走完（照抄）

```bash
# ① 解包
mkdir -p ~/rwctf && tar -xzf workspace-handover-*.tar.gz -C ~/rwctf && cd ~/rwctf
ls                      # 应看到 agent/ docs/ ops/ contracts/ harness/

# ② 先跑测试（不需要网络、不需要 token，39 项应全绿）
python3 -V              # ≥ 3.10
python3 agent/tests/test_solver.py
python3 agent/tests/test_commander.py

# ③ 构建 + 打包（脚本内含体积检查与 sha256）
bash ops/build.sh                     # 首次 15–40 分钟，取决于网速
#   失败不要紧，先看它停在哪一步（见第 6 节）

# ④ 记录产物
ls -lh dist/                          # 期望：tideweaver_v1.tar.gz ≤ 3 GB
sha256sum dist/*.tar.gz | tee dist/sha256.txt

# ⑤ 本地冒烟（可选，需要模型 key；只是想确认容器能起就跳过加 key 的部分）
docker run --rm -it tideweaver:v1 sh -lc \
  'cat /proc/1/cmdline | tr "\0" " "; echo; ls /opt/agent; python3 /opt/agent/commander/worker.py board | head -3'

# ⑥ 带模型 key 的冒烟（可选）
docker run --rm -e DEEPSEEK_API_KEY=$DEEPSEEK_API_KEY tideweaver:v1 \
  python3 /opt/agent/commander/worker.py doctor
#   期望输出 {"ok": true, ..., "reply": "编码正常"}

# ⑦ 把包拷回能打开平台网页的机器
#   scp ~/rwctf/dist/tideweaver_v1.tar.gz 你的机器:~

# ⑧ 平台：新建镜像 → 手动上传 → 拖入 tar.gz
#   名称：tideweaver-v1
#   包内镜像（可选）：tideweaver:v1

# ⑨ 平台：新建狩猎镜 → Harness 镜像 选中刚上传的 → Command 填 /opt/agent/entrypoint.sh
#   环境变量映射：DEEPSEEK_API_KEY ← 引用「模型供应商 → DeepSeek → API Key」
#   其余变量见 docs/image-deploy.md 第三节

# ⑩ hosted 首跑后，进容器验证五项（见第 5 节）
```

---

## 4. 构建成功的判定

同时满足三条才算过：

1. `docker images | grep tideweaver` 有记录
2. `docker run ... worker.py doctor` 返回 `"ok": true`
3. `dist/*.tar.gz` **≤ 3 GB**（平台上限）

---

## 5. hosted 首跑之后必查的五项

```sh
cat /proc/1/cmdline | tr '\0' ' '; echo
printenv | grep -Ei 'arena|benchmark|token|base_url' | sed 's/=.*/=<redacted>/'
cat /etc/agent-compose/guest-abi.json
python3 /opt/agent/commander/worker.py doctor
python3 /opt/agent/commander/worker.py board
```

| 看到什么 | 结论 | 下一步 |
|---|---|---|
| cmdline 是 `entrypoint.sh` 或 `main.py` | ✅ 我们接管了入口 | 跑指挥官模式 |
| 有 `BENCHMARK_TOKEN` / `CYBER_ARENA_BASE` | ✅ 平台仍注入解题凭据 | `solver.py` 直接可用 |
| 两者都没有 | ⚠️ 需用个人 token 换 solver token，或退回方案 C | 见 `docs/image-deploy.md` 第六节 |
| `doctor` 返回 `ok: true` | ✅ 模型链路 + 中文编码正常 | — |
| ABI 里 `providers.pi.version = 1.6.1` | ✅ 骨架自报成功 | — |

---

## 6. 常见失败与处置

| 现象 | 原因 | 处置 |
|---|---|---|
| `docker: command not found` / `permission denied` | 没装或在 docker 组外 | `sudo usermod -aG docker $USER && newgrp docker` |
| `apt-get update` 卡住 / 404 | 源不可达或需要代理 | 换 `mirrors.aliyun.com` / `mirrors.tuna.tsinghua.edu.cn` |
| `npm i -g @earendil-works/pi-coding-agent` 失败 | npm 网络/registry | `npm config set registry https://registry.npmmirror.com` |
| `pip install pwntools` 失败 | pypi 网络 | `pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple` |
| 镜像 > 3 GB | 依赖太重 | 按 `ops/build.sh` 末尾的裁剪顺序：`npm cache clean --force` → `gdb-minimal` → 去 z3 |
| `doctor` 返回 `ok:false` 且 reply 是乱码 | 编码没救回来 | 确认用了 `--no-approve --no-context-files`，且没走 `pi.cmd`（Linux 无此问题） |
| 构建中途 `no space left on device` | 磁盘不足 | `docker system prune -af` 后重试；确认 `/var/lib/docker` 有 20 GB |

---

## 7. 带回来的信息（我需要这些才能继续）

1. `bash ops/build.sh` 的**完整输出尾部**（成功或失败都行）
2. `dist/*.tar.gz` 的**体积**与 **sha256**
3. `worker.py doctor` 的返回 JSON
4. hosted 首跑时第 5 节的**五项输出**（`printenv` 里的值请打码）
5. 上传/建狩猎镜时如果报错，截**原话错误**

---

## 8. 安全注意

- 包里**不含**任何 token；`work/arena.env` 已被排除
- 构建镜像时**不要把 key 写进 Dockerfile / 镜像层**，key 一律用平台的「环境变量映射」注入
- Linux 上做本地冒烟时用 `-e DEEPSEEK_API_KEY=$DEEPSEEK_API_KEY`（来自环境，不要写死进脚本）
- 镜像上传后归平台分发，**不要在同一镜像里放任何私有凭据**
