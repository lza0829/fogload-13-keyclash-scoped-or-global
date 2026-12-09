"""裁决臂：keyclash_global_unique（全局唯一）。

关键点全局唯一：身份=name；同一撞名批次内后抽出的同名行必须拒绝/改写失败，
不得与先抽出的同名行并存为两条成功。
"""

from __future__ import annotations

from typing import Any

from engine.keyclash import ARM_GLOBAL, annotate_bundle


def apply(bundle: dict[str, Any]) -> dict[str, Any]:
    return annotate_bundle(bundle, ARM_GLOBAL)
