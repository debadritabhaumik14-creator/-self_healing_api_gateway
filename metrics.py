import time
from collections import Counter


def _pct(sorted_vals, p):
    if not sorted_vals:
        return 0.0
    return round(sorted_vals[min(len(sorted_vals) - 1, int(len(sorted_vals) * p / 100))], 2)


class Metrics:
    """Per-second buckets kept in memory for the last ~2 minutes."""

    def __init__(self, keep: int = 120):
        self.keep = keep
        self.buckets: dict[int, dict] = {}
        self.total = 0
        self.total_blocked = 0

    def record(self, latency_ms: float, status: int, blocked: bool, ip: str):
        sec = int(time.time())
        b = self.buckets.get(sec)
        if b is None:
            b = self.buckets[sec] = {"n": 0, "blocked": 0, "err": 0, "lat": [], "ips": Counter()}
            for k in [k for k in self.buckets if k < sec - self.keep]:
                del self.buckets[k]
        b["n"] += 1
        self.total += 1
        if blocked:
            b["blocked"] += 1
            b["ips"][ip] += 1
            self.total_blocked += 1
        else:
            b["lat"].append(latency_ms)
            if status >= 500:
                b["err"] += 1

    def recent_rps(self, secs: int = 5) -> float:
        now = int(time.time())
        return sum(self.buckets.get(s, {}).get("n", 0) for s in range(now - secs, now)) / secs

    def snapshot(self) -> dict:
        now = int(time.time())
        series, lat, ips = [], [], Counter()
        for s in range(now - 59, now + 1):
            b = self.buckets.get(s)
            if b:
                lat += b["lat"]
                ips += b["ips"]
                series.append({"t": s, "rps": b["n"], "blocked": b["blocked"],
                               "p95": _pct(sorted(b["lat"]), 95)})
            else:
                series.append({"t": s, "rps": 0, "blocked": 0, "p95": 0})
        lat.sort()
        window_n = sum(x["rps"] for x in series)
        window_blocked = sum(x["blocked"] for x in series)
        return {
            "rps": round(self.recent_rps(3), 1),
            "blocked_pct": round(100 * window_blocked / window_n, 1) if window_n else 0,
            "p50": _pct(lat, 50), "p95": _pct(lat, 95), "p99": _pct(lat, 99),
            "series": series,
            "top_blocked": ips.most_common(8),
            "total": self.total,
            "total_blocked": self.total_blocked,
        }
