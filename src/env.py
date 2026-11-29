"""Virtual environment management (standard library only).

The virtual environment lives in the VM home (`~/venvs/cas`), outside the project folder, because
the VM home is erased after each session; when the home filesystem has too little free space it
lives in a per-user directory of the VM's temporary filesystem instead (`config.venv_dir`). It is rebuilt at the start of a session from the
wheelhouse of pinned packages kept in the project folder (`vendor/wheels/`), installed offline
(about 30 seconds). The environment hash covers `requirements.txt` and the Python version; every
CLI call checks it and rebuilds the environment when it is missing.

Each shell call on the PC lasts at most 180 seconds and a background process does not outlive its
call, so long work is split into time-boxed, resumable calls: `bootstrap` installs packages in
groups until its time budget is used and returns 10 ("call again") until the environment is ready.
"""
from __future__ import annotations

import concurrent.futures as cf
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from src import config

EXIT_DONE, EXIT_AGAIN, EXIT_FAILED = 0, 10, 1
TIME_BUDGET = 140.0
GROUP = 12


def env_hash() -> str:
    req = config.path("requirements.txt").read_bytes()
    pyv = f"{sys.version_info.major}.{sys.version_info.minor}"
    return hashlib.sha256(req + pyv.encode()).hexdigest()[:16]


def venv_python() -> Path:
    return config.venv_dir() / "bin" / "python"


def hash_file() -> Path:
    return config.venv_dir() / ".cas_env_hash"


def env_ready() -> bool:
    return venv_python().exists() and hash_file().exists() and hash_file().read_text().strip() == env_hash()


def in_venv() -> bool:
    return Path(sys.prefix).resolve() == config.venv_dir().resolve()


