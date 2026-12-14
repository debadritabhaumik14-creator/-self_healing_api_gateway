"""Traffic simulator: normal users plus one abusive IP.

  python demo/traffic.py --normal-rps 20 --attack-rps 200 --duration 30
Requires the gateway to run with TRUST_PROXY=true so the fake client IPs are honoured.
"""
import argparse
import asyncio
import random
import time
from collections import Counter

import httpx


async def fire(client, path, ip, stats):
    try:
        r = await client.get(path, headers={"X-Forwarded-For": ip})
        stats[r.status_code] += 1
    except httpx.HTTPError:
        stats["error"] += 1


async def run(name, base, path, rps, duration, ip_fn, stats):
    if rps <= 0:
        return
    limits = httpx.Limits(max_connections=300)
    async with httpx.AsyncClient(base_url=base, timeout=10, limits=limits) as client:
        end, tasks = time.time() + duration, []
        while time.time() < end:
            tasks.append(asyncio.create_task(fire(client, path, ip_fn(), stats)))
            await asyncio.sleep(1 / rps)
        await asyncio.gather(*tasks)


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://127.0.0.1:8000")
    p.add_argument("--path", default="/hello")
    p.add_argument("--normal-rps", type=float, default=20)
    p.add_argument("--attack-rps", type=float, default=0)
    p.add_argument("--duration", type=int, default=30)
    a = p.parse_args()
    normal, attack = Counter(), Counter()
    await asyncio.gather(
        run("normal", a.base, a.path, a.normal_rps, a.duration, lambda: f"10.0.0.{random.randint(1, 50)}", normal),
        run("attack", a.base, a.path, a.attack_rps, a.duration, lambda: "6.6.6.6", attack),
    )
    print("normal users :", dict(normal))
    print("abusive IP   :", dict(attack))


asyncio.run(main())
