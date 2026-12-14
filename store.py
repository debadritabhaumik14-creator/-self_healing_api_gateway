"""Counter storage. Redis in production, in-memory fallback for local dev/tests."""
import logging
import time
import uuid
from collections import deque

import redis.asyncio as redis

log = logging.getLogger("gateway.store")


class MemoryStore:
    name = "memory"

    def __init__(self, clock=time.time):
        self.clock = clock
        self.kv: dict[str, tuple[int, float]] = {}
        self.win: dict[str, deque] = {}
        self._ops = 0

    def _live(self, key):
        v = self.kv.get(key)
        if v and v[1] > self.clock():
            return v
        self.kv.pop(key, None)
        return None

    def _sweep(self):
        self._ops += 1
        if self._ops % 2000:
            return
        now = self.clock()
        self.kv = {k: v for k, v in self.kv.items() if v[1] > now}
        self.win = {k: d for k, d in self.win.items() if d and d[-1] > now - 3600}

    async def incr(self, key, ttl):
        self._sweep()
        v = self._live(key)
        n = (v[0] if v else 0) + 1
        self.kv[key] = (n, self.clock() + ttl)
        return n

    async def get_int(self, key):
        v = self._live(key)
        return v[0] if v else 0

    async def set(self, key, ttl):
        self.kv[key] = (1, self.clock() + ttl)

    async def exists(self, key):
        return self._live(key) is not None

    async def window_hit(self, key, window):
        now = self.clock()
        dq = self.win.setdefault(key, deque())
        while dq and dq[0] <= now - window:
            dq.popleft()
        dq.append(now)
        return len(dq)


class RedisStore:
    name = "redis"

    def __init__(self, url):
        self.r = redis.from_url(url, decode_responses=True)

    async def incr(self, key, ttl):
        pipe = self.r.pipeline(transaction=True)
        pipe.incr(key)
        pipe.expire(key, ttl)
        value, _ = await pipe.execute()
        return int(value)

    async def get_int(self, key):
        return int(await self.r.get(key) or 0)

    async def set(self, key, ttl):
        await self.r.set(key, 1, ex=ttl)

    async def exists(self, key):
        return bool(await self.r.exists(key))

    async def window_hit(self, key, window):
        """Sliding-window log: a sorted set of request timestamps."""
        now = time.time()
        pipe = self.r.pipeline(transaction=True)  # MULTI/EXEC, so the four steps are atomic
        pipe.zremrangebyscore(key, 0, now - window)
        pipe.zadd(key, {f"{now}:{uuid.uuid4().hex[:8]}": now})
        pipe.zcard(key)
        pipe.expire(key, int(window) + 1)
        res = await pipe.execute()
        return int(res[2])


async def make_store(cfg):
    try:
        store = RedisStore(cfg.redis_url)
        await store.r.ping()
        log.info("Using Redis at %s", cfg.redis_url)
        return store
    except Exception as exc:  # noqa: BLE001
        log.warning("Redis unavailable (%s). Falling back to in-memory store.", exc)
        return MemoryStore()
