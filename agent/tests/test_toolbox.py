#!/usr/bin/env python3
"""toolbox 自测：环境卡注入 + 三份文件存在 + 不许写打法。

跑法： python3 agent/tests/test_toolbox.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENT = HERE.parent
sys.path.insert(0, str(AGENT / "commander"))

# 打法关键词：出现在 toolbox 里说明有人又把"顺序建议"写进去了
TACTIC_WORDS = ("先扫端口", "然后打", "第一步应该", "建议先", "优先尝试", "打法如下")


def main() -> int:
    fails: list[str] = []

    def check(name: str, cond: bool, detail="") -> None:
        print(("PASS  " if cond else "FAIL  ") + name + (f"  [{detail}]" if detail and not cond else ""))
        if not cond:
            fails.append(name)

    os.environ.setdefault("ARENA_WORKSPACE", tempfile.mkdtemp())
    import worker  # noqa: E402

    box = Path(worker.TOOLBOX_DIR)
    for f in ("ENVIRONMENT.md", "inventory.md", "limits.md"):
        check(f"存在 {f}", (box / f).exists())

    card = worker.environment_card()
    check("环境卡非空", bool(card.strip()), repr(card[:40]))
    check("环境卡 ≤ 20 行", len(card.strip().splitlines()) <= 20, str(len(card.strip().splitlines())))
    check("环境卡点名了缺失工具", "nmap" in card and "没有" in card, card[:120])
    check("环境卡给了手册路径", "toolbox" in card, card[:120])

    inv = (box / "inventory.md").read_text(encoding="utf-8")
    for tool in ("pwntools", "gdb", "curl", "jq", "tmux", "z3"):
        check(f"清单写了 {tool}", tool in inv)
    check("清单带版本号", "4.15.1" in inv and "13.1" in inv, "")

    mission = worker.build_mission({"name": "w1", "challenge": "uc-x", "budget": 60}, "uc-x")
    check("任务书注入环境卡", "环境卡" in mission and "pwntools" in mission, mission[:120])

    for f in ("ENVIRONMENT.md", "inventory.md", "limits.md"):
        text = (box / f).read_text(encoding="utf-8")
        hit = [w for w in TACTIC_WORDS if w in text]
        check(f"{f} 不含打法话术", not hit, str(hit))

    print()
    if fails:
        print(f"FAILED: {len(fails)} -> {fails}")
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
