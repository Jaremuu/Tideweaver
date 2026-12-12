# 硬限制（试了只会浪费时间）

| 限制 | 具体表现 | 正确做法 |
|---|---|---|
| **无通用外网** | `curl https://pypi.org` 超时；只有题目 `container_addr` 与平台 API 可达 | 只用镜像内已装工具 |
| **无包管理器** | `pip install x` → `No module named pip`（pip 是构建期装的，运行期依赖已冻结）；`apt-get install` → 无网络 | 用 inventory 里已有的库 |
| **无编译器链** | 没有 `gcc` / `g++` / `cc` / `make`；有 `binutils`（as/ld 在，但没有 C 前端） | 写纯 python 的利用脚本；需要 shellcode 用 `pwn.asm()`（pwntools 自带汇编） |
| **无 nmap** | `nmap` → command not found | 端口探测用 `nc -vz`、`socat`、或 python socket |
| **无 web_search** | 平台禁用；调用只会浪费时间 | 靠题面、附件、黑板事实 |
| **无 MCP 解题通道** | 平台明确不提供；`/mcp` 只服务产品面 | 解题只用 `solver.py`（HTTP） |
| **无 pwndbg / gef** | `gdb` 是裸的 | `gdb -q -batch -ex ...` 脚本化 |
| **无 32 位运行库** | 跑 32 位 ELF 会 `Exec format error` | 静态分析优先（readelf/objdump/strings），或 pwntools 里直接构造 |
| **工作目录** | `/workspace`；`state.json` / `board/` / `notes/` 都在这 | 大文件落 `artifacts/`，别塞进上下文 |
| **进程会被强杀** | 单题到点由外部 kill，未落盘的结论会丢 | 每个动作后立刻写 `notes/<uc>/notes.md` |

## 平台语义（容易踩的）

| 现象 | 含义 |
|---|---|
| `409 environment_limit` | 同时最多 3 个题目环境；先 `solver.py close <uc>` 一个 |
| `409 start the challenge before submitting` | **离线题也必须先 `start`** |
| `rejected` | 判定正常，不加分不释放；换思路，别原样重试 |
| `401` | token 缺失/过期；不要无脑重试，先看 attempt 是否已结束 |
| `accepted` | 平台自动释放该题环境，不用手动收尾 |
