"""Download the Customer Support Tickets dataset at its pinned revision and verify every file.

The file list, the revision and the SHA-256 checksums come from
`data/raw/customer-support-tickets/SOURCE.md`. Files that are already present and valid are
skipped; a file is only written when it is missing.
"""
from __future__ import annotations

import re
import urllib.request
from pathlib import Path

from src import config
from src.io_safe import scratch_dir, write_new

RAW_DIR = ("data", "raw", "customer-support-tickets")
REPO = "Tobi-Bueck/customer-support-tickets"


def source_spec() -> dict:
    text = config.path(*RAW_DIR, "SOURCE.md").read_text(encoding="utf-8")
    rev = re.search(r"\*\*Revision \(commit\):\*\*\s*([0-9a-f]{40})", text)
    files = {}
    for m in re.finditer(r"^\|\s*([\w.\-]+\.(?:csv|md))\s*\|.*\|\s*([0-9a-f]{64})\s*\|\s*$", text, re.M):
        files[m.group(1)] = m.group(2)
    if not rev or not files:
        raise ValueError("SOURCE.md does not contain the revision and the file checksums")
    return {"revision": rev.group(1), "files": files}


def verify() -> dict[str, dict]:
    spec = source_spec()
    out = {}
    for name, sha in spec["files"].items():
        p = config.path(*RAW_DIR, name)
        ok = p.exists() and config.sha256_file(p) == sha
        out[name] = {"present": p.exists(), "sha256_ok": ok, "bytes": p.stat().st_size if p.exists() else 0}
    return out


def download(force_check: bool = True) -> dict[str, dict]:
    spec = source_spec()
    status = verify()
    for name, sha in spec["files"].items():
        if status[name]["sha256_ok"]:
            continue
        p = config.path(*RAW_DIR, name)
        if p.exists():
            raise ValueError(f"{name} is present but its SHA-256 does not match SOURCE.md (raw files are read-only)")
        url = f"https://huggingface.co/datasets/{REPO}/resolve/{spec['revision']}/{name}"
        tmp = scratch_dir("download") / name
        with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as fh:  # noqa: S310
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                fh.write(b)
        if config.sha256_file(tmp) != sha:
            raise ValueError(f"downloaded {name} does not match its SHA-256")
        write_new(p, tmp.read_bytes())
    return verify()


if __name__ == "__main__":
    import json

    print(json.dumps(download(), indent=2))
