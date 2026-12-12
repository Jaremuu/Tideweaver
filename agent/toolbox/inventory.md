# 工具清单（镜像 `tideweaver:v1` 实测版本）

> 只写"怎么调"和"本镜像的坑"；不写该拿它打什么。

## 语言运行时

| 工具 | 版本 | 调用 | 备注 |
|---|---|---|---|
| python3 | 3.11.2 | `python3 -X utf8` | 所有技能脚本都用它；`-X utf8` 防编码问题 |
| node | 22.24.0 | `node` | pi 的运行时要 ≥22.19 |
| npm | 10.9.9 | `npm` | **离线不可装包**，仅 `npm ls -g` 查已装 |
| pi | 1.6.1 | `pi -p "..."` | 模型入口；容器内已配好 key 时可直接调 |

## Python 库（已装，直接 import）

| 库 | 版本 | 最小示例 |
|---|---|---|
| pwntools | 4.15.1 | `from pwn import *; r=remote(host,port); r.sendline(b"x")` |
| pycryptodome | 4.7.0 | `from Crypto.Util.number import *; from Crypto.Cipher import AES` |
| z3-solver | 5.5.0 | `from z3 import *; s=Solver(); x=Int('x'); s.add(x>3); s.check()` |
| requests | 2.34.2 | `requests.get(url, timeout=10, verify=False)` |

> 无 `pycryptodomex`、无 `sympy`、无 `gmpy2`。大整数用 python 原生 `int`。

## HTTP / 网络

| 工具 | 版本 | 最小示例 | 本镜像的坑 |
|---|---|---|---|
| curl | 7.88.1 | `curl -i --max-time 10 http://HOST/` | 容器内**无通用外网**，只能打题目地址 |
| wget | 1.21.3 | `wget -qO- http://HOST/` | 同上 |
| nc | openbsd | `nc -vz HOST PORT` | 默认无 `-e`；反弹 shell 需要 `-c` 或改用 socat |
| socat | 1.8 | `socat - TCP:HOST:PORT` | 更稳的连接/转发工具 |
| dig | bind9 | `dig +short HOST` | DNS 走容器内解析器 |
| ip | iproute2 | `ip -brief addr` | 查本机地址/路由 |

## 二进制 / 逆向

| 工具 | 版本 | 最小示例 | 备注 |
|---|---|---|---|
| gdb | 13.1 | `gdb -q -batch -ex 'info files' -ex 'run' ./bin` | **无 pwndbg/gef**，纯 gdb；脚本化用 `-batch -ex` |
| readelf | binutils 2.40 | `readelf -hW ./bin; readelf -lW ./bin` | 查 PIE/NX/RELRO |
| objdump | 2.40 | `objdump -d -M intel ./bin \| head -100` | 反汇编 |
| strings | 2.40 | `strings -a ./bin \| rg -i 'flag\|http'` | — |
| patchelf | 0.14.3 | `patchelf --print-interpreter ./bin` | 改 interpreter/rpath |
| strace | 6.1 | `strace -f -e trace=network ./bin` | 观察系统调用 |
| ltrace | 0.7.3 | `ltrace -f ./bin` | 库调用（对静态链接程序无效） |

## 文本 / 文件

| 工具 | 版本 | 最小示例 |
|---|---|---|
| jq | 1.6 | `curl -s URL \| jq .` |
| rg | 13.0.0 | `rg -n 'flag\{' .` |
| file | 5.44 | `file ./sample` |
| unzip | 6.00 | `unzip -o a.zip -d out/` |
| xxd | vim-common | `xxd -l 64 ./bin` |

## 进程 / 会话

| 工具 | 版本 | 最小示例 | 备注 |
|---|---|---|---|
| tmux | 3.3a | `tmux new -d -s work 'bash'` | 长任务放这里，别阻塞当前轮 |
| ps / procps | — | `ps aux \| rg python` | — |
| git | 2.39.5 | `git status` | 无远端，仅本地 |

## 本仓库自带

| 路径 | 用途 |
|---|---|
| `/root/.agents/skills/arena/scripts/solver.py` | 平台解题通道（list/files/start/submit/close/finish） |
| `/root/.agents/skills/arena/scripts/tick.py` | 节拍器：剩余时间与 ADVICE |
| `/opt/agent/commander/worker.py` | 指挥官的手（worker 一般不需要直接调） |
