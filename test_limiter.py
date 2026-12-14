import asyncio

from gateway.config import Config
from gateway.limiter import AdaptiveLimiter
from gateway.store import MemoryStore


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def make(**overrides):
    clock = Clock()
    cfg = Config(base_limit=10, burst_threshold=5, window_seconds=10, min_limit=2,
                 ban_strikes=2, strike_ttl=60, ban_seconds=120, **overrides)
    return AdaptiveLimiter(MemoryStore(clock), cfg, clock), clock


def run(coro):
    return asyncio.run(coro)


def test_normal_traffic_is_allowed():
    async def go():
        lim, clock = make()
        for _ in range(8):
            clock.t += 1
            assert (await lim.check("1.1.1.1")).allowed
    run(go())


def test_burst_is_blocked():
    async def go():
        lim, _ = make()
        results = [await lim.check("2.2.2.2") for _ in range(10)]
        assert sum(r.allowed for r in results) == 5
        assert results[-1].reason == "burst"
    run(go())


def test_limit_tightens_after_strike_and_heals():
    async def go():
        lim, clock = make()
        for _ in range(6):
            await lim.check("3.3.3.3")          # 6th request earns a strike
        clock.t += 1
        d = await lim.check("3.3.3.3")
        assert d.limit == 5 and d.reason == "rate_limit"   # 10 halved
        clock.t += 61                            # strike expires
        d = await lim.check("3.3.3.3")
        assert d.allowed and d.limit == 10
    run(go())


def test_repeated_bursts_cause_ban_and_other_ips_unaffected():
    async def go():
        lim, clock = make()
        for _ in range(6):
            await lim.check("4.4.4.4")
        clock.t += 1
        banned = [await lim.check("4.4.4.4") for _ in range(6)][-1]
        assert banned.newly_banned
        assert (await lim.check("4.4.4.4")).reason == "banned"
        assert (await lim.check("5.5.5.5")).allowed
    run(go())
