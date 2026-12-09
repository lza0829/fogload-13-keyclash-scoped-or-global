"""跨样本关键点撞名：作用域裁决、双臂对拍与报表。

两条作用域纪律（由 fogload.topic.json 的 arms 声明、data/dial.json 选定）：

- ``keyclash_scoped``（样本内隔离）：关键点身份是 ``(样本编号, 关键点名字)``。
  同一个名字在两份样本里动态抽出时，可以并存为两条成功行；跨样本对读必须
  带上样本编号才算齐。
- ``keyclash_global_unique``（全局唯一）：关键点身份只有 ``名字``。
  同一撞名批次内按动态抽取的先后顺序先到先得；后抽出的同名行必须拒绝，
  或改写为失败行，不得与先抽出的同名行并存为两条成功行。

本模块只处理「关键点成功行集合」的作用域裁决与对拍报表。双会话并发迹
（twin race）、中途截断（midcut）等嵌套层成败不并入这里的报表。
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from engine.catalog import get_sample
from engine.dial_store import read_dial, write_dial
from engine.dynamic_trace import run_dynamic
from engine.paths import EXPECTED_DIR, BIN_DIR, RUNS_DIR
from engine.present import table, view

ARM_SCOPED = "keyclash_scoped"
ARM_GLOBAL = "keyclash_global_unique"

ARM_LABELS: Dict[str, str] = {
    ARM_SCOPED: "样本内隔离",
    ARM_GLOBAL: "全局唯一",
}
SCOPE_KIND: Dict[str, str] = {
    ARM_SCOPED: "sample",
    ARM_GLOBAL: "global",
}
SCOPE_RULE: Dict[str, str] = {
    ARM_SCOPED: (
        "关键点只在样本编号作用域内有效：身份=(样本编号, 名字)；"
        "跨样本同名可以并存为两条成功行，对读必须带样本编号才算齐。"
    ),
    ARM_GLOBAL: (
        "关键点全局唯一：身份=名字；批次内按动态抽取顺序先到先得，"
        "后抽出的同名必须拒绝或改写为失败，不得与先抽出的同名并存为两条成功。"
    ),
}

# 撞名批次注册表。baseline 是从不跨样本撞名的旧批次（alpha/beta），
# keyclash 是为本任务构造的跨样本同名批次（clash_a/clash_b）。
BATCHES: List[Dict[str, Any]] = [
    {
        "id": "baseline",
        "title": "晨雾×夜雾·无撞名批次",
        "samples": ["alpha", "beta"],
        "desc": "两份样本的关键点名字互不相交；任何作用域下成功行集合都必须一致，作用域纪律保持原样。",
    },
    {
        "id": "keyclash",
        "title": "跨样本同名·撞名批次",
        "samples": ["clash_a", "clash_b"],
        "desc": "两份样本运行时都动态抽出同一个关键点 COMMON-GATE，且乙样本的同名行抽取更晚。",
    },
]
BATCH_BY_ID = {b["id"]: b for b in BATCHES}
COLLISION_BATCH = "keyclash"
BASELINE_BATCH = "baseline"

# 进程内账本缓存：策略处理器对单次 bundle 做裁决时复用同一批抽取结果，
# 避免合取套件里每个环节重复拉起样本。多轮对拍与换臂重跑显式 force=True。
_LEDGER_CACHE: Dict[str, List[Dict[str, Any]]] = {}


def get_batch(batch_id: str) -> Dict[str, Any]:
    if batch_id not in BATCH_BY_ID:
        raise KeyError(batch_id)
    return BATCH_BY_ID[batch_id]


def batch_id_of_sample(sample_id: str) -> Optional[str]:
    for b in BATCHES:
        if sample_id in b["samples"]:
            return b["id"]
    return None


def collect_rows(batch_id: str, *, force: bool = False) -> List[Dict[str, Any]]:
    """跑批次内各样本的真实动态路径，收集带来源与抽取序的关键点行。

    每一行都是一次 ``run_dynamic`` 从样本二进制的 KEYPOINT 迹里抽出的，
    不接受报表侧硬编码的关键点字符串。
    """
    if not force and batch_id in _LEDGER_CACHE:
        return [dict(r) for r in _LEDGER_CACHE[batch_id]]

    batch = get_batch(batch_id)
    rows: List[Dict[str, Any]] = []
    seq = 0
    for sample_order, sid in enumerate(batch["samples"]):
        meta = get_sample(sid)
        dyn = run_dynamic(sid)
        for extract_index, name in enumerate(dyn.get("keypoints") or []):
            rows.append(
                {
                    "seq": seq,
                    "row_id": f"{sid}#{extract_index}",
                    "batch": batch_id,
                    "sample_id": sid,
                    "sample_name": meta["name"],
                    "sample_order": sample_order,
                    "extract_index": extract_index,
                    "name": name,
                    "run_id": dyn.get("run_id"),
                    "source": "dynamic_trace:KEYPOINT",
                }
            )
            seq += 1
    _LEDGER_CACHE[batch_id] = rows
    return [dict(r) for r in rows]


def _collision_groups(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_name: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        by_name.setdefault(r["name"], []).append(r)
    groups = []
    for name, members in by_name.items():
        sample_ids = {m["sample_id"] for m in members}
        if len(sample_ids) > 1:
            ordered = sorted(members, key=lambda m: m["seq"])
            groups.append(
                {
                    "name": name,
                    "member_count": len(members),
                    "sample_count": len(sample_ids),
                    "first_row_id": ordered[0]["row_id"],
                    "last_row_id": ordered[-1]["row_id"],
                    "members": [
                        {
                            "row_id": m["row_id"],
                            "sample_id": m["sample_id"],
                            "sample_name": m["sample_name"],
                            "seq": m["seq"],
                        }
                        for m in ordered
                    ],
                }
            )
    return sorted(groups, key=lambda g: g["name"])


def adjudicate(rows: List[Dict[str, Any]], arm: str) -> Dict[str, Any]:
    """按选定作用域把原始抽取行裁决成成功/拒绝行集合。"""
    if arm == ARM_SCOPED:
        out_rows: List[Dict[str, Any]] = []
        for r in rows:
            rr = dict(r)
            rr["scope"] = SCOPE_KIND[arm]
            rr["scope_key"] = f'{r["sample_id"]}::{r["name"]}'
            rr["status"] = "success"
            rr["status_cn"] = "成功·样本作用域内有效"
            rr["reason"] = "身份带样本编号，跨样本同名可并存"
            out_rows.append(rr)
    elif arm == ARM_GLOBAL:
        out_rows = []
        first_by_name: Dict[str, Dict[str, Any]] = {}
        for r in rows:  # 已按 (样本注册表序, 抽取序) 排列 = 抽出先后
            rr = dict(r)
            name = r["name"]
            rr["scope"] = SCOPE_KIND[arm]
            rr["scope_key"] = name
            first = first_by_name.get(name)
            if first is None:
                first_by_name[name] = rr
                rr["status"] = "success"
                rr["status_cn"] = "成功·全局唯一先抽出"
                rr["reason"] = f"批次内首次抽出 {name}，登记为全局唯一成功行"
            else:
                rr["status"] = "rejected"
                rr["status_cn"] = "拒绝·撞名改写失败"
                rr["reason"] = (
                    f"后抽出的 {name} 与先抽出的 {first['sample_id']}"
                    f"（{first['row_id']}）同名；全局唯一，不得并存为两条成功"
                )
            out_rows.append(rr)
    else:
        raise ValueError(f"未知作用域臂：{arm!r}")

    success = [r for r in out_rows if r["status"] == "success"]
    rejected = [r for r in out_rows if r["status"] == "rejected"]
    groups = _collision_groups(rows)
    # 把裁决状态挂到撞名组上，便于核对相反结果
    status_by_row = {r["row_id"]: r for r in out_rows}
    for g in groups:
        for m in g["members"]:
            m["status"] = status_by_row[m["row_id"]]["status"]
            m["status_cn"] = status_by_row[m["row_id"]]["status_cn"]

    return {
        "arm": arm,
        "arm_label": ARM_LABELS.get(arm, arm),
        "scope": SCOPE_KIND[arm],
        "rule": SCOPE_RULE[arm],
        "rows": out_rows,
        "success_rows": success,
        "rejected_rows": rejected,
        "success_pairs": [[r["sample_id"], r["name"]] for r in success],
        "rejected_pairs": [[r["sample_id"], r["name"]] for r in rejected],
        "collision_groups": groups,
    }


def _pairs(adj: Dict[str, Any]) -> set:
    return {tuple(p) for p in adj.get("success_pairs", [])}


def check_batch_files(batch_id: str) -> List[Dict[str, Any]]:
    """核对批次内各样本「只扫文件」确实挂在目录约定上：二进制与期望文件都在。"""
    batch = get_batch(batch_id)
    out = []
    for sid in batch["samples"]:
        meta = get_sample(sid)
        bin_path = BIN_DIR / meta["binary"]
        exp_path = EXPECTED_DIR / f"{sid}.json"
        out.append(
            {
                "sample_id": sid,
                "binary": str(bin_path),
                "binary_exists": bin_path.is_file(),
                "binary_executable": os.access(bin_path, os.X_OK),
                "expected": str(exp_path),
                "expected_exists": exp_path.is_file(),
            }
        )
    return out


def _check(cid: str, name: str, ok: bool, detail: str) -> Dict[str, Any]:
    return {"id": cid, "name": name, "pass": bool(ok), "detail": detail}


def build_opposite_checks(
    scoped: Dict[str, Any],
    global_u: Dict[str, Any],
    *,
    rounds_stable: bool = True,
    baseline_compare: Optional[Dict[str, Any]] = None,
    file_checks: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """同一撞名批次上，两条作用域的成功行集合必须核出相反结果。"""
    checks: List[Dict[str, Any]] = []
    groups = scoped["collision_groups"]

    checks.append(
        _check(
            "collision_present",
            "批次确有跨样本同名关键点",
            len(groups) >= 1,
            "撞名串：" + "、".join(g["name"] for g in groups) if groups else "未发现跨样本撞名",
        )
    )

    for g in groups:
        name = g["name"]
        s_members = [r for r in scoped["rows"] if r["name"] == name]
        g_members = [r for r in global_u["rows"] if r["name"] == name]
        s_ok = sum(1 for r in s_members if r["status"] == "success")
        g_ok = sum(1 for r in g_members if r["status"] == "success")
        g_rej = sum(1 for r in g_members if r["status"] == "rejected")
        distinct_samples = {r["sample_id"] for r in s_members}

        checks.append(
            _check(
                f"scoped_coexist_{name}",
                f"样本内隔离：{name} 同名跨样本并存为成功行",
                s_ok == len(s_members) and len(distinct_samples) > 1,
                f"成功 {s_ok}/{len(s_members)} 行，覆盖样本 {sorted(distinct_samples)}",
            )
        )
        checks.append(
            _check(
                f"global_single_{name}",
                f"全局唯一：{name} 仅先抽出的 1 行成功",
                g_ok == 1 and g_rej == len(g_members) - 1,
                f"成功 {g_ok} 行、拒绝 {g_rej} 行；拒绝行="
                + "、".join(r["row_id"] for r in g_members if r["status"] == "rejected"),
            )
        )

        last_id = g["last_row_id"]
        s_last = next(r for r in scoped["rows"] if r["row_id"] == last_id)
        g_last = next(r for r in global_u["rows"] if r["row_id"] == last_id)
        checks.append(
            _check(
                f"later_flips_{name}",
                f"后抽出的 {last_id}/{name} 在两边结论相反",
                s_last["status"] == "success" and g_last["status"] == "rejected",
                f"scoped={s_last['status_cn']} ↔ global={g_last['status_cn']}",
            )
        )

    sp, gp = _pairs(scoped), _pairs(global_u)
    checks.append(
        _check(
            "success_sets_differ",
            "两边成功关键点行集合不相等（整表改口的前提）",
            sp != gp,
            f"scoped 成功对 {sorted(sp)}；global 成功对 {sorted(gp)}；"
            f"差集={sorted(sp - gp)}",
        )
    )
    checks.append(
        _check(
            "global_no_dup_success",
            "全局臂下不存在同名两条成功",
            all(
                sum(1 for r in global_u["success_rows"] if r["name"] == n) <= 1
                for n in {r["name"] for r in global_u["success_rows"]}
            ),
            f"global 成功行 {len(global_u['success_rows'])} 条，拒绝行 {len(global_u['rejected_rows'])} 条",
        )
    )
    checks.append(
        _check(
            "rounds_stable",
            "多轮重抽后各臂成功行集合稳定",
            rounds_stable,
            "每轮都重新动态抽取；各轮 (样本,名字) 成功对集合一致",
        )
    )

    if baseline_compare is not None:
        b_s, b_g = baseline_compare
        same = _pairs(b_s) == _pairs(b_g) and not b_g["rejected_rows"]
        checks.append(
            _check(
                "baseline_invariant",
                "无撞名批次（alpha/beta）两臂结果不变",
                same,
                f"baseline scoped 成功 {len(b_s['success_rows'])} 行 / global 成功 "
                f"{len(b_g['success_rows'])} 行、拒绝 {len(b_g['rejected_rows'])} 行，集合一致={same}",
            )
        )

    if file_checks is not None:
        missing = [
            f"{c['sample_id']}:{p}"
            for c in file_checks
            for p, ok in (
                ("binary", c["binary_exists"] and c["binary_executable"]),
                ("expected", c["expected_exists"]),
            )
            if not ok
        ]
        checks.append(
            _check(
                "files_hooked",
                "各样本只扫文件均已挂到样本目录（二进制可执行 + 期望 JSON）",
                not missing,
                "全部就位" if not missing else "缺失：" + "；".join(missing),
            )
        )
    return checks


def _compact_adj(adj: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "arm": adj["arm"],
        "arm_label": adj["arm_label"],
        "success_pairs": adj["success_pairs"],
        "rejected_pairs": adj["rejected_pairs"],
        "rows": [
            {
                "row_id": r["row_id"],
                "sample_id": r["sample_id"],
                "sample_name": r["sample_name"],
                "name": r["name"],
                "scope_key": r["scope_key"],
                "status": r["status"],
                "status_cn": r["status_cn"],
                "reason": r["reason"],
                "seq": r["seq"],
            }
            for r in adj["rows"]
        ],
        "collision_groups": adj["collision_groups"],
    }


def render_markdown(report: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append("# 雾载 · 跨样本同名关键点 · 双作用域多轮对拍报表")
    lines.append("")
    lines.append(f"- 生成时间：{report['generated_at']}")
    lines.append(f"- 撞名批次：{report['batch_title']}（`{report['batch_id']}`）")
    lines.append(f"- 批次样本：{' / '.join(report['batch_samples'])}")
    lines.append(f"- 对拍轮数：{report['rounds']}（每轮重新跑样本动态抽取）")
    lines.append(f"- 相反结果核验：**{'全部通过 ✅' if report['verified'] else '存在未通过项 ❌'}**")
    lines.append("")
    lines.append("## 1. 两条作用域纪律")
    for arm in (ARM_SCOPED, ARM_GLOBAL):
        lines.append(f"- **{ARM_LABELS[arm]}（`{arm}`）**：{SCOPE_RULE[arm]}")
    lines.append("")

    for arm in (ARM_SCOPED, ARM_GLOBAL):
        adj = report["arms"][arm]
        lines.append(f"## 2.{'A' if arm == ARM_SCOPED else 'B'} · {adj['arm_label']}（`{arm}`）末轮成功关键点行集合")
        lines.append("")
        lines.append("| 序 | 样本编号 | 样本 | 关键点 | 作用域键 | 裁决 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for r in adj["rows"]:
            lines.append(
                f"| {r['seq']} | {r['sample_id']} | {r['sample_name']} | `{r['name']}` | "
                f"`{r['scope_key']}` | {r['status_cn']} |"
            )
        lines.append("")
        lines.append(
            f"成功行 **{len(adj['success_pairs'])}** 条；拒绝行 **{len(adj['rejected_pairs'])}** 条。"
        )
        if adj["rejected_pairs"]:
            for r in adj["rows"]:
                if r["status"] == "rejected":
                    lines.append(f"- 拒绝：`{r['scope_key']}`（{r['sample_name']}）—— {r['reason']}")
        lines.append("")

    lines.append("## 3. 同一撞名批次的相反结果核验")
    lines.append("")
    lines.append("| 核验项 | 结果 | 明细 |")
    lines.append("| --- | --- | --- |")
    for c in report["checks"]:
        lines.append(f"| {c['name']} | {'PASS' if c['pass'] else 'FAIL'} | {c['detail']} |")
    lines.append("")

    lines.append("## 4. 多轮稳定性（每轮重新动态抽取）")
    lines.append("")
    lines.append("| 轮次 | scoped 成功对 | global 成功对 |")
    lines.append("| --- | --- | --- |")
    for rec in report["round_records"]:
        s = ", ".join(f"{a}:{n}" for a, n in rec["scoped"]["success_pairs"])
        g = ", ".join(f"{a}:{n}" for a, n in rec["global"]["success_pairs"])
        lines.append(f"| {rec['round']} | {s} | {g} |")
    lines.append("")

    if report.get("file_checks"):
        lines.append("## 5. 样本文件挂载核对（各样本只扫文件必须挂）")
        lines.append("")
        for c in report["file_checks"]:
            lines.append(
                f"- `{c['sample_id']}`：二进制 {'就位且可执行' if c['binary_exists'] and c['binary_executable'] else '缺失/不可执行'} "
                f"`{c['binary']}`；期望 JSON {'就位' if c['expected_exists'] else '缺失'} `{c['expected']}`"
            )
        lines.append("")

    lines.append(
        "> 本报表只核关键点同名作用域；双会话并发正文、中途截断等嵌套层成败不并入。"
    )
    return "\n".join(lines)


def build_duel_report(batch_id: str = COLLISION_BATCH, rounds: int = 3) -> Dict[str, Any]:
    """跑多轮双臂对拍，返回结构化报告 + Markdown + 观测页 view。"""
    rounds = max(1, min(int(rounds), 10))
    batch = get_batch(batch_id)

    round_records: List[Dict[str, Any]] = []
    final_adj: Dict[str, Dict[str, Any]] = {}
    stable = True
    prev_s: Optional[set] = None
    prev_g: Optional[set] = None
    for i in range(1, rounds + 1):
        raw = collect_rows(batch_id, force=True)
        adj_s = adjudicate(raw, ARM_SCOPED)
        adj_g = adjudicate(raw, ARM_GLOBAL)
        ps, pg = _pairs(adj_s), _pairs(adj_g)
        if prev_s is not None and (ps != prev_s or pg != prev_g):
            stable = False
        prev_s, prev_g = ps, pg
        round_records.append(
            {
                "round": i,
                "raw_rows": len(raw),
                "scoped": _compact_adj(adj_s),
                "global": _compact_adj(adj_g),
            }
        )
        final_adj = {ARM_SCOPED: adj_s, ARM_GLOBAL: adj_g}

    # 无撞名旧批次：两臂必须给出完全相同的成功集合。
    base_raw = collect_rows(BASELINE_BATCH, force=True)
    baseline_compare = (adjudicate(base_raw, ARM_SCOPED), adjudicate(base_raw, ARM_GLOBAL))

    file_checks = check_batch_files(batch_id)
    checks = build_opposite_checks(
        final_adj[ARM_SCOPED],
        final_adj[ARM_GLOBAL],
        rounds_stable=stable,
        baseline_compare=baseline_compare,
        file_checks=file_checks,
    )
    verified = all(c["pass"] for c in checks)
    generated_at = datetime.now().replace(microsecond=0).isoformat()

    report: Dict[str, Any] = {
        "name": "keyclash-duel",
        "generated_at": generated_at,
        "batch_id": batch_id,
        "batch_title": batch["title"],
        "batch_desc": batch["desc"],
        "batch_samples": list(batch["samples"]),
        "rounds": rounds,
        "verified": verified,
        "checks": checks,
        "round_records": round_records,
        "arms": {arm: _compact_adj(final_adj[arm]) for arm in (ARM_SCOPED, ARM_GLOBAL)},
        "baseline": {
            "batch_id": BASELINE_BATCH,
            "scoped_success_pairs": baseline_compare[0]["success_pairs"],
            "global_success_pairs": baseline_compare[1]["success_pairs"],
            "global_rejected_pairs": baseline_compare[1]["rejected_pairs"],
        },
        "file_checks": file_checks,
    }
    report["markdown"] = render_markdown(report)
    report["view"] = build_duel_view(report)
    return report


def build_duel_view(report: Dict[str, Any]) -> Dict[str, Any]:
    """把对拍报告收成观测页可渲染的 title/summary/lines/table/report。"""
    rows: List[List[str]] = []
    for rec in report["round_records"]:
        for arm_key in ("scoped", "global"):
            adj = rec[arm_key]
            for r in adj["rows"]:
                rows.append(
                    [
                        str(rec["round"]),
                        adj["arm_label"],
                        r["sample_name"],
                        r["sample_id"],
                        r["name"],
                        r["scope_key"],
                        r["status_cn"],
                        r["reason"],
                    ]
                )
    scoped = report["arms"][ARM_SCOPED]
    glob = report["arms"][ARM_GLOBAL]
    lines = [
        f"批次：{report['batch_title']}（{', '.join(report['batch_samples'])}），{report['rounds']} 轮重新动态抽取。",
        f"样本内隔离：成功行 {len(scoped['success_pairs'])}、拒绝 {len(scoped['rejected_pairs'])}；"
        f"全局唯一：成功行 {len(glob['success_pairs'])}、拒绝 {len(glob['rejected_pairs'])}。",
        "相反结果核验：" + ("全部通过" if report["verified"] else "有未通过项")
        + "（详见报表与核验表）。",
        "换作用域后重跑同一撞名批次，成功行集合整表改口："
        f"scoped {len(scoped['success_pairs'])} 行 ↔ global {len(glob['success_pairs'])} 行。",
    ]
    for c in report["checks"]:
        lines.append(f"[{'PASS' if c['pass'] else 'FAIL'}] {c['name']}：{c['detail']}")
    v = view(
        "撞名对拍报表",
        f"跨样本同名关键点多轮对拍：{report['batch_title']}；"
        f"两臂成功行 {len(scoped['success_pairs'])} vs {len(glob['success_pairs'])}，"
        f"相反核验{'通过' if report['verified'] else '未通过'}",
        lines=lines,
        table_data=table(
            ["轮次", "作用域", "样本", "样本编号", "关键点", "作用域键", "裁决", "理由"],
            rows,
        ),
    )
    v["report"] = report["markdown"]
    v["ok"] = report["verified"]
    v["active_arm"] = None
    return v


def persist_artifacts(report: Dict[str, Any], out_dir: Optional[Path] = None) -> Path:
    out = Path(out_dir or (RUNS_DIR / "keyclash"))
    out.mkdir(parents=True, exist_ok=True)
    structured = {k: v for k, v in report.items() if k not in ("view", "markdown")}
    (out / "crosscheck-report.json").write_text(
        json.dumps(structured, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out / "crosscheck-report.md").write_text(report["markdown"], encoding="utf-8")
    return out


def current_batch_view(batch_id: str = COLLISION_BATCH, arm: Optional[str] = None) -> Dict[str, Any]:
    """按 dial 当前选定作用域重跑撞名批次，返回该臂的成功行表（换臂即整表改口）。"""
    batch = get_batch(batch_id)
    arm = arm or read_dial().get("arm")
    if arm not in (ARM_SCOPED, ARM_GLOBAL):
        v = view(
            "撞名批次·作用域行",
            "尚未选定作用域：请先在「裁决选择」选用 样本内隔离 或 全局唯一，再重跑撞名批次。",
            lines=[
                "可选臂：" + " / ".join(f"{ARM_LABELS[a]}（{a}）" for a in (ARM_SCOPED, ARM_GLOBAL)),
                "选定后本页会按所选作用域给出成功关键点行集合；换到另一边再跑，整表改口。",
            ],
            table_data=table(["样本", "样本编号", "关键点", "作用域键", "裁决", "理由"], []),
        )
        v.update({"ok": False, "active_arm": None, "batch_id": batch_id})
        return v

    raw = collect_rows(batch_id, force=True)
    adj = adjudicate(raw, arm)
    other = ARM_GLOBAL if arm == ARM_SCOPED else ARM_SCOPED
    adj_other = adjudicate(raw, other)

    rows = [
        [r["sample_name"], r["sample_id"], r["name"], r["scope_key"], r["status_cn"], r["reason"]]
        for r in adj["rows"]
    ]
    lines = [
        SCOPE_RULE[arm],
        f"本臂成功行 {len(adj['success_rows'])} 条、拒绝行 {len(adj['rejected_rows'])} 条。",
        "成功行集合：",
        *[
            f"  ✓ [{r['sample_id']}] {r['name']} → 作用域键 `{r['scope_key']}`（{r['status_cn']}）"
            for r in adj["success_rows"]
        ],
    ]
    if adj["rejected_rows"]:
        lines.append("拒绝/改写失败行：")
        lines.extend(
            f"  ✗ [{r['sample_id']}] {r['name']} → {r['reason']}" for r in adj["rejected_rows"]
        )
    lines.append(
        f"对照：同一批数据切到「{ARM_LABELS[other]}」会得到成功行 "
        f"{len(adj_other['success_rows'])} 条、拒绝 {len(adj_other['rejected_rows'])} 条。"
    )

    v = view(
        "撞名批次·当前作用域成功行",
        f"{batch['title']}｜当前作用域：{ARM_LABELS[arm]}；成功行 {len(adj['success_rows'])}，"
        f"拒绝行 {len(adj['rejected_rows'])}。换到 {ARM_LABELS[other]} 重跑即整表改口。",
        lines=lines,
        table_data=table(["样本", "样本编号", "关键点", "作用域键", "裁决", "理由"], rows),
    )
    v.update(
        {
            "ok": True,
            "active_arm": arm,
            "scope_arm": arm,
            "batch_id": batch_id,
            "success_pairs": adj["success_pairs"],
            "rejected_pairs": adj["rejected_pairs"],
            "other_arm": other,
            "other_success_count": len(adj_other["success_rows"]),
            "other_rejected_count": len(adj_other["rejected_rows"]),
        }
    )
    return v


def run_switch_demo(batch_id: str = COLLISION_BATCH) -> Dict[str, Any]:
    """实测「写 dial → 换臂 → 重跑撞名批次 → 成功行整表改口」，供对拍脚本落证。"""
    t_arms = (ARM_SCOPED, ARM_GLOBAL)
    records = []
    for arm in t_arms:
        write_dial(arm, ARM_LABELS[arm])
        v = current_batch_view(batch_id, arm=arm)
        records.append(
            {
                "arm": arm,
                "label": ARM_LABELS[arm],
                "success_pairs": v.get("success_pairs"),
                "rejected_pairs": v.get("rejected_pairs"),
                "success_count": len(v.get("success_pairs") or []),
                "rejected_count": len(v.get("rejected_pairs") or []),
                "table_rows": v.get("table", {}).get("rows"),
            }
        )
    sp = {tuple(p) for p in records[0]["success_pairs"]}
    gp = {tuple(p) for p in records[1]["success_pairs"]}
    flipped = [
        {"pair": list(p), "scoped": "success", "global": "rejected"}
        for p in sorted(sp - gp)
    ]
    demo = {
        "batch_id": batch_id,
        "records": records,
        "success_sets_differ": sp != gp,
        "flipped_rows": flipped,
        "whole_table_changed": records[0]["table_rows"] != records[1]["table_rows"],
        "verified": sp != gp and bool(flipped) and records[0]["success_count"] != records[1]["success_count"],
    }
    # 回到默认首臂（样本内隔离），保持环境初始作用域纪律
    write_dial(ARM_SCOPED, ARM_LABELS[ARM_SCOPED])
    return demo


def annotate_bundle(bundle: Dict[str, Any], arm: str) -> Dict[str, Any]:
    """策略处理器入口共用：给单次观测 bundle 盖作用域权威章并挂裁决结果。"""
    out = dict(bundle)
    out["policy_ready"] = True
    out["active_arm"] = arm
    out["policy_applied"] = True
    out["scope_arm"] = arm
    out["scope_label"] = ARM_LABELS.get(arm, arm)

    # 复制可变结构，避免重复 apply 时污染上游 bundle / 重复加列
    if isinstance(out.get("lines"), list):
        out["lines"] = list(out["lines"])
    tbl = out.get("table")
    if isinstance(tbl, dict) and isinstance(tbl.get("headers"), list):
        out["table"] = {
            "headers": list(tbl["headers"]),
            "rows": [list(r) for r in tbl.get("rows") or []],
        }

    sid = bundle.get("sample_id")
    bid = batch_id_of_sample(sid) if sid else None
    if bid:
        adj = adjudicate(collect_rows(bid), arm)
        out["keyclash_batch"] = bid
        out["keyclash_adjudication"] = adj
        if bundle.get("title") == "关键点对读":
            _attach_keypoint_scope(out, sid, adj)
    return out


def _status_label_for(adj: Dict[str, Any], sid: str, name: str) -> Optional[str]:
    for r in adj["rows"]:
        if r["sample_id"] == sid and r["name"] == name:
            return r["status_cn"]
    return None


def _attach_keypoint_scope(out: Dict[str, Any], sid: str, adj: Dict[str, Any]) -> None:
    tbl = out.get("table")
    if not isinstance(tbl, dict):
        return
    headers = tbl.get("headers") or []
    if headers[:2] != ["关键点", "结果"]:
        return
    if "作用域裁决" not in headers:
        headers.append("作用域裁决")
        for row in tbl.get("rows") or []:
            name = row[0] if row else ""
            label = _status_label_for(adj, sid, str(name))
            row.append(label or "未在动态行集合中")

    marker = "【作用域裁决】"
    if not any(str(line).startswith(marker) for line in out.get("lines") or []):
        mine = [r for r in adj["rows"] if r["sample_id"] == sid]
        ok_n = sum(1 for r in mine if r["status"] == "success")
        rej = [r for r in mine if r["status"] == "rejected"]
        if adj["arm"] == ARM_SCOPED:
            out["lines"].append(
                f"{marker}样本内隔离：本样本 {len(mine)} 个动态关键点在 (样本编号, 名字) 作用域内 "
                f"成功 {ok_n} 条；跨样本同名可并存，对读带样本编号即齐。"
            )
        else:
            if rej:
                detail = "、".join(f"{r['name']}（与 {next((x['sample_id'] for x in adj['rows'] if x['name']==r['name'] and x['status']=='success'), '?')} 同名）" for r in rej)
                out["lines"].append(
                    f"{marker}全局唯一：本样本 {len(mine)} 个动态关键点中成功 {ok_n} 条、"
                    f"撞名拒绝 {len(rej)} 条（{detail}）；拒绝行不得与先抽出的同名并存为成功。"
                )
            else:
                out["lines"].append(
                    f"{marker}全局唯一：本样本 {len(mine)} 个动态关键点均为全局唯一先抽/独有，成功 {ok_n} 条。"
                )
