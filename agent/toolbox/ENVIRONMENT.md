# 环境卡（派活时自动注入，≤12 行）

运行环境：Debian 12 / x86_64 / python3 3.11.2 / Node 22.24.0。
可用：curl wget jq file unzip xxd rg tmux git gdb 13.1 binutils strace ltrace patchelf nc socat dig ip；python 库 pwn(pwntools 4.15.1) Crypto(4.7.0) z3(5.5.0) requests。
**没有**：nmap、pip/apt 安装（无外网）、web_search、MCP、pwndbg/gef、gcc/g++ 编译器链（有 binutils 但没有 cc）。
需要细节时读 `/opt/agent/toolbox/inventory.md`（工具怎么调）与 `/opt/agent/toolbox/limits.md`（不能干什么）。
打法自定：先用 3 分钟摸清目标与材料，再决定下一步；每轮只做一个动作，做完立刻写 notes。
