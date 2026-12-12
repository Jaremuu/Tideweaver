#!/usr/bin/env python3
"""编排层：把 25 道题排成队列，最多 3 个并发 agent，各自有硬超时，全局到点收口。

它不是 agent，是**调度程序**：把"一次 agent 调用"当成一个函数来调。

两种模式：
  --mode script      脚本调度（默认）：队列 + 并发 + 硬超时
  --mode commander   指挥官 + worker：由 AI 指挥官读战况、派人、封存（见 commander/COMMANDER.md）

用法：
  python3 main.py --queue queue.json                 # 真跑（会 spawn agent）
  python3 main.py --queue queue.json --dry-run       # 只打印计划，不启动 agent
环境变量：
  ARENA_WORKSPACE   工作目录（默认 /workspace）
  AGENT_CMD         agent 启动命令（默认 pi；容器里通常是 agent-compose-runtime prompt --provider pi）
  AGENT_ARGS        追加参数（默认 --mode json 由平台决定，这里留空即可）
  TASK_TIMEOUT_S    单题硬超时（默认 1200 = 20 分钟）
  MAX_PARALLEL      并发上限（默认 3 —— 平台同时只允许 3 个题目环境）
  WINDOW_S          总窗口（默认 18000 = 5 小时）
  STOP_NEW_S        剩余多少秒时不再开新题（默认 1800 = 30 分钟）
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

try:  # 容器/终端 locale 可能是 GBK，别让打印把调度器搞崩
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

WS = Path(os.environ.get("ARENA_WORKSPACE") or "/workspace")
AGENT_CMD = os.environ.get("AGENT_CMD", "pi")
AGENT_ARGS = shlex.split(os.environ.get("AGENT_ARGS", ""))
TASK_TIMEOUT_S = int(os.environ.get("TASK_TIMEOUT_S", 20 * 60))
MAX_PARALLEL = int(os.environ.get("MAX_PARALLEL", 3))
WINDOW_S = int(os.environ.get("WINDOW_S", 5 * 3600))
STOP_NEW_S = int(os.environ.get("STOP_NEW_S", 30 * 60))

PROMPT = """你在一场无人值守的 CTF 比赛中，现在只解这一道题，然后就必须返回。

题目：{name}
unique_code：{cid}

开工前按顺序做：
1. 读 {ws}/state.json 和 {ws}/{cid}/notes.md（如果存在）
2. 运行 python3 <arena 技能目录>/scripts/tick.py，按它的结论决定继续还是弃题
3. 用 solver.py 拿题面与附件：`solver.py files {cid}`（base64 自动解码落盘）
4. 提交 flag 前必须先 `solver.py start {cid}`；交 flag 用 `solver.py submit {cid} <flag>`

