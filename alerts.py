import asyncio
import logging
import time
from collections import deque

log = logging.getLogger("gateway.alerts")


class Alerter:
    def __init__(self, cfg, client):
        self.cfg, self.client = cfg, client
        self.events: deque = deque(maxlen=30)
        self._last: dict[str, float] = {}

    async def fire(self, kind: str, message: str, key: str | None = None):
        now = time.time()
        k = key or kind
        if now - self._last.get(k, 0) < self.cfg.alert_cooldown:
            return  # cooldown: don't spam the channel
        self._last[k] = now
        self.events.appendleft({"ts": now, "kind": kind, "message": message})
        log.warning("ALERT [%s] %s", kind, message)
        if self.cfg.webhook_url:
            try:
                # "text" is read by Slack, "content" by Discord; each ignores the other.
                await self.client.post(self.cfg.webhook_url,
                                       json={"text": f"🚨 {message}", "content": f"🚨 {message}"})
            except Exception as exc:  # noqa: BLE001
                log.error("Webhook failed: %s", exc)


async def spike_monitor(metrics, alerter, cfg):
    """Alerts when RPS jumps well above its own moving baseline."""
    baseline = 0.0
    while True:
        await asyncio.sleep(1)
        rps = metrics.recent_rps(5)
        threshold = max(cfg.spike_min_rps, baseline * cfg.spike_factor)
        if rps > threshold:
            snap = metrics.snapshot()
            await alerter.fire(
                "spike",
                f"Traffic spike: {rps:.0f} req/s (baseline {baseline:.0f}), "
                f"{snap['blocked_pct']}% blocked, p99 {snap['p99']} ms",
            )
        else:
            baseline = 0.95 * baseline + 0.05 * rps  # only learn from normal traffic
