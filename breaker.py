import time


class CircuitBreaker:
    """Stops sending traffic to a failing upstream, then probes it again (self-healing)."""

    def __init__(self, threshold: int, reset_after: int):
        self.threshold, self.reset_after = threshold, reset_after
        self.failures = 0
        self.state = "closed"  # closed -> open -> half-open -> closed
        self.opened_at = 0.0

    def allow(self) -> bool:
        if self.state == "open":
            if time.time() - self.opened_at >= self.reset_after:
                self.state = "half-open"  # let traffic probe the upstream
                return True
            return False
        return True

    def record(self, ok: bool) -> bool:
        """Record a result. Returns True when this call just opened the circuit."""
        if ok:
            self.failures = 0
            self.state = "closed"
            return False
        self.failures += 1
        if self.state == "half-open" or self.failures >= self.threshold:
            just_opened = self.state != "open"
            self.state = "open"
            self.opened_at = time.time()
            return just_opened
        return False
