"""裁决臂：keyclash_scoped（样本内隔离）。

关键点只在样本编号作用域内有效：身份=(sample_id, name)，
跨样本同名可以并存为两条成功行；对读必须带样本编号才算齐。
"""

from __future__ import annotations

from typing import Any

from engine.keyclash import ARM_SCOPED, annotate_bundle


def apply(bundle: dict[str, Any]) -> dict[str, Any]:
    return annotate_bundle(bundle, ARM_SCOPED)
