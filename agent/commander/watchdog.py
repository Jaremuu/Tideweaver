#!/usr/bin/env python3
"""watchdog.py —— 零策略看护（sapper watchdog.sh 的等价物）。

只做四件事，绝不参与决策：
  1. 标记死掉的 worker（pid 不在 = exited）
  2. 超预算还活着的 worker → 杀掉（预算由 spawn 时给定）
  3. 死掉且没有产出的 worker → 重启一次（restarts 记在 status.json）
  4. 到点（剩余 <= WRAPUP_S）→ 杀掉所有 worker，写 summary，退出码 0

不选题目、不派任务、不改 mission —— 那些是指挥官的事。

用法：
  python watchdog.py            # 前台循环
  python watchdog.py --once     # 只扫一轮（测试用）
环境变量：
  ARENA_WORKSPACE  工作目录（默认 /workspace）
  WINDOW_S         总窗口（默认 18000）
  WRAPUP_S         提前多少秒收口（默认 1200）
  TICK_S           扫描间隔（默认 15）
"""
from __future__ import annotations

import json
import os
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
STATE = WS / "state.json"
WINDOW_S = int(os.environ.get("WINDOW_S", 5 * 3600))
WRAPUP_S = int(os.environ.get("WRAPUP_S", 1200))
TICK_S = int(os.environ.get("TICK_S", 15))
MAX_RESTARTS = int(os.environ.get("MAX_RESTARTS", 1))



def split_cmd(cmd: str) -> list[str]:
    """跨平台拆分启动命令：Windows 下保留反斜杠路径，并去掉引号。"""
    import shlex
    if os.name != "nt":
        return shlex.split(cmd)
    parts = shlex.split(cmd, posix=False)
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]

def now() -> float:
    return time.time()


def log(msg: str) -> None:
    line = f"[watch {time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        WS.mkdir(parents=True, exist_ok=True)
        with (WS / "drive.log").open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:  # noqa: BLE001
        pass


def load_state() -> dict:
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            pass
    return {"start_ts": now(), "solved": [], "submitted": [], "given_up": [], "parked": {}, "intel": []}


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        QUERY_LIMITED = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(QUERY_LIMITED, False, pid)
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        if not ok:
            return True  # 查不到就保守认为活着，避免误判成死掉又去重启
        return code.value == 259
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def kill_pid(pid: int) -> None:
    if not pid_alive(pid):
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        else:
            os.kill(pid, 9)
    except Exception as exc:  # noqa: BLE001
        log(f"kill {pid} 失败：{exc}")


def read_status(d: Path) -> dict:
    p = d / "status.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            pass
    return {}


def write_status(d: Path, st: dict) -> None:
    (d / "status.json").write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def produced_output(d: Path) -> bool:
    p = d / "stdout.log"
    return p.exists() and p.stat().st_size > 200


def sweep() -> dict:
    st = load_state()
    start = float(st.get("start_ts") or now())
    left = WINDOW_S - (now() - start)
    stats = {"killed_budget": 0, "restarted": 0, "marked": 0, "left_s": int(left)}
    if not RUNS.exists():
        return stats

    for d in sorted(p for p in RUNS.iterdir() if p.is_dir()):
        s = read_status(d)
        # runner 会自己落"结束态"（budget_over / exited / finished），所以不能只看 running：
        # 需要看护的是"还该继续活着但没活着"或"预算到点"的工位。
        if s.get("state") not in ("running", "budget_over", "exited"):
            continue
        pid = int(s.get("pid") or 0)
        elapsed = now() - float(s.get("started_ts") or now())
        budget = float(s.get("budget_s") or 1200)

        if pid_alive(pid):
            if elapsed > budget:
                kill_pid(pid)
                kill_pid(int(s.get("round_pid") or 0))
                s.update({"state": "timeout", "ended_ts": now()})
                write_status(d, s)
                log(f"{d.name} 超预算 {int(budget)}s，已杀")
                stats["killed_budget"] += 1
            continue

        if s.get("state") == "budget_over" or elapsed > budget:
            # runner 自己判定预算用尽（或进程已死但时间早就过了）：不再重启，直接 timeout
            s.update({"state": "timeout", "ended_ts": now()})
            write_status(d, s)
            log(f"{d.name} 预算到点（{int(elapsed)}s ≥ {int(budget)}s）")
            stats["killed_budget"] += 1
            continue

        s.update({"state": "exited", "ended_ts": now()})
        if produced_output(d) or s.get("restarts", 0) >= MAX_RESTARTS:
            write_status(d, s)
            stats["marked"] += 1
            continue

        mission = d / "mission.md"
        if not mission.exists():
            write_status(d, s)
            stats["marked"] += 1
            continue
        runner = s.get("runner")
        if runner and Path(runner).exists():
            remaining = max(60, int(budget - elapsed))
            cmd = [sys.executable, str(runner), "--name", d.name, "--budget", str(remaining)]
            env = {**os.environ, "ARENA_WORKSPACE": str(WS)}
        else:
            cmd = list(s.get("argv") or []) or split_cmd(s.get("cmd") or os.environ.get("AGENT_CMD") or "pi -p")
            env = None
        text = mission.read_text(encoding="utf-8", errors="replace")
        try:
            out = (d / "stdout.log").open("a", encoding="utf-8")
            err = (d / "stderr.log").open("a", encoding="utf-8")
            kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
            payload = [] if env else ["上一次你没有产出就退出了。继续这道题，先读 notes 与黑板：\n" + text[-1500:]]
            proc = subprocess.Popen(cmd + payload,
                                    stdout=out, stderr=err, cwd=str(WS), env=env, **kwargs)  # noqa: S603
            s.update({"state": "running", "pid": proc.pid,
                      "restarts": int(s.get("restarts", 0)) + 1})  # started_ts 保持原值：时钟不因重启而重置
            write_status(d, s)
            log(f"{d.name} 重启一次（pid={proc.pid}）")
            stats["restarted"] += 1
        except Exception as exc:  # noqa: BLE001
            s.update({"state": "failed", "ended_ts": now(), "error": str(exc)})
            write_status(d, s)
            log(f"{d.name} 重启失败：{exc}")
            stats["marked"] += 1

    if left <= WRAPUP_S:
        log(f"到点收口（剩余 {int(left)}s）：杀所有 worker")
        for d in sorted(p for p in RUNS.iterdir() if p.is_dir()):
            s = read_status(d)
            if s.get("state") == "running":
                kill_pid(int(s.get("pid") or 0))
                s.update({"state": "wrapped", "ended_ts": now()})
                write_status(d, s)
                stats["killed_budget"] += 1
        summary = {"wrapped_ts": int(now()), "left_s": int(left),
                   "solved": st.get("solved") or [], "submitted": st.get("submitted") or [],
                   "given_up": st.get("given_up") or [], "parked": list((st.get("parked") or {}).keys())}
        (WS / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        log("summary.json 已写")
        stats["wrapped"] = 1
    return stats


def main(argv: list[str]) -> int:
    once = "--once" in argv
    log(f"watchdog 启动：WS={WS} 窗口={WINDOW_S}s 收口提前={WRAPUP_S}s 间隔={TICK_S}s")
    while True:
        try:
            stats = sweep()
        except Exception as exc:  # noqa: BLE001
            log(f"sweep 异常（继续跑）：{exc}")
            stats = {}
        if once or stats.get("wrapped"):
            return 0
        time.sleep(TICK_S)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
