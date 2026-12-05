from __future__ import annotations

import subprocess
from pathlib import Path


def launch_detached(exe: str) -> tuple[bool, str]:
    path = Path(exe)
    if not path.exists():
        return False, f"找不到程序：{exe}"
    try:
        subprocess.Popen(
            [str(path)],
            cwd=str(path.parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True, f"已启动：{path.name}"
    except OSError as e:
        return False, f"启动失败：{e}"
