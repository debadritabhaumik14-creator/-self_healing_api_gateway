"""Adaptive per-IP limiter.

Layers, checked in order:
1. Ban list      - IPs that repeatedly burst are blocked outright for BAN_SECONDS.
2. Burst guard   - more than BURST_THRESHOLD requests in one second is blocked and
                   earns the IP a "strike".
3. Sliding window - BASE_LIMIT per WINDOW_SECONDS, halved for every active strike.

Strikes expire after STRIKE_TTL quiet seconds, so limits heal on their own.
"""
import time
from dataclasses import dataclass


@dataclass
class Decision:
    allowed: bool
    reason: str = "ok"
    retry_after: int = 0
    limit: int = 0
    newly_banned: bool = False


class AdaptiveLimiter:
    def __init__(self, store, cfg, clock=time.time):
        self.store, self.cfg, self.clock = store, cfg, clock

    async def check(self, ip: str) -> Decision:
        c, s = self.cfg, self.store
        if await s.exists(f"ban:{ip}"):
            return Decision(False, "banned", c.ban_seconds)

        now = self.clock()
        burst = await s.incr(f"burst:{ip}:{int(now)}", 2)
        strikes = await s.get_int(f"strikes:{ip}")
        limit = self.limit_for(strikes)

        if burst > c.burst_threshold:
            banned = False
            if burst == c.burst_threshold + 1:  # one strike per offending second
                strikes = await s.incr(f"strikes:{ip}", c.strike_ttl)
                if strikes >= c.ban_strikes:
                    await s.set(f"ban:{ip}", c.ban_seconds)
                    banned = True
            return Decision(False, "burst", 1, self.limit_for(strikes), banned)

        count = await s.window_hit(f"win:{ip}", c.window_seconds)
        if count > limit:
            return Decision(False, "rate_limit", c.window_seconds, limit)
        return Decision(True, "ok", 0, limit)

    def limit_for(self, strikes: int) -> int:
        return max(self.cfg.min_limit, self.cfg.base_limit // (2 ** min(strikes, 10)))
