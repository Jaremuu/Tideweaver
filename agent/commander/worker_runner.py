#!/usr/bin/env python3
"""worker_runner.py —— 工位运行器：把"一次性 pi 进程"改造成**可分回合对话**的工位。

背景：平台不给我们 tmux，`pi -p` 又只能一次性喂一段 prompt。于是 sapper 的
`msg`（往 pane 输入框打字）在本地没有等价物。这个运行器补上这一环：

    worker.py spawn → worker_runner.py（本文件，常驻）
                         └─ round 1: pi -p "<任务书>"          ← 正常开工
                         └─ round 2: pi -p "<插话 + 任务书摘要>"  ← 指挥官 msg 之后
                         └─ ...

规则：
  · 每轮开始前读 runs/<name>/inbox.jsonl，把**还没消费**的插话拼进 prompt（最新最后）
  · 轮次之间不重建上下文以外的状态：所有记忆仍在文件里（notes/board/state）
  · 收件箱空了就结束（正常收工）；还有就再开一轮，最多 MAX_ROUNDS 轮
  · `worker.py msg --interrupt` 会给正在跑的 pi 发 SIGINT，让它提前结束本轮，
    从而在秒级把新指令送进去（这就是"中途插话"）

环境变量：
  AGENT_CMD       worker 的 agent 启动命令（默认 pi -p）
  ANTHROPIC_.../DEEPSEEK_API_KEY  由 agent 自己读，本文件不碰
  RUNNER_MAX_ROUNDS  最多几轮（默认 6）
  RUNNER_ROUND_S     单轮最长秒数（默认取剩余预算）

用法（由 worker.py spawn 调起，不要手工跑）：
  python3 worker_runner.py --name w1
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

WS = Path(os.environ.get("ARENA_WORKSPACE") or "/workspace")
RUNS = WS / "runs"
MAX_ROUNDS = int(os.environ.get("RUNNER_MAX_ROUNDS", "6"))
ROUND_S = int(os.environ.get("RUNNER_ROUND_S", "0"))  # 0 = 用剩余预算
AGENT_CMD = os.environ.get("AGENT_CMD") or "pi -p"

# 收到 SIGINT 时不要跟着死：那是 worker.py msg --interrupt 打给"本轮 pi"的信号，
# 我们要活着进入下一轮。给 pi 单独开进程组，信号由 worker.py 定向发给它。
_STOP = {"flag": False}


def _on_term(signum, _frame):  # noqa: ANN001
    _STOP["flag"] = True


def split_cmd(cmd: str) -> list[str]:
    import shlex
    if os.name != "nt":
        return shlex.split(cmd)
    parts = shlex.split(cmd, posix=False)
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]


def load_json(p: Path, default):
    try:
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001
        pass
    return default


def save_status(d: Path, st: dict) -> None:
    tmp = d / "status.json.tmp"
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(d / "status.json")  # 原子替换，避免 worker.py 读到半个文件


def read_inbox(d: Path) -> list[dict]:
    """读收件箱，补齐 seq。

    seq 是唯一的消费凭据：runner 记 last_seq，只取更大的。
    老文件（没有 seq 的行）按行号兜底，保证升级后不会重复执行历史插话。
    """
    p = d / "inbox.jsonl"
    out = []
    if not p.exists():
        return out
    for idx, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except Exception:  # noqa: BLE001
            item = {"ts": int(time.time()), "text": line}
        if not int(item.get("seq") or 0):
            item["seq"] = idx
        out.append(item)
    return out


def compose_prompt(mission: str, msgs: list[dict], round_no: int) -> str:
    """第一轮原样用任务书；后续轮次把插话顶到前面，并重申任务书。"""
    if round_no == 1 and not msgs:
        return mission
    head = ""
    if msgs:
        lines = []
        for m in msgs:
            who = m.get("src") or "commander"
            when = time.strftime("%H:%M:%S", time.localtime(float(m.get("ts") or time.time())))
            lines.append(f"- [{when} {who}] {m.get('text', '')}")
        head = ("## 指挥官插话（按时间顺序，最新最后；优先级高于任务书里的旧计划）\n"
                + "\n".join(lines)
                + "\n\n先确认这些插话，再继续。已经做完的插话不要重复执行。\n\n---\n\n")
    else:
        head = ("## 继续（上一轮没有产出就退出了）\n"
                "先读 notes 与黑板，再从上次停下的地方继续；不要从头重来。\n\n---\n\n")
    return head + mission


def main(argv: list[str]) -> int:
    name, budget_arg = "", None
    for i, tok in enumerate(argv):
        if tok == "--name" and i + 1 < len(argv):
            name = argv[i + 1]
        if tok == "--budget" and i + 1 < len(argv):
            try:
                budget_arg = float(argv[i + 1])
            except ValueError:
                budget_arg = None
    if not name:
        print("need --name", file=sys.stderr)
        return 2

    d = RUNS / name
    d.mkdir(parents=True, exist_ok=True)
    mission_path = d / "mission.md"
    mission = mission_path.read_text(encoding="utf-8") if mission_path.exists() else ""
    if not mission:
        print("mission.md missing", file=sys.stderr)
        return 2

    st = load_json(d / "status.json", {})
    if budget_arg is not None:
        # 被 watchdog 用"剩余预算"重启：从现在起算这段剩余时间，不能把已过去的再减一遍
        started = time.time()
        budget = float(budget_arg)
    else:
        started = float(st.get("started_ts") or time.time())
        budget = float(st.get("budget_s") or 1200)
    last_seq = int(st.get("last_seq") or 0)
    round_no = int(st.get("round") or 0)

    signal.signal(signal.SIGINT, _on_term)
    signal.signal(signal.SIGTERM, _on_term)

    cmd = split_cmd(AGENT_CMD)
    if cmd and any("pi-coding-agent" in x or x.lower().endswith(("pi", "pi.cmd")) for x in cmd):
        if "--mode" not in cmd and os.environ.get("PI_MODE_JSON", "1") == "1":
            cmd += ["--mode", "json"]

    while round_no < MAX_ROUNDS and not _STOP["flag"]:
        remaining = budget - (time.time() - started)
        if remaining <= 5:
            # 预算用尽：交给 watchdog 判 timeout（它按 status 的 elapsed 和 budget 算），
            # 这里只落一个明确状态，不假装"正常收工"
            st.update({"state": "budget_over", "ended_ts": time.time()})
            save_status(d, st)
            return 0
        round_no += 1
        msgs_all = read_inbox(d)
        fresh = [m for m in msgs_all if int(m["seq"]) > last_seq]
        if fresh:
            # 交出去就算"已送达"：board 不会一直显示未读，同一轮重启也不会重复喂同一条
            last_seq = max(int(m["seq"]) for m in fresh)
        prompt = compose_prompt(mission, fresh, round_no)

        out = (d / "stdout.log").open("a", encoding="utf-8")
        err = (d / "stderr.log").open("a", encoding="utf-8")
        size_before = (d / "stdout.log").stat().st_size if (d / "stdout.log").exists() else 0
        t0 = time.time()
        kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        try:
            proc = subprocess.Popen(cmd + [prompt], stdout=out, stderr=err, cwd=str(WS), **kwargs)  # noqa: S603
        except FileNotFoundError:
            st.update({"state": "failed", "error": f"找不到 AGENT_CMD：{cmd[0]}", "ended_ts": time.time()})
            save_status(d, st)
            return 2

        st.update({"state": "running", "pid": os.getpid(), "round_pid": proc.pid, "round": round_no,
                   "last_seq": last_seq, "round_started_ts": t0,
                   "rounds": st.get("rounds", []) + [{"round": round_no, "started_ts": t0,
                                                      "msgs": len(fresh)}]})
        save_status(d, st)

        per_round = min(remaining, ROUND_S) if ROUND_S > 0 else remaining
        try:
            proc.wait(timeout=per_round)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            st.update({"state": "round_timeout"})
            save_status(d, st)
        finally:
            out.close()
            err.close()

        if msgs_all:
            last_seq = max(int(m["seq"]) for m in msgs_all)
        st["last_seq"] = last_seq
        save_status(d, st)   # 先把"这条插话已消费"落盘，别让 board 一直显示未读
        msgs_now = read_inbox(d)
        if any(int(m["seq"]) > last_seq for m in msgs_now):
            # 有新插话：清空"本轮结束"状态，继续下一轮
            st["state"] = "running"
            save_status(d, st)
            continue
        if proc.returncode == 0:
            break
        if not any(int(m["seq"]) > last_seq for m in msgs_now) and proc.returncode != 0:
            # 非零退出且没有新指令：交给 watchdog 的重启逻辑（它会看 stdout 是否有产出）
            break

    st = load_json(d / "status.json", st)
    if st.get("state") in ("killed", "timeout", "wrapped"):
        return 0   # worker.py kill / watchdog 预算杀已经写了终态，不许被 runner 覆盖
    size_after = (d / "stdout.log").stat().st_size if (d / "stdout.log").exists() else 0
    silent = size_after - size_before < 200
    final = "exited" if silent else "finished"
    if st.get("state") == "round_timeout":
        final = "exited"   # 单轮超时也算异常结束，但预算没到，让 watchdog 决定要不要重启
    st.update({"state": final, "ended_ts": time.time(), "round": round_no,
               "output_bytes": size_after})
    save_status(d, st)
    return 0


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:  # noqa: BLE001
        try:
            proc.terminate()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
