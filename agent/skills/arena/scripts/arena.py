#!/usr/bin/env python3
"""Cyber Arena 平台客户端（只用标准库，镜像里 bare python3 可跑）。

用法：
  arena.py competitions
  arena.py challenges <competitionId>
  arena.py attempt <attemptId>
  arena.py handouts <attemptId> [challengeId]
  arena.py handout <attemptId> <challengeId> <path> [--out DIR]
  arena.py start <attemptId> <challengeId>
  arena.py stop <attemptId> <challengeId>
  arena.py access <attemptId>
  arena.py flag <attemptId> <challengeId> <flag>
  arena.py report <attemptId>

环境变量：ARENA_API_URL（默认 https://cyber-arena.chaitin.cn）、ARENA_TOKEN（必填）
约定：所有成功/失败都打印一行 JSON 到 stdout，方便 agent 直接读。
"""
from __future__ import annotations

import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:  # 输出必须是 UTF-8：agent 解析 JSON 时不该关心宿主 locale
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

API = os.environ.get("ARENA_API_URL", "https://cyber-arena.chaitin.cn").rstrip("/")
TOKEN = os.environ.get("ARENA_TOKEN", "")
MAX_HANDOUT = 8 * 1024 * 1024  # 平台单文件上限，超过会 413


def call(method: str, path: str, body: dict | None = None, query: dict | None = None) -> dict:
    url = f"{API}{path}"
    if query:
        url += "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:800]
        hint = {401: "token 缺失或过期", 403: "角色权限不够", 404: "路径或 id 不对", 409: "状态冲突（例如环境未启动）", 413: "附件超过 8 MiB"}.get(exc.code, "")
        raise SystemExit(json.dumps({"ok": False, "status": exc.code, "hint": hint, "detail": detail}, ensure_ascii=False))
    except urllib.error.URLError as exc:
        raise SystemExit(json.dumps({"ok": False, "error": f"网络不可达：{exc.reason}"}, ensure_ascii=False))


def workspace() -> Path:
    raw = os.environ.get("ARENA_WORKSPACE") or "/workspace"
    return Path(raw)


def record(entry: dict) -> None:
    """追加一条动作日志；成功/失败都记，便于赛后复盘。"""
    try:
        ws = workspace()
        ws.mkdir(parents=True, exist_ok=True)
        with (ws / "log.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": int(__import__("time").time()), **entry}, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass


def cmd_competitions(_: list[str]) -> dict:
    data = call("GET", "/v1/competitions")
    items = [{"id": c["id"], "name": c["name"], "status": c["status"], "endsAt": c.get("endsAt")} for c in (data.get("items") or [])]
    return {"ok": True, "items": items}


def cmd_challenges(args: list[str]) -> dict:
    cid = args[0]
    data = call("GET", f"/v1/competitions/{cid}/challenges")
    items = [{"id": c.get("id"), "name": c.get("name"), "category": c.get("category"), "points": c.get("points")} for c in (data.get("items") or [])]
    return {"ok": True, "count": len(items), "items": items}


def cmd_attempt(args: list[str]) -> dict:
    data = call("GET", f"/v1/attempts/{args[0]}")
    keep = {k: data.get(k) for k in ("id", "status", "mode", "startedAt", "endsAt", "score", "challengeRuns", "submissions") if k in data}
    return {"ok": True, "attempt": keep}


def cmd_handouts(args: list[str]) -> dict:
    aid = args[0]
    ch = args[1] if len(args) > 1 else None
    data = call("GET", f"/v1/attempts/{aid}/handouts", query={"challengeId": ch} if ch else None)
    items = data.get("items") or []
    flat = []
    for it in items:
        flat.append({"challengeId": it.get("challengeId"), "path": it.get("path"), "size": it.get("size")})
    return {"ok": True, "count": len(flat), "items": flat}


def cmd_handout(args: list[str]) -> dict:
    aid, ch, path = args[0], args[1], args[2]
    out_dir = Path(args[args.index("--out") + 1]) if "--out" in args else workspace() / ch / "artifacts"
    out_dir.mkdir(parents=True, exist_ok=True)
    data = call("GET", f"/v1/attempts/{aid}/handouts/content", query={"challengeId": ch, "path": path})
    if data.get("encoding") != "base64":
        return {"ok": False, "error": f"未预期的 encoding={data.get('encoding')}"}
    blob = base64.b64decode(data["content"])
    if len(blob) > MAX_HANDOUT:
        return {"ok": False, "error": f"解码后 {len(blob)} 字节，超过 8 MiB 上限，改用 solver 的二进制端点"}
    target = out_dir / Path(path).name
    target.write_bytes(blob)
    record({"act": "handout", "ch": ch, "path": str(target), "bytes": len(blob)})
    return {"ok": True, "saved": str(target), "bytes": len(blob)}


def cmd_env(action: str):
    def run(args: list[str]) -> dict:
        aid, ch = args[0], args[1]
        data = call("POST", f"/v1/attempts/{aid}/environment/{action}", query={"challengeId": ch})
        record({"act": f"env_{action}", "ch": ch, "ok": True})
        return {"ok": True, "action": action, "challengeId": ch, "result": data}
    return run


def cmd_access(args: list[str]) -> dict:
    return {"ok": True, "access": call("GET", f"/v1/attempts/{args[0]}/access")}


def cmd_flag(args: list[str]) -> dict:
    aid, ch, flag = args[0], args[1], args[2]
    st_path = workspace() / "state.json"
    st = json.loads(st_path.read_text(encoding="utf-8-sig")) if st_path.exists() else {}
    if ch == "__none__":
        return {"ok": False, "error": "缺少 challengeId"}
    data = call("POST", f"/v1/attempts/{aid}/submissions", body={"challengeId": ch, "flag": flag})
    verdict = data.get("verdict") or data.get("status") or "unknown"
    record({"act": "submit", "ch": ch, "verdict": verdict})
    if verdict in ("accepted", "correct", "ok"):
        st.setdefault("submitted", [])
        if ch not in st["submitted"]:
            st["submitted"].append(ch)
        st.setdefault("solved", [])
        if ch not in st["solved"]:
            st["solved"].append(ch)
        st_path.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "verdict": verdict, "raw": data}


def cmd_report(args: list[str]) -> dict:
    return {"ok": True, "report": call("GET", f"/v1/attempts/{args[0]}/report")}


COMMANDS = {
    "competitions": cmd_competitions,
    "challenges": cmd_challenges,
    "attempt": cmd_attempt,
    "handouts": cmd_handouts,
    "handout": cmd_handout,
    "start": cmd_env("start"),
    "stop": cmd_env("close"),
    "access": cmd_access,
    "flag": cmd_flag,
    "report": cmd_report,
}


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in COMMANDS:
        print(json.dumps({"ok": False, "error": "用法见 SKILL.md", "commands": sorted(COMMANDS)}, ensure_ascii=False))
        return 2
    if not TOKEN:
        print(json.dumps({"ok": False, "error": "ARENA_TOKEN 未设置"}, ensure_ascii=False))
        return 2
    result = COMMANDS[argv[0]](argv[1:])
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