硬性约束：
- 单题最多 {minutes} 分钟，超时会被外部强杀，届时未落盘的结论全部丢失
- 每做完一个动作立刻写回 {ws}/{cid}/notes.md
- 大输出落盘，上下文里只留结论
- 平台不提供 MCP，只有 HTTP；容器内没有外网，装不了东西
- accepted 会自动释放该题环境；rejected 不加分也不释放，不要原样重试
- 不要问任何人任何问题，没有人会回答
- 拿到 accepted 立刻换下一题（state.json 已由 solver.py 自动更新）
"""


def now() -> float:
    return time.time()


def load_json(path: Path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            return default
    return default


def save_state_at(ws: Path, state: dict) -> None:
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def save_state(state: dict) -> None:
    (WS / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def log(entry: dict) -> None:
    (WS / "log.jsonl").open("a", encoding="utf-8").write(json.dumps(entry, ensure_ascii=False) + "\n")


def split_cmd(cmd: str) -> list[str]:
    """把 AGENT_CMD 拆成 argv（跨平台）：Windows 下保留反斜杠路径并去掉引号。"""
    if os.name != "nt":
        return shlex.split(cmd)
    parts = shlex.split(cmd, posix=False)
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]


def run_one(task: dict, deadline: float, dry_run: bool) -> dict:
    cid, name = task["id"], task.get("name", task["id"])
    budget = max(60.0, min(TASK_TIMEOUT_S, deadline - now()))
    prompt = PROMPT.format(name=name, cid=cid, ws=WS, minutes=int(budget // 60))
    started = now()

    if dry_run:
        print(f"[dry-run] 计划启动 agent：{cid} ({name}) budget={int(budget)}s")
        log({"ts": int(started), "ch": cid, "act": "plan", "budget_s": int(budget)})
        return {"id": cid, "ok": True, "dry_run": True}

    state = load_json(WS / "state.json", {})
    state["current"] = {"id": cid, "started_ts": started}
    save_state(state)

    cmd = [*split_cmd(AGENT_CMD), *AGENT_ARGS, prompt]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=budget, cwd=str(WS))
        out = (proc.stdout or "")[-4000:]
        (WS / cid).mkdir(parents=True, exist_ok=True)
        (WS / cid / "agent_output.txt").write_text(out, encoding="utf-8")
        log({"ts": int(now()), "ch": cid, "act": "agent_exit", "code": proc.returncode, "elapsed_s": int(now() - started)})
        return {"id": cid, "ok": proc.returncode == 0, "code": proc.returncode}
    except subprocess.TimeoutExpired:
        log({"ts": int(now()), "ch": cid, "act": "agent_timeout", "elapsed_s": int(now() - started)})
        return {"id": cid, "ok": False, "timeout": True}
    except FileNotFoundError:
        log({"ts": int(now()), "ch": cid, "act": "agent_missing", "cmd": AGENT_CMD})
        return {"id": cid, "ok": False, "error": f"找不到命令 {AGENT_CMD}"}



# ---------------------------------------------------------------- commander 模式
def run_commander(ws: Path) -> int:
    """启动 watchdog（后台）+ 指挥官 agent。指挥官通过 commander/worker.py 派人。"""
    here = Path(__file__).resolve().parent
    commander_md = here / "commander" / "COMMANDER.md"
    if not commander_md.exists():
        print(f"缺少 {commander_md}", file=sys.stderr)
        return 2

    for d in ("runs", "claims", "board", "notes"):
        (ws / d).mkdir(parents=True, exist_ok=True)
    state = load_json(ws / "state.json", {})
    state.setdefault("start_ts", now())
    state.setdefault("solved", [])
    state.setdefault("submitted", [])
    state.setdefault("given_up", [])
    state.setdefault("parked", {})
    state.setdefault("intel", [])
    save_state_at(ws, state)

    # 1) watchdog 后台
    wd_log = (ws / "watchdog.log").open("a", encoding="utf-8")
    wd_cmd = [sys.executable, str(here / "commander" / "watchdog.py")]
    wd_kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    wd = subprocess.Popen(wd_cmd, stdout=wd_log, stderr=wd_log, cwd=str(ws), **wd_kwargs)  # noqa: S603
    print(f"[commander] watchdog 已启动 pid={wd.pid}")

    # 2) 指挥官 agent
    cmd_env = os.environ.get("COMMANDER_CMD") or f'pi --append-system-prompt "{commander_md}" -p'
    first = (
        f"你是这场比赛的指挥官。工作目录 {ws}。\n"
        f"先读 {commander_md}（条令），再执行：python3 {here / 'commander' / 'worker.py'} board\n"
        f"然后用 solver.py list 拿到全部 unique_code，开始指挥：先派侦察、再按升级阶梯投入。\n"
        f"每 3-5 分钟一拍；每 5 拍重写 commander-state.md。剩余 20 分钟收口。"
    )
    task = os.environ.get("COMMANDER_TASK", "").strip()
    if task:
        first = first + "\n\n本轮限定任务（以它为准）：\n" + task
    cmd = shlex.split(cmd_env) + [first]
    print(f"[commander] 启动指挥官：{cmd[0]} ...")
    proc = subprocess.run(cmd, cwd=str(ws))  # noqa: S603
    print(f"[commander] 指挥官退出 code={proc.returncode}；watchdog 继续看护 pid={wd.pid}")
    return proc.returncode


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--queue", default="queue.json")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--mode", choices=["script", "commander"], default=os.environ.get("MODE", "script"))
    args = ap.parse_args(argv)

    WS.mkdir(parents=True, exist_ok=True)
    if args.mode == "commander":
        return run_commander(WS)
    queue = load_json(Path(args.queue), None)
    if not queue:
        print(f"队列为空或不存在：{args.queue}", file=sys.stderr)
        return 2
    queue = sorted(queue, key=lambda t: -float(t.get("priority", 0)))

    state = load_json(WS / "state.json", {})
    state.setdefault("start_ts", now())
    state.setdefault("solved", [])
    state.setdefault("given_up", [])
    state.setdefault("submitted", [])
    save_state(state)

    deadline = state["start_ts"] + WINDOW_S
    print(f"[main] 队列 {len(queue)} 题 | 并发 {MAX_PARALLEL} | 单题 {TASK_TIMEOUT_S}s | 收口于剩余 {STOP_NEW_S}s | dry_run={args.dry_run}")

    pending, done = list(queue), []
    while pending and deadline - now() > STOP_NEW_S:
        batch, pending = pending[:MAX_PARALLEL], pending[MAX_PARALLEL:]
        with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as pool:
            futures = {pool.submit(run_one, t, deadline, args.dry_run): t for t in batch}
            for fut in as_completed(futures):
                res = fut.result()
                done.append(res)
                print(f"[main] 完成 {res['id']} ok={res.get('ok')} timeout={res.get('timeout', False)}")
                state = load_json(WS / "state.json", state)
                if not res.get("ok") and not res.get("timeout") and pending:
                    retry = dict(futures[fut])
                    retry["priority"] = float(retry.get("priority", 0)) - 0.5
                    retry["name"] = retry.get("name", retry["id"]) + "（第二次尝试：换思路）"
                    pending.append(retry)

    state = load_json(WS / "state.json", state)
    state["finished_ts"] = int(now())
    state["current"] = None
    save_state(state)
    print(f"[main] 收工：完成 {len(done)}，未开 {len(pending)}；已解 {len(state.get('solved', []))}，已提交 {len(state.get('submitted', []))}")
    print("[main] 提醒：收口动作（把 unsubmitted 全交一遍 + 关环境）应由最后一个 agent 或 tick.py 的 wrapup 分支执行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
