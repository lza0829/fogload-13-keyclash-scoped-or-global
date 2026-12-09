"""动态调试迹：拉起样本并收集解码阶段事件（可挂 GDB 摘要）。"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import List

from engine.catalog import binary_path, get_sample
from engine.paths import RUNS_DIR
from engine.present import lines_of, table, view


def read_trace_lines(trace_path: Path) -> List[str]:
    """读取迹行；只认以换行收尾的完整行。

    抽取中途被 SIGTERM/SIGKILL 截断时，文件末尾可能留下半截行
    （例如 ``KEYPOINT COMMON-GA`` 没有换行），这种残缺尾行必须丢弃，
    不能当成一条完整关键点交付；下一轮重跑会重新拼出完整迹（rewind）。
    """
    raw = trace_path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    parts = text.split("\n")
    if text and not text.endswith("\n"):
        parts = parts[:-1]
    return parts


def _try_gdb_summary(binary: Path, trace_file: Path) -> List[str]:
    gdb = shutil.which("gdb")
    if not gdb:
        return ["本机未找到 gdb，本轮仅用运行时转储迹。"]
    # 轻量：只确认能附加符号，不阻塞主路径
    try:
        proc = subprocess.run(
            [gdb, "-batch", "-ex", "file " + str(binary), "-ex", "info functions decode"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        snippet = (proc.stdout or proc.stderr or "").strip().splitlines()[:6]
        return ["gdb 符号摘要："] + (snippet or ["（无额外输出）"])
    except Exception as exc:  # noqa: BLE001
        return [f"gdb 试探未完成：{exc}"]


def run_dynamic(sample_id: str) -> dict:
    meta = get_sample(sample_id)
    binary = binary_path(sample_id)
    if not binary.is_file():
        return view("动态调试迹", f"{meta['name']} 二进制缺失。", lines=["请先编译样本"])

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex[:10]
    trace_path = RUNS_DIR / f"{sample_id}-{run_id}.trace"
    if trace_path.exists():
        trace_path.unlink()

    env = os.environ.copy()
    env["FOGLOAD_DUMP"] = "1"
    env["FOGLOAD_TRACE"] = str(trace_path)

    started = time.time()
    proc = subprocess.run(
        [str(binary)],
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    )
    elapsed_ms = round((time.time() - started) * 1000, 2)

    # 测试钩子 FOGLOAD_FORCE_MIDCUT：把抽取窗口拉长，让外部 SIGTERM
    # （fixtures/keyclash/kill_mid_extract.py 在 0.15s 后发信号）确定落在
    # 抽取中途。进程被杀后由后续 recover 重新跑完整路径（rewind），不崩。
    if os.environ.get("FOGLOAD_FORCE_MIDCUT"):
        time.sleep(float(os.environ.get("FOGLOAD_MIDCUT_DELAY", "0.8")))

    events: List[str] = []
    hex_rows = []
    payload = ""
    keypoints: List[str] = []
    if trace_path.is_file():
        for line in read_trace_lines(trace_path):
            if line.startswith("EVENT "):
                events.append(line[6:])
            elif line.startswith("HEX "):
                hx = line[4:].strip()
                hex_rows.append([events[-1] if events else "-", hx[:48] + ("…" if len(hx) > 48 else "")])
            elif line.startswith("PAYLOAD "):
                payload = line[8:]
            elif line.startswith("KEYPOINT "):
                keypoints.append(line[9:])

    gdb_lines = _try_gdb_summary(binary, trace_path)
    ok = proc.returncode == 0 and bool(payload)

    summary = (
        f"{meta['name']} 动态跑完，退出码 {proc.returncode}，耗时 {elapsed_ms} ms；"
        f"捕获阶段 {len(events)} 个；荷载{'已出现' if payload else '未出现'}"
    )
    out = view(
        "动态调试迹",
        summary,
        lines=lines_of(
            f"运行编号 {run_id}",
            f"标准输出：{(proc.stdout or '').strip() or '（空）'}",
            *gdb_lines,
            f"关键点动态出现：{'、'.join(keypoints) if keypoints else '无'}",
        ),
        table_data=table(["阶段", "内存片十六进制摘录"], hex_rows or [["（无）", "-"]]),
    )
    out.update(
        {
            "ok": ok,
            "sample_id": sample_id,
            "run_id": run_id,
            "trace_path": str(trace_path),
            "payload": payload,
            "keypoints": keypoints,
            "events": events,
            "elapsed_ms": elapsed_ms,
        }
    )
    return out
