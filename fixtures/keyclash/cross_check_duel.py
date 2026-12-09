"""跨样本同名关键点 · 多轮双臂对拍（任务 13 的主验收脚本）。

做四件事并以退出码给出结论：
1. 跑撞名批次 keyclash（clash_a/clash_b，真实动态抽取）3 轮，
   同一批行分别按 keyclash_scoped / keyclash_global_unique 裁决；
2. 核出两边成功关键点行集合的相反结果（同名并存 2 成功 ↔ 后抽拒绝 1 成功）；
3. 实测写 dial 换臂 → 重跑撞名批次 → 成功行整表改口；
4. 把 Markdown/JSON 对拍报表落到 data/runs/keyclash/。

用法：python3 fixtures/keyclash/cross_check_duel.py [轮数]
退出码：0 全部核验通过；2 对拍相反结果未核出；3 换臂整表未改口；4 报表落盘失败。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)


def main() -> int:
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 3

    from engine.keyclash import build_duel_report, persist_artifacts, run_switch_demo, ARM_LABELS

    report = build_duel_report("keyclash", rounds=rounds)

    print("=" * 72)
    print(f"撞名批次 {report['batch_id']}：{report['batch_title']}，{report['rounds']} 轮")
    for arm_key in ("arms",):
        pass
    scoped = report["arms"]["keyclash_scoped"]
    glob = report["arms"]["keyclash_global_unique"]
    print("-" * 72)
    print(f"[A] {scoped['arm_label']} keyclash_scoped 成功行 {len(scoped['success_pairs'])}：")
    for pair in scoped["success_pairs"]:
        print(f"    ✓ {pair[0]}::{pair[1]}")
    print(f"    拒绝行 {len(scoped['rejected_pairs'])}：{scoped['rejected_pairs']}")
    print("-" * 72)
    print(f"[B] {glob['arm_label']} keyclash_global_unique 成功行 {len(glob['success_pairs'])}：")
    for pair in glob["success_pairs"]:
        print(f"    ✓ {pair[0]}::{pair[1]}")
    print(f"    拒绝行 {len(glob['rejected_pairs'])}：")
    for r in glob["rows"]:
        if r["status"] == "rejected":
            print(f"    ✗ {r['row_id']} {r['sample_id']}::{r['name']} —— {r['reason']}")
    print("-" * 72)
    print("核验项：")
    for c in report["checks"]:
        print(f"  [{'PASS' if c['pass'] else 'FAIL'}] {c['name']} | {c['detail']}")
    print("=" * 72)

    if not report["verified"]:
        print("DUEL_VERIFIED False：同一撞名批次两边相反结果未全部核出")
        return 2

    demo = run_switch_demo("keyclash")
    print("换臂重跑实测：")
    for rec in demo["records"]:
        print(
            f"  dial={rec['arm']:28s}（{rec['label']}）成功 {rec['success_count']} 行、"
            f"拒绝 {rec['rejected_count']} 行；成功对={rec['success_pairs']}"
        )
    print(f"  成功集合不同={demo['success_sets_differ']}；整表行不同={demo['whole_table_changed']}；"
          f"翻转行={demo['flipped_rows']}")
    if not demo["verified"]:
        print("SWITCH_FLIP False：换到另一边后成功行集合未整表改口")
        return 3

    try:
        out_dir = persist_artifacts(report)
        switch_path = out_dir / "scope-switch-rerun.json"
        import json
        switch_path.write_text(json.dumps(demo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print(f"REPORT_WRITE_FAIL {exc}")
        return 4

    print(f"报表已落盘：{out_dir / 'crosscheck-report.md'}")
    print(f"结构化报表：{out_dir / 'crosscheck-report.json'}")
    print(f"换臂记录：{switch_path}")
    print("DUEL_VERIFIED True：作用域两边相反结果可核，换臂整表改口，无撞名批次不变，文件已挂。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
