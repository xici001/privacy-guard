"""构建后在隔离目录静默解压 payload 并做冒烟验证（不写注册表、不建快捷方式）。"""

from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAYLOAD = ROOT / "dist" / "inst" / "_build" / "payload.zip"
TARGET = Path(os.environ.get("TEMP", ".")) / "pg_smoke"


def main() -> int:
    if not PAYLOAD.exists():
        print(f"缺少 {PAYLOAD}")
        return 1
    import shutil

    shutil.rmtree(TARGET, ignore_errors=True)
    TARGET.mkdir(parents=True)
    with zipfile.ZipFile(PAYLOAD) as zf:
        zf.extractall(TARGET)
    exe = TARGET / "PrivacyGuard.exe"
    print(f"已解压到 {TARGET}，exe {exe.stat().st_size / 1048576:.1f} MB")

    proc = subprocess.run([str(exe), "--check"], cwd=str(TARGET), capture_output=True, text=True, timeout=180)
    report = TARGET / "check_report.txt"
    text = report.read_text(encoding="utf-8") if report.exists() else proc.stdout
    print(text)
    ok = "[FAIL]" not in text and "结论：环境可用" in text
    print("冒烟结果:", "通过" if ok else "失败")
    proc2 = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=120)
    print("版本:", proc2.stdout.strip() or proc2.stderr.strip())

    # 清理
    for p in (TARGET / "logs",):
        shutil.rmtree(p, ignore_errors=True)
    shutil.rmtree(TARGET, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
