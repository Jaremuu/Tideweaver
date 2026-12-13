# 环境卡（派活时自动注入，≤12 行）

运行环境：Debian 12 / x86_64 / python3 3.11.2 / Node 22.24.0。
可用：curl wget jq file unzip xxd 7z rg tmux git gdb 13.1 binutils strace ltrace patchelf nc socat dig ip ss nmap sqlmap ffuf binwalk sqlite3 openssl gcc g++ make qemu-i386 qemu-x86_64。
Python：pwn(pwntools 4.15.1)及 pwn CLI（checksec/cyclic/asm/disasm）、Crypto、z3、requests。
**没有**：pip/apt 联网安装（无外网）、web_search、MCP、pwndbg/gef、ssh/scp/rsync、r2/ghidra/ida、one_gadget/seccomp-tools/ropper、hydra/john/hashcat。
路径：题面 `/workspace/<uc>/challenge.md`；附件 `/workspace/<uc>/artifacts/`；笔记与交接 `/workspace/notes/<uc>/`。
平台通道：`/root/.agents/skills/arena/scripts/solver.py`；时间查询：同目录 `tick.py`。
工具用法读 `/opt/agent/toolbox/inventory.md`；硬限制读 `/opt/agent/toolbox/limits.md`。
做什么、怎么做由你根据题面与工具自行决定；每轮只需把结论落盘。