def pinned() -> list[str]:
    out = []
    for line in config.path("requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            out.append(line)
    return out


def _norm(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def _installed() -> dict[str, str]:
    res = subprocess.run([str(venv_python()), "-m", "pip", "list", "--format=json", "--disable-pip-version-check"],
                         capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        return {}
    return {_norm(d["name"]): d["version"] for d in json.loads(res.stdout or "[]")}


def bootstrap(time_budget: float = TIME_BUDGET) -> int:
    """0 = environment ready; 10 = partly installed (call again); 1 = failed."""
    if env_ready():
        return EXIT_DONE
    t0 = time.time()
    wheels = config.path("vendor", "wheels")
    if not wheels.exists() or not any(wheels.glob("*.whl")):
        print("bootstrap: vendor/wheels/ is empty; run `bootstrap --refresh-wheels` (needs network)")
        return EXIT_FAILED
    venv = config.venv_dir()
    pip_ok = venv_python().exists() and subprocess.run(
        [str(venv_python()), "-m", "pip", "--version"], capture_output=True).returncode == 0
    if not pip_ok:
        subprocess.run([sys.executable, "-m", "venv", "--clear", str(venv)], check=True, timeout=120,
                       env=config.tool_env())
        (venv / ".cas_location").write_text("chosen\n")
        pip_wheel = sorted(wheels.glob("pip-*.whl"))
        if pip_wheel:
            subprocess.run([str(venv_python()), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                            "--no-index", "--find-links", str(wheels), pip_wheel[-1].name.split("-")[0] + "=="
                            + pip_wheel[-1].name.split("-")[1]], check=True, timeout=120,
                           env=config.tool_env())
    have = _installed()
    todo = [r for r in pinned() if have.get(_norm(r.split("==")[0])) != r.split("==")[1]]
    while todo:
        if time.time() - t0 > time_budget:
            print(f"bootstrap: {len(todo)} packages left; call again")
            return EXIT_AGAIN
        group, todo = todo[:GROUP], todo[GROUP:]
        res = subprocess.run([str(venv_python()), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                              "--no-deps", "--no-index", "--find-links", str(wheels), *group],
                             capture_output=True, text=True, timeout=170, env=config.tool_env())
        if res.returncode != 0:
            print("bootstrap: install failed:", res.stderr[-1500:])
            return EXIT_FAILED
    hash_file().write_text(env_hash() + "\n")
    print(f"bootstrap: environment ready ({len(pinned())} packages, {time.time() - t0:.0f} s)")
    return EXIT_DONE


def refresh_wheels(time_budget: float = TIME_BUDGET) -> int:
    """Resolve requirements.in for this Python, pin requirements.txt and fill vendor/wheels/ (needs network)."""
    t0 = time.time()
    work = config.scratch_root() / "wheels"
    work.mkdir(parents=True, exist_ok=True)
    report = work / "report.json"
    if not report.exists():
        subprocess.run([sys.executable, "-m", "pip", "install", "--dry-run", "--ignore-installed", "--quiet",
                        "--report", str(report), "-r", str(config.path("requirements.in"))], check=True, timeout=170)
    items = json.loads(report.read_text())["install"]
    lines = ["# Full pinned set resolved from requirements.in for Python "
             f"{sys.version_info.major}.{sys.version_info.minor} (installed offline from vendor/wheels/)."]
    lines += [f"{it['metadata']['name']}=={it['metadata']['version']}"
              for it in sorted(items, key=lambda x: x["metadata"]["name"].lower())]
    from src.io_safe import overwrite_in_place, write_json

    overwrite_in_place(config.path("requirements.txt"), "\n".join(lines) + "\n")
    index = []
    for it in items:
        di = it["download_info"]
        h = ((di.get("archive_info") or {}).get("hashes") or {}).get("sha256", "")
        index.append({"name": it["metadata"]["name"], "version": it["metadata"]["version"], "url": di["url"],
                      "file": di["url"].rsplit("/", 1)[-1], "sha256": h})
    write_json(config.path("vendor", "wheel_index.json"), index)
    wheels = config.path("vendor", "wheels")
    wheels.mkdir(parents=True, exist_ok=True)

    def fetch(u: dict) -> str:
        dst = work / u["file"]
        if not (dst.exists() and hashlib.sha256(dst.read_bytes()).hexdigest() == u["sha256"]):
            with urllib.request.urlopen(u["url"], timeout=150) as r:  # noqa: S310
                dst.write_bytes(r.read())
        if hashlib.sha256(dst.read_bytes()).hexdigest() != u["sha256"]:
            raise ValueError(f"hash mismatch for {u['file']}")
        return u["file"]

    with cf.ThreadPoolExecutor(8) as ex:
        files = list(ex.map(fetch, index))
    for f in files:
        if f.endswith(".tar.gz"):
            subprocess.run([sys.executable, "-m", "pip", "wheel", "-q", "--no-deps", "--no-build-isolation",
                            "-w", str(work), str(work / f)], check=True, timeout=170)
    subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "-d", str(work), "pip==25.3"],
                   check=True, timeout=120)
    for whl in work.glob("*.whl"):
        target = wheels / whl.name
        if not target.exists():
            target.write_bytes(whl.read_bytes())
        if time.time() - t0 > time_budget:
            print("refresh-wheels: copy not finished; call again")
            return EXIT_AGAIN
    print(f"refresh-wheels: {len(list(wheels.glob('*.whl')))} wheels in vendor/wheels/")
    return EXIT_DONE


def ensure_venv_and_reexec(argv: list[str]) -> None:
    """Re-run the CLI inside the project virtual environment (bootstrapping it if needed)."""
    if in_venv():
        return
    if not env_ready():
        code = bootstrap()
        if code != EXIT_DONE:
            sys.exit(code)
    env = config.tool_env()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.setdefault("CAS_PROJECT_ROOT", str(config.project_root()))
    os.execve(str(venv_python()), [str(venv_python()), "-B", "-m", "src.cli", *argv], env)


def describe() -> dict:
    return {"python": platform.python_version(), "env_hash": env_hash(), "venv": str(config.venv_dir()),
            "platform": platform.system()}
