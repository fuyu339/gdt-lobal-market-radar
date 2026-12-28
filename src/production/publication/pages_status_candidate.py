"""Build a status-only public Pages artifact. No market/report inputs or I/O."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile

NAME = "gdt-public-status-only"
STATUS = {
    "schema": "GDT_PUBLIC_STATUS_ONLY_V1",
    "scope": "STATIC_STATUS_ONLY_NO_MARKET_INPUTS",
    "actual_market_report": "NOT_RUN",
    "market_publication_rights": "NOT_ESTABLISHED",
    "actual_hosted_visibility": "NOT_VERIFIED",
    "ranking": "NOT_RUN",
    "status": "NO_MARKET_REPORT_PUBLISHED",
}
HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>全球关键位置雷达｜公开运行状态</title></head>
<body><h1>全球关键位置雷达｜公开运行状态</h1>
<p>尚未发布真实行情报告。公开许可未完成核验；不显示行情、信号、评分、价格或候选榜。</p>
<p>此页仅为状态说明，不是08:30日报或云端生产验收。</p>
</body></html>
"""


def _write(path, content):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())


def build(output: Path):
    # Exact fixed output name, a new directory and physically resolved parent;
    # do not accept symlinked destinations, overwrite, or enumerate a source
    # report. Render only fixed, non-data status content.
    output = Path(output)
    parent = output.parent
    if (output.name != NAME or not parent.is_absolute() or
        parent.resolve() != parent or not parent.is_dir() or
        output.exists() or output.is_symlink()):
        raise ValueError("STATUS_ONLY_OUTPUT_BOUNDARY")
    staging = Path(tempfile.mkdtemp(prefix=".gdt-status-", dir=parent))
    try:
        _write(staging / "index.html", HTML.encode("utf-8"))
        _write(staging / "status.json", (json.dumps(STATUS, sort_keys=True, indent=2) + "\n").encode())
        # Reserve destination exclusively. Status is not a daily report.
        output.mkdir(mode=0o700)
        for name in ("index.html", "status.json"):
            os.link(staging/name, output/name)
        if set(p.name for p in output.iterdir()) != {"index.html", "status.json"}:
            raise ValueError("STATUS_ONLY_FILE_SET")
        for name in ("index.html", "status.json"):
            (staging/name).unlink()
    finally:
        shutil.rmtree(staging)
    verify(output)
    return dict(STATUS, local_artifact="BUILT_AND_VERIFIED_NOT_DEPLOYED")


def verify(output: Path):
    output = Path(output)
    if (output.name != NAME or not output.is_absolute() or output.resolve() != output
        or not output.is_dir() or set(p.name for p in output.iterdir()) != {"index.html", "status.json"}):
        raise ValueError("STATUS_ONLY_FILE_SET")
    expected = {
        "index.html": HTML.encode("utf-8"),
        "status.json": (json.dumps(STATUS, sort_keys=True, indent=2) + "\n").encode(),
    }
    for name, content in expected.items():
        p = output/name
        if p.is_symlink() or not p.is_file() or p.stat().st_nlink != 1 or p.stat().st_size != len(content) or p.read_bytes() != content:
            raise ValueError("STATUS_ONLY_CONTENT_NOT_EXACT")
    return dict(STATUS, local_artifact="VERIFIED_NOT_DEPLOYED")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=("build", "verify"))
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        result = (build if a.operation == "build" else verify)(a.output)
    except (ValueError, OSError):
        print('{"status":"STATUS_ONLY_ARTIFACT_BLOCKED"}')
        return 3
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
