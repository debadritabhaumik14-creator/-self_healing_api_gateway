import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from .alerts import Alerter, spike_monitor
from .breaker import CircuitBreaker
from .config import Config
from .limiter import AdaptiveLimiter
from .metrics import Metrics
from .store import make_store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
cfg = Config()
metrics = Metrics()
breaker = CircuitBreaker(cfg.breaker_failures, cfg.breaker_reset)
STATIC = Path(__file__).parent / "static"

HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te",
              "trailers", "transfer-encoding", "upgrade", "host", "content-length"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.client = httpx.AsyncClient(timeout=cfg.upstream_timeout, follow_redirects=False)
    app.state.store = await make_store(cfg)
    app.state.limiter = AdaptiveLimiter(app.state.store, cfg)
    app.state.alerter = Alerter(cfg, app.state.client)
    task = asyncio.create_task(spike_monitor(metrics, app.state.alerter, cfg))
    yield
    task.cancel()
    await app.state.client.aclose()


app = FastAPI(title="Self-healing API gateway", lifespan=lifespan)


def client_ip(request: Request) -> str:
    if cfg.trust_proxy:  # only enable behind a proxy you control, header is spoofable otherwise
        xff = request.headers.get("x-forwarded-for")
        if xff:
            return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.get("/__gateway/")
async def dashboard():
    return FileResponse(STATIC / "dashboard.html")


@app.get("/__gateway/metrics")
async def get_metrics(request: Request):
    snap = metrics.snapshot()
    snap["circuit"] = breaker.state
    snap["store"] = request.app.state.store.name
    snap["alerts"] = list(request.app.state.alerter.events)
    return snap


@app.get("/__gateway/health")
async def health():
    return {"status": "ok"}


def _ms(start: float) -> float:
    return (time.perf_counter() - start) * 1000


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
async def proxy(path: str, request: Request):
    app_ = request.app
    ip, start = client_ip(request), time.perf_counter()

    decision = await app_.state.limiter.check(ip)
    if not decision.allowed:
        if decision.newly_banned:
            await app_.state.alerter.fire(
                "ban", f"IP {ip} banned for {cfg.ban_seconds}s after repeated bursts", key=f"ban:{ip}")
        metrics.record(_ms(start), 429, True, ip)
        return JSONResponse({"error": "too_many_requests", "reason": decision.reason},
                            status_code=429, headers={"Retry-After": str(decision.retry_after)})

    if not breaker.allow():
        metrics.record(_ms(start), 503, False, ip)
        return JSONResponse({"error": "upstream_unavailable"}, status_code=503,
                            headers={"Retry-After": str(cfg.breaker_reset)})

    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP}
    headers["x-forwarded-for"] = ip
    try:
        req = app_.state.client.build_request(
            request.method, f"{cfg.upstream}/{path}", params=request.query_params,
            headers=headers, content=await request.body())
        resp = await app_.state.client.send(req)
    except httpx.HTTPError:
        if breaker.record(False):
            await app_.state.alerter.fire("circuit", "Upstream failing: circuit breaker OPEN")
        metrics.record(_ms(start), 502, False, ip)
        return JSONResponse({"error": "bad_gateway"}, status_code=502)

    if breaker.record(resp.status_code < 500):
        await app_.state.alerter.fire("circuit", "Upstream failing: circuit breaker OPEN")
    metrics.record(_ms(start), resp.status_code, False, ip)
    out_headers = {k: v for k, v in resp.headers.items()
                   if k.lower() not in HOP_BY_HOP | {"content-encoding"}}
    return Response(content=resp.content, status_code=resp.status_code, headers=out_headers)
