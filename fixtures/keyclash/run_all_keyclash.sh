#!/bin/sh
# 雾载 topic 13（keyclash_scoped / keyclash_global_unique）一键验收。
# 顺序：两个裁决臂接线冒烟 → 固定到样本内隔离臂 → 既有回归夹具
#       （全量合取 / 中途截断 / 同一权威 / 对端稳定 / 双会话并发）
#       → 跨样本同名多轮双臂对拍（生成报表并核相反结果 + 换臂整表改口）。
# 用法：sh fixtures/keyclash/run_all_keyclash.sh
set -u

ROOT="$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)"
cd "$ROOT" || exit 99
PY="${PYTHON:-python3}"
FIX="fixtures/keyclash"
FAIL=0

step() {
  name="$1"; shift
  echo ""
  echo "########## $name ##########"
  "$PY" "$@"
  rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "!! STEP FAILED: $name (rc=$rc)"
    FAIL=1
  else
    echo "OK: $name"
  fi
  return 0
}

# 先把 dial 落到默认首臂，保证状态相关夹具在任何历史 dial 下都有就绪裁决面
"$PY" -c "import sys; sys.path.insert(0, '$ROOT'); from engine.dial_store import write_dial, topic; t=topic(); write_dial('keyclash_scoped', (t.get('labels') or {}).get('keyclash_scoped'))"

step "接线冒烟·样本内隔离" "$FIX/assert_keyclash_scoped.py"
step "接线冒烟·全局唯一" "$FIX/assert_keyclash_global_unique.py"

# 两个冒烟分别写过 dial；回归组统一在样本内隔离臂下跑（无撞名批次两臂等价）
"$PY" -c "import sys; sys.path.insert(0, '$ROOT'); from engine.dial_store import write_dial, topic; t=topic(); write_dial('keyclash_scoped', (t.get('labels') or {}).get('keyclash_scoped'))"

step "基线全量合取（alpha/beta 无撞名批次）" "$FIX/baseline_full_ok.py"
step "中途截断不崩 + 恢复盖权威" "$FIX/kill_mid_extract.py"
step "recover/keypoints 同一裁决权威" "$FIX/pages_same_authority.py"
step "对端样本两次还原稳定" "$FIX/peer_sample_safe.py"
step "双会话并发动态抽取" "$FIX/twin_race_sessions.py"
step "跨样本同名多轮对拍 + 换臂改口 + 报表落盘" "$FIX/cross_check_duel.py" 3

echo ""
if [ "$FAIL" -eq 0 ]; then
  echo "ALL KEYCLASH CHECKS PASSED"
  echo "报表：$ROOT/data/runs/keyclash/crosscheck-report.md"
  exit 0
fi
echo "KEYCLASH CHECKS FAILED（见上方 !! 行）"
exit 1
