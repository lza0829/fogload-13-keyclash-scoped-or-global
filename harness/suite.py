"""多目标合取套件。

合取报表除了原有的「静态必失败 / 荷载还原 / 关键点对读」三列外，
新增一列「作用域关键点行」：按 dial 当前选定的作用域，给出该样本在
跨样本批次账本里的成功/撞名拒绝行数，使合取报表可按所选作用域核对。
无撞名批次在两条臂下该列结果一致，原有判定纪律不变。
"""

from __future__ import annotations

from typing import List

from engine import keyclash
from engine.catalog import SAMPLES
from engine.dial_store import read_dial
from engine.dynamic_trace import run_dynamic
from engine.fail_compare import compare_paths
from engine.keypoint import compare_keypoints
from engine.payload_recover import recover
from engine.present import lines_of, table, view
from engine.static_scan import scan_sample
from engine.policy_runtime import surface_ready, apply_to_bundle


def _scope_cell(keys_bundle: dict) -> str:
    adj = keys_bundle.get("keyclash_adjudication")
    if not adj:
        return "裁决未就绪"
    sid = keys_bundle.get("sample_id")
    mine = [r for r in adj.get("rows") or [] if r.get("sample_id") == sid]
    ok_n = sum(1 for r in mine if r.get("status") == "success")
    rej_n = len(mine) - ok_n
    if rej_n:
        return f"成功{ok_n}·撞名拒绝{rej_n}"
    return f"作用域成功{ok_n}/{len(mine)}"


def _scope_report_lines(ids: List[str], ready: bool, reason: str) -> List[str]:
    lines: List[str] = []
    dial = read_dial()
    arm = dial.get("arm")
    if arm in keyclash.ARM_LABELS:
        lines.append(
            f"【作用域裁决】当前：{keyclash.ARM_LABELS[arm]}（{arm}）；{keyclash.SCOPE_RULE[arm]}"
        )
        touched = sorted({bid for sid in ids if (bid := keyclash.batch_id_of_sample(sid))})
        for bid in touched:
            adj = keyclash.adjudicate(keyclash.collect_rows(bid), arm)
            groups = adj["collision_groups"]
            gtxt = "、".join(f"{g['name']}（{g['sample_count']} 样本同名）" for g in groups) or "无跨样本撞名"
            lines.append(
                f"  批次 {bid}：成功关键点行 {len(adj['success_rows'])}，"
                f"拒绝/改写失败行 {len(adj['rejected_rows'])}；撞名组：{gtxt}"
            )
            for r in adj["rejected_rows"]:
                lines.append(f"    拒绝行 [{r['sample_id']}] {r['name']}：{r['reason']}")
        if arm == keyclash.ARM_GLOBAL and not any(
            keyclash.batch_id_of_sample(sid) == keyclash.COLLISION_BATCH for sid in ids
        ):
            lines.append("  （本次合取未覆盖撞名批次 keyclash；换跑 clash_a/clash_b 可核整表改口。）")
    else:
        lines.append("【作用域裁决】未选定裁决臂：关键点行不做跨样本权威裁决；请在「裁决选择」选臂。")
    lines.append("裁决面：" + ("就绪" if ready else "未就绪") + "（" + reason + "）")
    return lines


def run_suite(sample_ids: List[str] | None = None) -> dict:
    ids = sample_ids or [s["id"] for s in SAMPLES]
    rows = []
    all_ok = True
    details = []

    for sid in ids:
        static = scan_sample(sid)
        dyn = apply_to_bundle(run_dynamic(sid))
        rec = apply_to_bundle(recover(sid, dynamic=dyn))
        keys = apply_to_bundle(compare_keypoints(sid, dynamic=dyn))
        static_ok = bool(static.get("static_failed"))  # 失败才算这项过
        rec_ok = bool(rec.get("ok"))
        key_ok = bool(keys.get("ok"))
        sample_ok = static_ok and rec_ok and key_ok and bool(dyn.get("ok"))
        all_ok = all_ok and sample_ok
        rows.append(
            [
                sid,
                "过" if static_ok else "否",
                "过" if rec_ok else "否",
                "过" if key_ok else "否",
                _scope_cell(keys),
                "过" if sample_ok else "否",
            ]
        )
        details.append(
            f"{sid}：静态失败面={'是' if static_ok else '否'}；"
            f"还原={'齐' if rec_ok else '不齐'}；关键点={'齐' if key_ok else '缺'}；"
            f"作用域行={_scope_cell(keys)}"
        )

    ready, reason = surface_ready()
    all_ok = all_ok and ready

    report_lines = [
        "抽取合取报告",
        f"总评：{'通过' if all_ok else '未通过'}",
        *details,
        *_scope_report_lines(ids, ready, reason),
    ]
    out = view(
        "抽取合取",
        f"覆盖 {len(ids)} 份样本，总评{'通过' if all_ok else '未通过'}（裁决面{'就绪' if ready else '未就绪'}）",
        lines=lines_of(*report_lines),
        table_data=table(
            ["样本", "静态必失败", "荷载还原", "关键点", "作用域关键点行", "样本总评"],
            rows,
        ),
    )
    out.update(
        {
            "ok": all_ok,
            "report": "\n".join(report_lines),
            "sample_ids": ids,
            "policy_ready": ready,
            "policy_reason": reason,
            "active_arm": read_dial().get("arm"),
        }
    )
    # 附带首份失败对照方便观测（UI 层 ui_only 会剥掉嵌套对象，不进页面）
    if ids:
        out["contrast"] = compare_paths(ids[0])
    return out
