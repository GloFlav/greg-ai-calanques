"""Calcul du cout par appel LLM (observabilite production)."""


# Prix USD par million de tokens (pricing public Anthropic decembre 2026)
PRICING = {
    "claude-sonnet-5-5": {"input": 3.0, "output": 15.0, "cache_write": 3.75, "cache_read": 0.30},
    "claude-haiku-5-5": {"input": 0.80, "output": 4.0, "cache_write": 1.0, "cache_read": 0.08},
    "claude-opus-5-5": {"input": 15.0, "output": 75.0, "cache_write": 18.75, "cache_read": 1.50},
    "whisper-large-v3-turbo": {"per_minute": 0.04},
}


def anthropic_cost(model: str, input_tokens: int, output_tokens: int,
                   cache_read_tokens: int = 0, cache_write_tokens: int = 0) -> float:
    """Retourne le cout en USD d'un appel Anthropic."""
    p = PRICING.get(model)
    if not p:
        return 0.0
    return (
        input_tokens * p.get("input", 0) / 1_000_000
        + output_tokens * p.get("output", 0) / 1_000_000
        + cache_read_tokens * p.get("cache_read", 0) / 1_000_000
        + cache_write_tokens * p.get("cache_write", 0) / 1_000_000
    )


def whisper_cost(seconds_audio: float) -> float:
    return (seconds_audio / 60.0) * PRICING["whisper-large-v3-turbo"]["per_minute"]


class CostTracker:
    def __init__(self):
        self.total_usd = 0.0
        self.by_service: dict[str, float] = {}
        self.calls = 0

    def record(self, service: str, cost_usd: float):
        self.total_usd += cost_usd
        self.by_service[service] = self.by_service.get(service, 0.0) + cost_usd
        self.calls += 1

    def summary(self) -> dict:
        return {
            "total_usd": round(self.total_usd, 4),
            "total_mga_approx": int(self.total_usd * 4500),
            "calls": self.calls,
            "by_service": {k: round(v, 4) for k, v in self.by_service.items()},
        }
