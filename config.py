import os
from dataclasses import dataclass


def _env(name: str, default):
    return type(default)(os.getenv(name, default))


@dataclass(frozen=True)
class Config:
    upstream: str = os.getenv("UPSTREAM_URL", "http://127.0.0.1:9000").rstrip("/")
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    trust_proxy: bool = os.getenv("TRUST_PROXY", "false").lower() == "true"

    # Adaptive rate limiting
    base_limit: int = _env("BASE_LIMIT", 100)          # requests per window for a well-behaved IP
    window_seconds: int = _env("WINDOW_SECONDS", 10)
    min_limit: int = _env("MIN_LIMIT", 5)              # floor after tightening
    burst_threshold: int = _env("BURST_THRESHOLD", 30)  # max requests in any single second
    strike_ttl: int = _env("STRIKE_TTL", 60)           # quiet seconds before a strike heals
    ban_strikes: int = _env("BAN_STRIKES", 4)
    ban_seconds: int = _env("BAN_SECONDS", 120)

    # Alerts
    webhook_url: str = os.getenv("ALERT_WEBHOOK_URL", "")
    alert_cooldown: int = _env("ALERT_COOLDOWN", 30)
    spike_min_rps: float = _env("SPIKE_MIN_RPS", 50.0)
    spike_factor: float = _env("SPIKE_FACTOR", 3.0)

    # Upstream protection (circuit breaker)
    breaker_failures: int = _env("BREAKER_FAILURES", 5)
    breaker_reset: int = _env("BREAKER_RESET", 15)
    upstream_timeout: float = _env("UPSTREAM_TIMEOUT", 10.0)
