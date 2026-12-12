#!/usr/bin/env python3
"""solver.py —— 解题通道（已按实测接口重写，2026-12-10 验证）。

实测出来的真实契约（交互模式，个人 token 侧）：
  1) POST /v1/attempts/{attemptId}/solver-token   body={}           → {token, scope:"attempt", expiresAt}
  2) 基址：https://cyber-arena.chaitin.cn/openapi/v1  认证：Authorization: Bearer <solver token>
  3) GET  /challenges                      → 10 道题（title/description/points/data_plane/attachments/files_url/container_status/container_addr）
  4) GET  /challenges/files?unique_code=   → {path:"", entries:[{name,path,type,size,url}]}   目录清单
  5) GET  /challenges/files?unique_code=&path=<rel> → **原始字节**（Content-Type 按文件类型，不是 base64）
  6) POST /challenges/start?unique_code=   → 200（**必须先 start 才能 submit**）
  7) POST /challenges/submit  JSON {unique_code, flag} →
       {"correct":false,"verdict":"rejected","message":"flag did not match","awarded":0,
        "cumulative_score":0,"testing":true,"flag_id":"default",
        "correct_flag_count":0,"total_flag_count":1,"matched_flag_index":null,"is_completed":false}
     —— 表单编码或错误字段名 → 422

平台语义（帮助文档 + 实测）：
  · 环境上限 3，超了 409 + environment_limit
  · accepted 自动释放该题环境；rejected 不释放、不结束、不加分
  · 题目标识是 unique_code；容器内没有通用外网；不要打印 token

环境变量：
  CYBER_ARENA_BASE           基址（hosted 由平台注入，通常以 /openapi/v1 结尾）
  CYBER_ARENA_SOLVER_TOKEN   直接给 attempt scope 的 token
  BENCHMARK_TOKEN            hosted 运行时注入的 attempt token（请求头同名）
  ARENA_TOKEN + CYBER_ARENA_ATTEMPT_ID   本地/交互时用来自动换 solver token
  ARENA_WORKSPACE            工作目录，默认 /workspace

子命令：
  list                                  列题目（含题面全文）
  files <uc> [--path P] [--out DIR] [--all]   列附件 / 下载单个 或 全部附件
  start <uc>                            启动该题环境（submit 之前必须做）
  close <uc>                            关闭该题环境
  submit <uc> <flag>                    交 flag
  finish                                结束本次 attempt
  token                                 只做 token 交换并打印元信息（不打印 token 本身）
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

PUBLIC = (os.environ.get("CYBER_ARENA_PUBLIC") or "https://cyber-arena.chaitin.cn").rstrip("/")
WORKSPACE = Path(os.environ.get("ARENA_WORKSPACE") or "/workspace")

EXIT_OK, EXIT_FAIL, EXIT_CONFLICT, EXIT_AUTH = 0, 1, 3, 2


# ---------------------------------------------------------------- 认证与基址
class Auth:
    def __init__(self, base: str, header: str, value: str, mode: str):
        self.base, self.header, self.value, self.mode = base, header, value, mode

    def redact(self, text: str) -> str:
        return text.replace(self.value, f"<{self.header}>") if self.value else text


def _http(method: str, url: str, headers: dict, body: bytes | None = None,
          timeout: int = 60) -> tuple[int, bytes, str]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(), resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers.get("Content-Type", "") if exc.headers else ""
    except urllib.error.URLError as exc:
        return 0, json.dumps({"error": f"网络不可达：{exc.reason}"}).encode(), ""


def exchange_solver_token(attempt_id: str, arena_token: str) -> str:
    """用个人 token 换 attempt scope 的 solver token。"""
    url = f"{PUBLIC}/v1/attempts/{attempt_id}/solver-token"
    headers = {"Authorization": f"Bearer {arena_token}", "Accept": "application/json",
               "Content-Type": "application/json"}
    status, raw, _ = _http("POST", url, headers, b"{}", timeout=30)
    if status not in (200, 201):
        raise SystemExit(json.dumps({"ok": False, "step": "solver-token", "status": status,
                                     "detail": raw.decode("utf-8", "replace")[:500]}, ensure_ascii=False))
    return json.loads(raw.decode())["token"]


def resolve_auth() -> Auth:
    base = (os.environ.get("CYBER_ARENA_BASE") or "").rstrip("/")
    solver = os.environ.get("CYBER_ARENA_SOLVER_TOKEN") or ""
    bench = os.environ.get("BENCHMARK_TOKEN") or ""
    arena = os.environ.get("ARENA_TOKEN") or ""
    attempt = os.environ.get("CYBER_ARENA_ATTEMPT_ID") or ""

    if not base and arena and attempt:
        base = f"{PUBLIC}/openapi/v1"
    if not base:
        raise SystemExit(json.dumps({"ok": False, "error": "CYBER_ARENA_BASE 未设置",
                                     "hint": "hosted 由平台注入；本地请设 CYBER_ARENA_BASE=https://cyber-arena.chaitin.cn/openapi/v1"},
                                    ensure_ascii=False))
    if not solver and bench:
        return Auth(base, "BENCHMARK_TOKEN", bench, "hosted")
    if not solver and arena and attempt:
        solver = exchange_solver_token(attempt, arena)
    if not solver:
        raise SystemExit(json.dumps({"ok": False, "error": "没有可用凭据",
                                     "hint": "设 BENCHMARK_TOKEN，或 ARENA_TOKEN+CYBER_ARENA_ATTEMPT_ID"},
                                    ensure_ascii=False))
    return Auth(base, "Authorization", f"Bearer {solver}", "solver")


def call(auth: Auth, method: str, path: str, *, query: dict | None = None,
         body: dict | None = None, raw: bool = False, timeout: int = 60):
    url = f"{auth.base}{path}"
    if query:
        url += "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
    headers = {auth.header: auth.value, "Accept": "*/*" if raw else "application/json"}
    payload = None
    if body is not None:
        payload = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    status, data, ctype = _http(method, url, headers, payload, timeout)
    return status, data, ctype


# ---------------------------------------------------------------- 输出与记录
def emit(payload: dict, code: int = EXIT_OK, auth: Auth | None = None) -> int:
    text = json.dumps(payload, ensure_ascii=False)
    if auth:
        text = auth.redact(text)
    print(text)
    return code


def log(entry: dict) -> None:
    try:
        WORKSPACE.mkdir(parents=True, exist_ok=True)
        with (WORKSPACE / "log.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": int(time.time()), **entry}, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass


def load_state() -> dict:
    p = WORKSPACE / "state.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            pass
    return {}


def save_state(st: dict) -> None:
    try:
        WORKSPACE.mkdir(parents=True, exist_ok=True)
        (WORKSPACE / "state.json").write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def reason_of(raw: bytes) -> str:
    try:
        data = json.loads(raw.decode("utf-8", "replace") or "{}")
    except Exception:  # noqa: BLE001
        return raw.decode("utf-8", "replace")[:200]
    if isinstance(data, dict):
        for key in ("reason", "detail", "message", "error", "code"):
            if isinstance(data.get(key), str):
                return data[key]
    return ""


# ---------------------------------------------------------------- 子命令
def cmd_token(auth: Auth, _: list[str]) -> int:
    raw_value = auth.value.split(" ", 1)[1] if auth.value.startswith("Bearer ") else auth.value
    return emit({"ok": True, "mode": auth.mode, "base": auth.base,
                 "header": auth.header, "token_len": len(raw_value)}, EXIT_OK, auth)


def cmd_list(auth: Auth, _: list[str]) -> int:
    status, raw, _ = call(auth, "GET", "/challenges")
    if status != 200:
        return emit({"ok": False, "status": status, "detail": reason_of(raw)}, EXIT_FAIL, auth)
    items = json.loads(raw.decode())
    brief = [{"unique_code": it.get("unique_code"), "title": it.get("title"),
              "points": it.get("points"), "data_plane": it.get("data_plane"),
              "container_status": it.get("container_status"),
              "container_addr": it.get("container_addr"),
              "attachments": len(it.get("attachments") or []),
              "is_completed": it.get("is_completed")} for it in items]
    # 全文题面落盘，避免撑爆上下文
    try:
        WORKSPACE.mkdir(parents=True, exist_ok=True)
        for it in items:
            d = WORKSPACE / str(it.get("unique_code"))
            d.mkdir(parents=True, exist_ok=True)
            (d / "challenge.md").write_text(it.get("description") or "", encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    return emit({"ok": True, "count": len(brief), "challenges": brief,
                 "note": "题面已落盘到 <workspace>/<unique_code>/challenge.md"}, EXIT_OK, auth)


def cmd_files(auth: Auth, args: list[str]) -> int:
    if not args:
        return emit({"ok": False, "error": "用法：files <unique_code> [--path P] [--out DIR] [--all]"}, EXIT_FAIL, auth)
    uc = args[0]
    out_dir = Path(args[args.index("--out") + 1]) if "--out" in args else WORKSPACE / uc / "artifacts"
    want_path = args[args.index("--path") + 1] if "--path" in args else None
    want_all = "--all" in args

    if want_path:
        status, data, ctype = call(auth, "GET", "/challenges/files",
                                   query={"unique_code": uc, "path": want_path}, raw=True)
        if status != 200:
            return emit({"ok": False, "status": status, "detail": reason_of(data)}, EXIT_FAIL, auth)
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / Path(want_path).name
        target.write_bytes(data)
        log({"act": "file", "uc": uc, "path": str(target), "bytes": len(data)})
        return emit({"ok": True, "saved": str(target), "bytes": len(data), "content_type": ctype}, EXIT_OK, auth)

    status, raw, _ = call(auth, "GET", "/challenges/files", query={"unique_code": uc})
    if status != 200:
        return emit({"ok": False, "status": status, "detail": reason_of(raw)}, EXIT_FAIL, auth)
    listing = json.loads(raw.decode())
    entries = listing.get("entries") or []

    if not want_all:
        return emit({"ok": True, "unique_code": uc, "count": len(entries),
                     "entries": [{"name": e.get("name"), "path": e.get("path"),
                                  "type": e.get("type"), "size": e.get("size")} for e in entries]}, EXIT_OK, auth)

    saved = []
    for e in entries:
        if e.get("type") != "file":
            continue
        st2, data2, ctype2 = call(auth, "GET", "/challenges/files",
                                  query={"unique_code": uc, "path": e["path"]}, raw=True)
        if st2 != 200:
            saved.append({"path": e["path"], "error": st2})
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / Path(e["path"]).name
        target.write_bytes(data2)
        saved.append({"path": str(target), "bytes": len(data2), "content_type": ctype2})
    log({"act": "files_all", "uc": uc, "count": len(saved)})
    return emit({"ok": True, "unique_code": uc, "saved": saved}, EXIT_OK, auth)


def _env_action(action: str):
    def run(auth: Auth, args: list[str]) -> int:
        if not args:
            return emit({"ok": False, "error": "需要 unique_code（不带会关掉整场）"}, EXIT_FAIL, auth)
        uc = args[0]
        status, raw, _ = call(auth, "POST", f"/challenges/{action}", query={"unique_code": uc})
        log({"act": action, "uc": uc, "status": status})
        if status == 409:
            reason = reason_of(raw)
            low = reason.lower()
            hint = ("环境额度满（上限 3）：先 close 一个再 start" if "environment" in low
                    else "attempt 已结束或状态冲突：先跑 list 确认")
            return emit({"ok": False, "status": 409, "reason": reason, "hint": hint}, EXIT_CONFLICT, auth)
        if status not in (200, 201, 204):
            return emit({"ok": False, "status": status, "detail": reason_of(raw)}, EXIT_FAIL, auth)
        return emit({"ok": True, "status": status, "unique_code": uc, "action": action}, EXIT_OK, auth)
    return run


def cmd_submit(auth: Auth, args: list[str]) -> int:
    if len(args) < 2:
        return emit({"ok": False, "error": "用法：submit <unique_code> <flag>"}, EXIT_FAIL, auth)
    uc, flag = args[0], args[1]
    st = load_state()
    if uc in (st.get("submitted") or []):
        return emit({"ok": True, "skipped": "已提交过（state.json），不重复消耗", "unique_code": uc}, EXIT_OK, auth)

    status, raw, _ = call(auth, "POST", "/challenges/submit", body={"unique_code": uc, "flag": flag})
    if status == 409:
        return emit({"ok": False, "status": 409, "detail": reason_of(raw),
                     "hint": "常见原因：还没 start 这道题。先 start 再 submit"}, EXIT_CONFLICT, auth)
    if status == 422:
        return emit({"ok": False, "status": 422, "detail": reason_of(raw),
                     "hint": "body 必须是 JSON {unique_code, flag}；表单编码会被拒"}, EXIT_FAIL, auth)
    if status != 200:
        return emit({"ok": False, "status": status, "detail": reason_of(raw)}, EXIT_FAIL, auth)

    data = json.loads(raw.decode())
    verdict = str(data.get("verdict") or "").lower()
    if data.get("correct") is True or verdict in ("accepted", "correct"):
        st.setdefault("solved", [])
        st.setdefault("submitted", [])
        for bucket in ("solved", "submitted"):
            if uc not in st[bucket]:
                st[bucket].append(uc)
        st["current"] = None
        save_state(st)
        log({"act": "submit", "uc": uc, "verdict": "accepted", "awarded": data.get("awarded")})
        return emit({"ok": True, "verdict": "accepted", "awarded": data.get("awarded"),
                     "cumulative_score": data.get("cumulative_score"),
                     "note": "该题环境已被平台自动释放", "raw": data}, EXIT_OK, auth)

    log({"act": "submit", "uc": uc, "verdict": verdict or "rejected"})
    return emit({"ok": False, "verdict": verdict or "rejected", "message": data.get("message"),
                 "hint": "rejected 不加分、不释放环境、不结束 attempt —— 换思路，不要原样重试",
                 "raw": data}, EXIT_FAIL, auth)


def cmd_finish(auth: Auth, _: list[str]) -> int:
    status, raw, _ = call(auth, "POST", "/challenges/finish")
    log({"act": "finish", "status": status})
    return emit({"ok": status in (200, 201, 204), "status": status,
                 "detail": reason_of(raw) if status not in (200, 201, 204) else ""},
                EXIT_OK if status in (200, 201, 204) else EXIT_FAIL, auth)


COMMANDS = {
    "token": cmd_token,
    "list": cmd_list,
    "files": cmd_files,
    "start": _env_action("start"),
    "close": _env_action("close"),
    "submit": cmd_submit,
    "finish": cmd_finish,
}


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in COMMANDS:
        return emit({"ok": False, "error": "未知子命令", "commands": sorted(COMMANDS)}, EXIT_FAIL)
    auth = resolve_auth()
    try:
        return COMMANDS[argv[0]](auth, argv[1:])
    except SystemExit as exc:  # exchange 失败时已打印 JSON
        return int(getattr(exc, "code", EXIT_FAIL) or EXIT_FAIL)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
