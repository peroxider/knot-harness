"""LLM Pricing: per-model token pricing tables and cost computation.

Provides pure functions and constants for computing USD cost from
LLM usage records. No state, no external dependencies — just pricing
data and arithmetic.

Ported from ``clawcodex_ext/services/pricing.py``.

Registered as ``ctx.pricing`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from typing import Any


# ── Pricing Tiers (USD per million tokens) ──

_TIER_3_15 = {
    "input": 3.0 / 1_000_000,
    "output": 15.0 / 1_000_000,
    "cache_creation": 3.75 / 1_000_000,
    "cache_read": 0.30 / 1_000_000,
}
_TIER_15_75 = {
    "input": 15.0 / 1_000_000,
    "output": 75.0 / 1_000_000,
    "cache_creation": 18.75 / 1_000_000,
    "cache_read": 1.50 / 1_000_000,
}
_TIER_5_25 = {
    "input": 5.0 / 1_000_000,
    "output": 25.0 / 1_000_000,
    "cache_creation": 6.25 / 1_000_000,
    "cache_read": 0.50 / 1_000_000,
}
_TIER_10_50 = {
    "input": 10.0 / 1_000_000,
    "output": 50.0 / 1_000_000,
    "cache_creation": 12.50 / 1_000_000,
    "cache_read": 1.00 / 1_000_000,
}
_TIER_HAIKU_45 = {
    "input": 1.0 / 1_000_000,
    "output": 5.0 / 1_000_000,
    "cache_creation": 1.25 / 1_000_000,
    "cache_read": 0.10 / 1_000_000,
}
_TIER_HAIKU_35 = {
    "input": 0.80 / 1_000_000,
    "output": 4.0 / 1_000_000,
    "cache_creation": 1.0 / 1_000_000,
    "cache_read": 0.08 / 1_000_000,
}
_TIER_HAIKU_3 = {
    "input": 0.25 / 1_000_000,
    "output": 1.25 / 1_000_000,
    "cache_creation": 0.30 / 1_000_000,
    "cache_read": 0.03 / 1_000_000,
}
_TIER_DEEPSEEK_FLASH = {
    "input": 0.14 / 1_000_000,
    "output": 0.28 / 1_000_000,
    "cache_creation": 0.14 / 1_000_000,
    "cache_read": 0.0028 / 1_000_000,
}
_TIER_DEEPSEEK_PRO = {
    "input": 0.435 / 1_000_000,
    "output": 0.87 / 1_000_000,
    "cache_creation": 0.435 / 1_000_000,
    "cache_read": 0.003625 / 1_000_000,
}
_MINIMAX_M3_INPUT_TIER_LIMIT = 512_000
_TIER_MINIMAX_M3_STANDARD = {
    "input": 0.30 / 1_000_000,
    "output": 1.20 / 1_000_000,
    "cache_creation": 0.30 / 1_000_000,
    "cache_read": 0.06 / 1_000_000,
}
_TIER_MINIMAX_M3_STANDARD_LONG = {
    "input": 0.60 / 1_000_000,
    "output": 2.40 / 1_000_000,
    "cache_creation": 0.60 / 1_000_000,
    "cache_read": 0.12 / 1_000_000,
}
_TIER_MINIMAX_M3_PRIORITY = {
    "input": 0.45 / 1_000_000,
    "output": 1.80 / 1_000_000,
    "cache_creation": 0.45 / 1_000_000,
    "cache_read": 0.09 / 1_000_000,
}
_TIER_MINIMAX_M3_PRIORITY_LONG = {
    "input": 0.90 / 1_000_000,
    "output": 3.60 / 1_000_000,
    "cache_creation": 0.90 / 1_000_000,
    "cache_read": 0.18 / 1_000_000,
}
_TIER_MINIMAX_M27 = {
    "input": 0.30 / 1_000_000,
    "output": 1.20 / 1_000_000,
    "cache_creation": 0.375 / 1_000_000,
    "cache_read": 0.06 / 1_000_000,
}
_TIER_MUSE_SPARK = {
    "input": 1.25 / 1_000_000,
    "output": 4.25 / 1_000_000,
    "cache_creation": 1.25 / 1_000_000,
    "cache_read": 0.15 / 1_000_000,
}


# ── Pricing Tables ──

PRICING: dict[str, dict[str, float]] = {
    "claude-haiku-4-5": _TIER_HAIKU_45,
    "claude-3-5-haiku-20241022": _TIER_HAIKU_45,
    "claude-3-haiku-20240307": _TIER_HAIKU_3,
    "claude-sonnet-4-6": _TIER_3_15,
    "claude-sonnet-4-5": _TIER_3_15,
    "claude-sonnet-4-20250514": _TIER_3_15,
    "claude-3-7-sonnet-20250219": _TIER_3_15,
    "claude-3-5-sonnet-20241022": _TIER_3_15,
    "claude-3-5-sonnet-20240620": _TIER_3_15,
    "claude-fable-5": _TIER_10_50,
    "claude-opus-4-8": _TIER_5_25,
    "claude-opus-4-7": _TIER_5_25,
    "claude-opus-4-6": _TIER_5_25,
    "claude-opus-4-5": _TIER_5_25,
    "claude-opus-4-1": _TIER_15_75,
    "claude-opus-4-20250514": _TIER_15_75,
    "deepseek-v4-flash": _TIER_DEEPSEEK_FLASH,
    "deepseek-v4-pro": _TIER_DEEPSEEK_PRO,
    "MiniMax-M3": _TIER_MINIMAX_M3_STANDARD,
    "MiniMax-M2.7": _TIER_MINIMAX_M27,
    "muse-spark-1.1": _TIER_MUSE_SPARK,
}

DEFAULT_PRICING: dict[str, float] = _TIER_3_15

_FAMILY_PREFIXES: list[tuple[str, dict[str, float]]] = [
    ("claude-fable-5", _TIER_10_50),
    ("claude-haiku-4", _TIER_HAIKU_45),
    ("claude-3-5-haiku", _TIER_HAIKU_45),
    ("claude-3-haiku", _TIER_HAIKU_3),
    ("claude-opus-4-8", _TIER_5_25),
    ("claude-opus-4-7", _TIER_5_25),
    ("claude-opus-4-6", _TIER_5_25),
    ("claude-opus-4-5", _TIER_5_25),
    ("claude-opus-4-1", _TIER_15_75),
    ("claude-sonnet-4", _TIER_3_15),
    ("claude-3-7-sonnet", _TIER_3_15),
    ("claude-3-5-sonnet", _TIER_3_15),
]


# ── Public API ──


def _get_exact_pricing(
    model: str,
    *,
    input_tokens: int,
    service_tier: str,
) -> dict[str, float] | None:
    if model != "MiniMax-M3":
        return PRICING.get(model)

    is_long_context = input_tokens > _MINIMAX_M3_INPUT_TIER_LIMIT
    if service_tier == "priority":
        return (
            _TIER_MINIMAX_M3_PRIORITY_LONG
            if is_long_context
            else _TIER_MINIMAX_M3_PRIORITY
        )
    return (
        _TIER_MINIMAX_M3_STANDARD_LONG
        if is_long_context
        else _TIER_MINIMAX_M3_STANDARD
    )


def get_pricing(
    model: str,
    *,
    input_tokens: int = 0,
    service_tier: str = "standard",
) -> dict[str, float] | None:
    """Return per-token prices for *model*, or None if unknown.

    Lookup order:
      1. Exact match in PRICING.
      2. Strip a leading ``<vendor>/`` segment and retry exact match.
      3. Family-prefix match against _FAMILY_PREFIXES.
      4. None.
    """
    if not model:
        return None
    if model in PRICING:
        return _get_exact_pricing(
            model,
            input_tokens=input_tokens,
            service_tier=service_tier,
        )
    if "/" in model:
        bare = model.split("/", 1)[1]
        if bare in PRICING:
            return _get_exact_pricing(
                bare,
                input_tokens=input_tokens,
                service_tier=service_tier,
            )
        for prefix, pricing in _FAMILY_PREFIXES:
            if bare.startswith(prefix):
                return pricing
    for prefix, pricing in _FAMILY_PREFIXES:
        if model.startswith(prefix):
            return pricing
    return None


def is_known_pricing(model: str) -> bool:
    """True iff *model* has a real pricing entry."""
    return get_pricing(model) is not None


def compute_cost(model: str, usage: dict[str, Any]) -> float:
    """Compute USD cost for a usage record. Pure function.

    Returns 0.0 when the model has no pricing entry.
    """
    input_tokens = int(usage.get("input_tokens", 0) or 0)
    output_tokens = int(usage.get("output_tokens", 0) or 0)
    cache_creation = int(usage.get("cache_creation_input_tokens", 0) or 0)
    cache_read = int(usage.get("cache_read_input_tokens", 0) or 0)
    prompt_tokens = input_tokens + cache_creation + cache_read
    pricing = get_pricing(
        model,
        input_tokens=prompt_tokens,
        service_tier=str(usage.get("service_tier") or "standard"),
    )
    if pricing is None:
        return 0.0
    return (
        input_tokens * pricing["input"]
        + output_tokens * pricing["output"]
        + cache_creation * pricing["cache_creation"]
        + cache_read * pricing["cache_read"]
    )


def format_cost_usd(amount: float) -> str:
    """Render a USD amount compactly.

    * < $0.01 → 4 decimals ($0.0034)
    * < $10   → 3 decimals ($1.234)
    * ≥ $10   → 2 decimals ($12.34)
    """
    if amount <= 0:
        return "$0.0000"
    if amount < 0.01:
        return f"${amount:.4f}"
    if amount < 10:
        return f"${amount:.3f}"
    return f"${amount:.2f}"


def compute_session_cost(
    *,
    worker_model: str | None,
    worker_input_tokens: int,
    worker_output_tokens: int,
    worker_cache_creation_tokens: int = 0,
    worker_cache_read_tokens: int = 0,
    advisor_model: str | None = None,
    advisor_input_tokens: int = 0,
    advisor_output_tokens: int = 0,
) -> tuple[float, float, float]:
    """Compute (worker_cost, advisor_cost, total_cost) for a session."""
    worker_cost = 0.0
    if worker_model and (worker_input_tokens or worker_output_tokens):
        worker_cost = compute_cost(
            worker_model,
            {
                "input_tokens": worker_input_tokens,
                "output_tokens": worker_output_tokens,
                "cache_creation_input_tokens": worker_cache_creation_tokens,
                "cache_read_input_tokens": worker_cache_read_tokens,
            },
        )
    advisor_cost = 0.0
    if advisor_model and (advisor_input_tokens or advisor_output_tokens):
        advisor_cost = compute_cost(
            advisor_model,
            {
                "input_tokens": advisor_input_tokens,
                "output_tokens": advisor_output_tokens,
            },
        )
    return worker_cost, advisor_cost, worker_cost + advisor_cost


# ── Cordis Component ──


class PricingComponent:
    """Agent-plane LLM pricing tables and cost computation.

    Provides PRICING, DEFAULT_PRICING, get_pricing, is_known_pricing,
    compute_cost, compute_session_cost, and format_cost_usd.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "PRICING": PRICING,
            "DEFAULT_PRICING": DEFAULT_PRICING,
            "get_pricing": get_pricing,
            "is_known_pricing": is_known_pricing,
            "compute_cost": compute_cost,
            "compute_session_cost": compute_session_cost,
            "format_cost_usd": format_cost_usd,
        }
        dispose = ctx.parent.register("pricing", service)
        return dispose


component = PricingComponent()