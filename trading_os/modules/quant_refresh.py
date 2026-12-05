"""QUANT 重算流水线：八因子 → 因子天气 → 综合看板。逐步子进程，避免并行把机器打满。"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

from trading_os.paths import ROOT

StatusCb = Callable[[str], None]
StepCb = Callable[[int, str, str], None]  # index, step_name, detail

# 流水线步骤名（与 ProgressSplash 对齐；最后一项「完成」由 UI 填）
PIPELINE_STEP_NAMES = ("八因子矩阵", "因子天气", "综合看板")


def _resolve_path(raw: str) -> Path | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    p = Path(raw)
    if not p.is_absolute():
        p = (ROOT / p).resolve()
    return p if p.is_file() else None


def resolve_build_script(apps: dict) -> Path | None:
    p = _resolve_path(apps.get("quant_build") or "")
    if p:
        return p
    projects = apps.get("indicator_projects") or []
    if projects:
        html = Path(projects[0].get("path") or "")
        if not html.is_absolute():
            html = (ROOT / html).resolve()
        for cand in (html.parent.parent / "build_dashboard.py", html.parent / "build_dashboard.py"):
            if cand.is_file():
                return cand
    return None


def resolve_factor_script(apps: dict) -> Path | None:
    p = _resolve_path(apps.get("quant_factor") or "")
    if p:
        return p
    cand = ROOT.parent / "02_策略项目" / "各种量化基本面看板" / "数据获取.py"
    return cand if cand.is_file() else None


def resolve_weather_script(apps: dict) -> Path | None:
    p = _resolve_path(apps.get("quant_weather") or "")
    if p:
        return p
    cand = ROOT.parent / "02_策略项目" / "各种量化基本面看板" / "因子看板.py"
    return cand if cand.is_file() else None


def resolve_quant_python(apps: dict) -> str:
    py = (apps.get("quant_python") or "").strip()
    if py and Path(py).is_file():
        return py
    return sys.executable


def resolve_data_python(apps: dict) -> str:
    py = (apps.get("data_python") or "").strip()
    if py and Path(py).is_file():
        return py
    return resolve_quant_python(apps)


def _interesting_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    prefixes = (
        "▶",
        "✅",
        "🎉",
        "⏳",
        "📖",
        "⚙️",
        "📊",
        "  OK",
        "  asof",
        "  PE",
        "  价格",
        "  FAIL",
        "=",
    )
    if s.startswith(prefixes):
        return True
    # 进度行（\r 刷新）
    if "[本地数据装载进度]" in s or "[因子精炼进度]" in s or "%" in s[:40]:
        return True
    # 市场状态看板更新
    if s.startswith(("===", "OK ", "FAIL", "TX ", "saved ", "  OK", "  fetch", "  rets", "  使用")):
        return True
    return False


def _run_one_script(
    py: str,
    script: Path,
    *,
    on_status: StatusCb | None = None,
    timeout_sec: int = 3600,
    pump=None,
) -> tuple[bool, str]:
    """跑单个脚本；cwd=脚本目录。返回 (ok, last_message)。"""

    def say(msg: str) -> None:
        if on_status:
            try:
                on_status(msg)
            except Exception:
                pass

    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    # Windows 默认 GBK，脚本里的 ⏳/▶/✅ 会炸；强制子进程 UTF-8
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env.pop("PYTHONPATH", None)

    say(f"{script.name} · 启动 ({Path(py).name})")
    try:
        proc = subprocess.Popen(
            [py, "-u", str(script)],
            cwd=str(script.parent),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as e:  # noqa: BLE001
        return False, f"启动失败：{e}"

    last = ""
    buf = ""
    deadline = time.monotonic() + max(int(timeout_sec), 60)
    try:
        assert proc.stdout is not None
        while True:
            if time.monotonic() > deadline:
                try:
                    proc.kill()
                except Exception:
                    pass
                return False, f"超时（>{timeout_sec}s）"

            # 按块读：兼容 \r 进度条（readline 会一直等到 \n）
            piece = proc.stdout.read(256)
            if piece:
                buf += piece
                while True:
                    # 优先按 \r / \n 切段
                    cut_r = buf.find("\r")
                    cut_n = buf.find("\n")
                    if cut_r < 0 and cut_n < 0:
                        break
                    if cut_r >= 0 and (cut_n < 0 or cut_r < cut_n):
                        chunk, buf = buf[:cut_r], buf[cut_r + 1 :]
                    else:
                        chunk, buf = buf[:cut_n], buf[cut_n + 1 :]
                    chunk = chunk.strip()
                    if not chunk:
                        continue
                    last = chunk
                    if _interesting_line(chunk):
                        say(chunk[:100])
            elif proc.poll() is not None:
                # 排空残余
                rest = buf.strip()
                if rest:
                    last = rest
                    if _interesting_line(rest):
                        say(rest[:100])
                break
            else:
                time.sleep(0.05)

            if pump:
                try:
                    pump()
                except Exception:
                    pass

        code = proc.wait(timeout=30)
    except Exception as e:  # noqa: BLE001
        try:
            proc.kill()
        except Exception:
            pass
        return False, f"中断：{e}"

    if code != 0:
        return False, f"退出码 {code}" + (f"：{last}" if last else "")
    return True, last or f"{script.name} 完成"


def pipeline_steps(apps: dict) -> list[tuple[str, Path, str]]:
    """默认综合看板：[(显示名, 脚本, python), ...]。"""
    factor = resolve_factor_script(apps)
    weather = resolve_weather_script(apps)
    build = resolve_build_script(apps)
    data_py = resolve_data_python(apps)
    quant_py = resolve_quant_python(apps)
    # 八因子：只要 pandas/numpy → tos_data
    # 因子天气要 matplotlib 画 PNG → tos_quant（tos_data 未装）
    # 综合看板：xgb/akshare → tos_quant
    steps: list[tuple[str, Path | None, str]] = [
        ("八因子矩阵", factor, data_py),
        ("因子天气", weather, quant_py),
        ("综合看板", build, quant_py),
    ]
    return steps  # type: ignore[return-value]


def project_pipeline_steps(apps: dict, project: dict | None) -> list[tuple[str, Path | None, str]]:
    """
    按 indicator_projects 条目组装流水线。
    若项目声明 update_script，则单步；否则走默认综合看板三步。
    """
    data_py = resolve_data_python(apps)
    quant_py = resolve_quant_python(apps)
    if not project:
        return pipeline_steps(apps)  # type: ignore[return-value]

    upd = (project.get("update_script") or "").strip()
    if upd:
        script = _resolve_path(upd)
        py_key = (project.get("update_python") or "data").strip().lower()
        py = data_py if py_key == "data" else quant_py
        name = project.get("update_step_name") or project.get("name") or "更新看板"
        return [(name, script, py)]

    # 兼容旧：无 update_script 的项目 = 综合看板流水线
    return pipeline_steps(apps)  # type: ignore[return-value]


def run_pipeline(
    apps: dict,
    *,
    on_status: StatusCb | None = None,
    on_step: StepCb | None = None,
    pump=None,
    timeout_sec: int = 3600,
    project: dict | None = None,
) -> tuple[bool, str]:
    """
    逐步串行重算。
    project 传入时走该项目的 update_script / 或默认三步。
    on_step(index, name, detail)；index 0-based。
    """
    steps = project_pipeline_steps(apps, project)
    last = ""
    for i, (name, script, py) in enumerate(steps):
        if script is None:
            return False, f"未找到「{name}」脚本（检查 apps.yaml）"

        def say(msg: str, _i=i, _n=name) -> None:
            if on_step:
                try:
                    on_step(_i, _n, msg)
                except Exception:
                    pass
            if on_status:
                try:
                    on_status(f"{_n} · {msg}")
                except Exception:
                    pass

        say("开始…")
        if i > 0:
            time.sleep(1.0)
            if pump:
                try:
                    pump()
                except Exception:
                    pass

        ok, last = _run_one_script(
            py,
            script,
            on_status=say,
            timeout_sec=timeout_sec,
            pump=pump,
        )
        if not ok:
            return False, f"{name}失败：{last}"
        say(last or "完成")

    return True, last or "看板已重算"


def run_build(
    apps: dict,
    *,
    on_status=None,
    timeout_sec: int = 1800,
) -> tuple[bool, str]:
    """兼容旧调用：整条流水线。"""
    return run_pipeline(apps, on_status=on_status, timeout_sec=timeout_sec)
