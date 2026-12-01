"""Command-line interface of the project.

    python3 -B -m src.cli bootstrap [--refresh-wheels]
    python3 -B -m src.cli run <phase> [--mode live|replay] [--max-seconds 150]
    python3 -B -m src.cli status
    python3 -B -m src.cli validate <phase> [--mode replay]
    python3 -B -m src.cli run-all [--mode replay] [--max-seconds 150]
    python3 -B -m src.cli git-sync [--message TEXT]
    python3 -B -m src.cli export-human-sample | import-human-ratings
    python3 -B -m src.cli dashboard [--port 8501]

Every command except `bootstrap` re-runs itself inside the project virtual environment, rebuilding
it first if it is missing. Exit codes: 0 done, 10 call again, 20 waiting for batches, 1 failed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="src.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bootstrap")
    b.add_argument("--refresh-wheels", action="store_true")
    r = sub.add_parser("run")
    r.add_argument("phase", type=int)
    r.add_argument("--mode", default="live", choices=["live", "replay", "dry"])
    r.add_argument("--max-seconds", type=float, default=150)
    sub.add_parser("status")
    v = sub.add_parser("validate")
    v.add_argument("phase", type=int)
    v.add_argument("--mode", default="replay", choices=["live", "replay"])
    ra = sub.add_parser("run-all")
    ra.add_argument("--mode", default="live", choices=["live", "replay"])
    ra.add_argument("--max-seconds", type=float, default=150)
    g = sub.add_parser("git-sync")
    g.add_argument("--message", default=None)
    sub.add_parser("git-pending")
    sub.add_parser("export-human-sample")
    sub.add_parser("import-human-ratings")
    sub.add_parser("memoria")
    d = sub.add_parser("dashboard")
    d.add_argument("--port", type=int, default=8501)
    return p


def cmd_run(phase: int, mode: str, max_seconds: float) -> int:
    from src import guards
    from src.phases import get_steps
    from src.runner import run_phase

    for earlier in range(0, phase):
        if not guards.gate_ok(earlier):
            print(f"phase {phase} cannot start: gate {earlier} is not pass/degraded")
            return 1
    os.environ["CAS_MODE"] = mode
    code = run_phase(phase, get_steps(phase), mode=mode, max_seconds=max_seconds)
    print(json.dumps({"phase": phase, "exit": code}))
    return code


def cmd_status() -> dict:
    from src import guards
    from src.io_safe import read_json
    from src.runner import load_state
    from src.report.memoria import spend_by_provider
    from src import config

    gates = {p: guards.gate_status(p) for p in range(0, 11)}
    cur = guards.current_phase()
    st = load_state(cur) if cur <= 10 else {}
    steps = {k: v.get("status") for k, v in (st.get("steps") or {}).items()}
    pending = read_json(config.path("results", "state", "git_pending.json"), {}) or {}
    out = {"current_phase": cur, "gates": gates, "steps": steps, "stopped": st.get("stopped"),
           "spend_usd": spend_by_provider(), "git_pending": pending.get("count")}
    print(json.dumps(out, indent=2))
    return out


def cmd_validate(phase: int, mode: str) -> int:
    from src.phases.common import run_pytest, verify_manifest
    from src.guards import gate_status

    os.environ["CAS_MODE"] = mode
    tests = run_pytest(phase, None, mode)
    failed = [k for k, v in tests.items() if v["outcome"] == "failed"]
    stale = verify_manifest(phase)
    ok = not failed and not stale and gate_status(phase) in ("pass", "degraded")
    print(json.dumps({"phase": phase, "mode": mode, "tests": len(tests), "failed": failed,
                      "manifest_mismatch": stale, "ok": ok}, indent=2))
    return 0 if ok else 1


def cmd_run_all(mode: str, max_seconds: float) -> int:
    import time

    from src import guards
    from src.phases import IMPLEMENTED

    t0 = time.time()
    for phase in sorted(IMPLEMENTED):
        if guards.gate_ok(phase) and mode == "live":
            continue
        left = max_seconds - (time.time() - t0)
        if left <= 5:
            return 10
        code = cmd_run(phase, mode, left)
        if code != 0:
            return code
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    args = _parser().parse_args(argv)
    from src import config, env

    if args.cmd == "bootstrap":
        return env.refresh_wheels() if args.refresh_wheels else env.bootstrap()
    env.ensure_venv_and_reexec(argv)
    config.load_env()
    if args.cmd == "run":
        return cmd_run(args.phase, args.mode, args.max_seconds)
    if args.cmd == "status":
        cmd_status()
        return 0
    if args.cmd == "validate":
        return cmd_validate(args.phase, args.mode)
    if args.cmd == "run-all":
        return cmd_run_all(args.mode, args.max_seconds)
    if args.cmd == "git-pending":
        from src.gitsync import record_pending

        print(json.dumps({"count": record_pending()["count"]}))
        return 0
    if args.cmd == "git-sync":
        from src.gitsync import sync

        msg = args.message or default_commit_message()
        res = sync(msg)
        print(json.dumps(res, indent=2))
        return 0 if res.get("committed") or res.get("head") else 1
    if args.cmd == "memoria":
        from src.report import memoria

        print(json.dumps(memoria.build(), indent=2))
        return 0
    if args.cmd == "export-human-sample":
        from src.human import export_sample

        return export_sample()
    if args.cmd == "import-human-ratings":
        from src.human import import_ratings

        return import_ratings()
    if args.cmd == "dashboard":
        import subprocess

        app = config.path("dashboard", "app.py")
        return subprocess.call([sys.executable, "-m", "streamlit", "run", str(app), "--server.port", str(args.port),
                                "--browser.gatherUsageStats", "false"], cwd=str(config.project_root()))
    return 1


def default_commit_message() -> str:
    from src import guards
    from src.runner import load_state

    cur = guards.current_phase()
    lines = []
    for p in range(0, 11):
        s = guards.gate_status(p)
        if s:
            lines.append(f"Phase {p} gate: {s}")
    if cur <= 10:
        st = load_state(cur)
        done = [k for k, v in (st.get("steps") or {}).items() if v.get("status") == "done"]
        waiting = [k for k, v in (st.get("steps") or {}).items() if v.get("status") == "waiting_batch"]
        head = f"Phase {cur}: {len(done)} steps done" + (f", waiting for batches ({', '.join(waiting)})" if waiting else "")
    else:
        head = "All phases complete"
    return head + "\n\n" + "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
