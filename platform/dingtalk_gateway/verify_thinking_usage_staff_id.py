#!/usr/bin/env python3
"""离线验证：记录思考消耗时 sender_staff_id 已贯通到内部实现。"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

RUNNER = Path(__file__).resolve().parent / "cursor_runner.py"
NEEDED = {
    "run_agent_prompt": ("sender_staff_id", "run_id_hint"),
    "run_agent_prompt_streaming": ("sender_staff_id", "run_id_hint"),
    "_run_agent_prompt_impl": ("sender_staff_id", "run_id_hint", "sender_name"),
    "_consume_run_stream": ("sender_staff_id", "run_id_hint", "sender_name"),
}


def _arg_names(node: ast.FunctionDef) -> set[str]:
    args = node.args
    names = [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
    if args.vararg:
        names.append(args.vararg.arg)
    if args.kwarg:
        names.append(args.kwarg.arg)
    return set(names)


def _used_names(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def main() -> int:
    tree = ast.parse(RUNNER.read_text(encoding="utf-8"), filename=str(RUNNER))
    found: dict[str, ast.FunctionDef] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in NEEDED:
            found[node.name] = node

    missing_fn = [name for name in NEEDED if name not in found]
    if missing_fn:
        print(f"[FAIL] 未找到函数: {', '.join(missing_fn)}", file=sys.stderr)
        return 1

    for name, required in NEEDED.items():
        fn = found[name]
        params = _arg_names(fn)
        missing = [item for item in required if item not in params]
        if missing:
            print(f"[FAIL] {name} 缺少参数: {', '.join(missing)}", file=sys.stderr)
            return 1
        used = _used_names(fn)
        unbound = [item for item in required if item in used and item not in params]
        if unbound:
            print(f"[FAIL] {name} 使用了未定义名: {', '.join(unbound)}", file=sys.stderr)
            return 1

    print("[PASS] thinking usage staff id wired")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
