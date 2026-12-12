#!/usr/bin/env python3
"""solver.py 自测：假 sidecar 复刻实测契约。

跑法： python tests/test_solver.py      （无需网络、无需真 token）

覆盖：
  · 个人 token → solver token 交换（POST /v1/attempts/{id}/solver-token）
  · 题面落盘（list 会把 description 写到 <ws>/<uc>/challenge.md）
  · 附件目录清单 + 单文件原始字节下载 + 全量下载
  · start 后才能 submit（未 start → 409，提示先 start）
  · rejected → exit 1；accepted → 写 state.json；重复提交跳过
  · 输出里不出现 token
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
SOLVER = HERE.parent / "skills" / "arena" / "scripts" / "solver.py"

ATTEMPT = "attempt-123"
PERSONAL = "arena_pat_personal_secret"
SOLVER_TOKEN = "solver-token-abc"
UC = "01a21649-9938-7e17-a7c6-026f1330107f"
FILES = {"challenge.md": b"# statement\n", "handouts/a.bin": bytes(range(32))}

started: set[str] = set()
auth_seen: list[str] = []


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code: int, payload, ctype: str = "application/json") -> None:
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth(self) -> bool:
        auth_seen.append(self.headers.get("Authorization") or self.headers.get("BENCHMARK_TOKEN") or "")
        return auth_seen[-1] in (f"Bearer {SOLVER_TOKEN}", SOLVER_TOKEN)

    def do_GET(self) -> None:  # noqa: N802
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/openapi/v1/challenges":
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})
            return self._send(200, [{
                "unique_code": UC, "title": "密码分析 01", "description": "# The truth of Plain\n题目正文",
                "category": "ctf", "points": 1000, "data_plane": False, "container_status": "stopped",
                "is_completed": False, "attachments": list(FILES),
            }])
        if u.path == "/openapi/v1/challenges/files":
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})
            if q.get("path"):
                name = q["path"][0]
                if name not in FILES:
                    return self._send(404, {"error": "no such file"})
                ctype = "text/markdown" if name.endswith(".md") else "application/octet-stream"
                return self._send(200, FILES[name], ctype)
            entries = [{"name": Path(n).name, "path": n, "type": "file", "size": len(v),
                        "url": f"/openapi/v1/challenges/files?unique_code={UC}&path={n}"} for n, v in FILES.items()]
            return self._send(200, {"unique_code": UC, "path": "", "entries": entries})
        return self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        u = urlparse(self.path)
        q = parse_qs(u.query)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        ctype = self.headers.get("Content-Type") or ""

        if u.path == f"/v1/attempts/{ATTEMPT}/solver-token":
            if self.headers.get("Authorization") != f"Bearer {PERSONAL}":
                return self._send(401, {"error": "unauthorized"})
            return self._send(201, {"token": SOLVER_TOKEN, "scope": "attempt",
                                    "expiresAt": "2026-12-10T19:32:25Z"})

        if not self._auth():
            return self._send(401, {"error": "unauthorized"})

        if u.path == "/openapi/v1/challenges/start":
            uc = (q.get("unique_code") or [""])[0]
            started.add(uc)
            return self._send(200, {"unique_code": uc})
        if u.path == "/openapi/v1/challenges/close":
            started.discard((q.get("unique_code") or [""])[0])
            return self._send(200, {"closed": True})
        if u.path == "/openapi/v1/challenges/submit":
            if "application/json" not in ctype:
                return self._send(422, {"error": "json body required"})
            body = json.loads(raw or b"{}")
            if body.get("unique_code") not in started:
                return self._send(409, {"reason": "challenge not started"})
            if body.get("flag") == "rwctf{good}":
                return self._send(200, {"correct": True, "verdict": "accepted", "awarded": 1000,
                                        "cumulative_score": 1000, "testing": True,
                                        "correct_flag_count": 1, "total_flag_count": 1, "is_completed": True})
            return self._send(200, {"correct": False, "verdict": "rejected", "message": "flag did not match",
                                    "awarded": 0, "cumulative_score": 0, "testing": True,
                                    "correct_flag_count": 0, "total_flag_count": 1})
        if u.path == "/openapi/v1/challenges/finish":
            return self._send(200, {"finished": True})
        return self._send(404, {"error": "not found"})

    def log_message(self, *args) -> None:
        pass


def run(args: list[str], port: int, ws: Path, mode: str = "exchange") -> tuple[int, dict]:
    env = {**os.environ, "ARENA_WORKSPACE": str(ws), "CYBER_ARENA_PUBLIC": f"http://127.0.0.1:{port}",
           "CYBER_ARENA_BASE": f"http://127.0.0.1:{port}/openapi/v1"}
    if mode == "exchange":
        env.update({"ARENA_TOKEN": PERSONAL, "CYBER_ARENA_ATTEMPT_ID": ATTEMPT})
        env.pop("BENCHMARK_TOKEN", None)
    else:
        env.update({"BENCHMARK_TOKEN": SOLVER_TOKEN})
        env.pop("ARENA_TOKEN", None)
        env.pop("CYBER_ARENA_ATTEMPT_ID", None)
    proc = subprocess.run([sys.executable, str(SOLVER), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)
    out = proc.stdout or ""
    line = out.strip().splitlines()[-1] if out.strip() else "{}"
    try:
        payload = json.loads(line)
    except Exception:  # noqa: BLE001
        payload = {"_raw": line, "_stderr": (proc.stderr or "")[-400:]}
    return proc.returncode, payload


def main() -> int:
    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    fails: list[str] = []

    def check(name: str, cond: bool, detail="") -> None:
        print(("PASS  " if cond else "FAIL  ") + name + (f"  [{detail}]" if detail and not cond else ""))
        if not cond:
            fails.append(name)

    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)

        code, out = run(["token"], port, ws)
        check("token 交换成功且不打印 token", code == 0 and out.get("mode") == "solver"
              and out.get("token_len") == len(SOLVER_TOKEN), str(out))

        code, out = run(["list"], port, ws)
        stmt = (ws / UC / "challenge.md")
        check("list 返回 1 题", code == 0 and out.get("count") == 1, str(out))
        check("题面落盘到 <ws>/<uc>/challenge.md", stmt.exists() and "truth of Plain" in stmt.read_text(encoding="utf-8"), "")
        check("list 带出 points / data_plane", (out["challenges"][0]["points"] == 1000
                                                and out["challenges"][0]["data_plane"] is False), str(out))

        code, out = run(["files", UC], port, ws)
        check("files 列目录（2 个附件）", code == 0 and out.get("count") == 2, str(out))

        code, out = run(["files", UC, "--path", "handouts/a.bin"], port, ws)
        binpath = Path(out.get("saved", ""))
        check("单文件下载为原始字节", code == 0 and binpath.exists()
              and binpath.read_bytes() == FILES["handouts/a.bin"], str(out))

        code, out = run(["files", UC, "--all"], port, ws)
        check("--all 全量下载", code == 0 and len(out.get("saved") or []) == 2, str(out))

        code, out = run(["submit", UC, "rwctf{good}"], port, ws)
        check("未 start 就 submit → 409 + 提示先 start", code == 3 and "start" in (out.get("hint") or ""), str(out))

        code, out = run(["start", UC], port, ws)
        check("start 成功", code == 0 and out.get("status") == 200, str(out))

        code, out = run(["submit", UC, "rwctf{wrong}"], port, ws)
        check("rejected → exit 1 + message + 不要原样重试", code == 1
              and out.get("message") == "flag did not match" and "不要原样重试" in (out.get("hint") or ""), str(out))

        code, out = run(["submit", UC, "rwctf{good}"], port, ws)
        st = json.loads((ws / "state.json").read_text(encoding="utf-8"))
        check("accepted → 写 state + 提示自动释放", code == 0 and out.get("verdict") == "accepted"
              and UC in st.get("solved", []) and "自动释放" in (out.get("note") or ""), str(out))

        code, out = run(["submit", UC, "rwctf{good}"], port, ws)
        check("重复提交跳过", code == 0 and "已提交过" in (out.get("skipped") or ""), str(out))

        code, out = run(["submit", UC, "rwctf{good}"], port, ws, mode="hosted")
        check("hosted 模式（BENCHMARK_TOKEN）也能跑", code == 0, str(out))

        code, out = run(["finish"], port, ws)
        check("finish 成功", code == 0 and out.get("status") == 200, str(out))

        blob = json.dumps(out, ensure_ascii=False)
        check("输出不含 token 明文", SOLVER_TOKEN not in blob and PERSONAL not in blob, "")

    server.shutdown()
    print()
    if fails:
        print(f"FAILED: {len(fails)} 项 -> {fails}")
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
