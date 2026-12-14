# Self-Healing API Gateway

A lightweight reverse proxy that protects a backend from abusive traffic. It tightens limits for misbehaving IPs, heals on its own, stops sending traffic to a failing upstream, and shows everything on a live dashboard with Slack/Discord alerts.

## Features
<img width="992" height="481" alt="image" src="https://github.com/user-attachments/assets/7e7d6d01-8b92-48f2-a4d6-7a895cf3852f" />
<img width="1273" height="646" alt="image" src="https://github.com/user-attachments/assets/6402c3a0-ddfb-4c9c-86d7-8a25ca10c3c2" />


- **Reverse proxy** (FastAPI + httpx) in front of any HTTP service
- **Adaptive rate limiting** per IP (Redis-backed, sub-millisecond counters):
  - sliding-window log: `BASE_LIMIT` requests per `WINDOW_SECONDS`
  - burst guard: more than `BURST_THRESHOLD` requests in one second earns a *strike*
  - each strike halves that IP's limit; repeated strikes lead to a temporary ban
  - strikes expire after `STRIKE_TTL` quiet seconds, so limits **heal automatically**
- **Circuit breaker**: opens after consecutive upstream failures, probes again after `BREAKER_RESET` seconds
- **Live dashboard** at `/__gateway/`: requests/sec, blocked %, p95/p99 latency, circuit state, top blocked IPs, alert feed
- **Alerts** to Slack or Discord webhook: traffic spikes (vs. a moving baseline), IP bans, upstream down. Cooldown prevents spam
- Falls back to an in-memory store if Redis is unavailable (dev and tests)

## Architecture
```
client -> [ban check -> burst guard -> sliding window] -> circuit breaker -> upstream
                      Redis (counters, strikes, bans)        |
                                                  metrics -> dashboard + alerts
```

## Run locally
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# terminal 1: fake backend
uvicorn demo.upstream:app --port 9000
# terminal 2: gateway (optional: docker run -p 6379:6379 redis:7-alpine)
TRUST_PROXY=true uvicorn gateway.main:app --port 8000
# terminal 3: normal users + one abusive IP
python demo/traffic.py --normal-rps 20 --attack-rps 200 --duration 30
```
Open http://localhost:8000/__gateway/ and watch the attacker get throttled, banned and alerted on, while normal users stay at 200.

Or with Docker: `docker compose up --build`.

Alerts: set `ALERT_WEBHOOK_URL` to a Slack incoming webhook or a Discord webhook URL.

Tests: `pytest`

## Configuration
See `.env.example`. All settings are environment variables (`gateway/config.py`).

## Production notes (honest limitations)
- `TRUST_PROXY=true` trusts `X-Forwarded-For`. Only enable it behind a proxy you control, or clients can spoof their IP.
- The dashboard has no authentication. Put it behind auth or a private network before deploying.
- Metrics live in each gateway process. With multiple instances, rate-limit state is shared via Redis, but dashboard numbers are per instance.
- Responses are buffered, not streamed, so very large downloads and WebSockets are not supported.

## Ideas to extend
Per-API-key limits, Prometheus `/metrics` endpoint, Token Bucket as a second algorithm, load test results with `k6`/`locust` in this README, a GitHub Actions workflow running `pytest`.
