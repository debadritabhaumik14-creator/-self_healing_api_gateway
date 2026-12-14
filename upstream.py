"""A fake backend service to put the gateway in front of."""
import asyncio
import random

from fastapi import FastAPI, HTTPException

app = FastAPI()


@app.get("/hello")
async def hello():
    await asyncio.sleep(random.uniform(0.005, 0.03))
    return {"msg": "hello"}


@app.get("/slow")
async def slow():
    await asyncio.sleep(random.uniform(0.1, 0.6))
    return {"msg": "slow"}


@app.get("/flaky")
async def flaky():
    if random.random() < 0.7:
        raise HTTPException(500, "boom")
    return {"msg": "ok"}
