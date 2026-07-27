"""冲突仲裁 (A7, 终极挑战 1: 检索证据 vs LLM 自信)。

当检索置信度 r 与 LLM 自信度 g 冲突时裁决:
- r 高 -> 采信检索 (TRUST_RETRIEVAL)。
- r 低 但 g 高 -> LLM "自信编造" 风险最高: 触发补检索验证; 仍无据则硬降级安全通道
  (权威性 > 智能性, NFR-A4)。
- r g 皆低 -> 安全通道 (SAFE_FALLBACK)。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from rag.config import Settings


class Decision(str, Enum):
    TRUST_RETRIEVAL = "trust_retrieval"  # 采信检索证据
    VERIFY = "verify"  # r 低 g 高 -> 补检索验证
    SAFE_FALLBACK = "safe_fallback"  # 硬降级安全通道


@dataclass
class Arbitration:
    decision: Decision
    reason: str


class Arbiter:
    def __init__(self, settings: Settings):
        self.settings = settings

    def arbitrate(self, r: float, g: float, verified: bool = False) -> Arbitration:
        """r: 检索置信度; g: LLM 自信度; verified: 是否已补检索验证过一次。"""
        thr = self.settings.retrieval.confidence_threshold
        if r >= thr:
            return Arbitration(Decision.TRUST_RETRIEVAL, f"检索置信度充分 r={r:.3f}>=thr")
        # r 低
        if g >= thr:
            if not verified:
                return Arbitration(Decision.VERIFY,
                                   f"r={r:.3f} 低但 g={g:.3f} 高, 触发补检索验证")
            # 验证后仍无据: 权威性优先, 硬降级 (防 LLM 自信编造)
            return Arbitration(Decision.SAFE_FALLBACK,
                               "补检索后仍无据, 权威性优先硬降级")
        return Arbitration(Decision.SAFE_FALLBACK, f"r={r:.3f} g={g:.3f} 皆低")
