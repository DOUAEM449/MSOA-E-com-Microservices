"""Lab 9 (Q2, Q3): constant load on one service, one new connection per request.

Runs inside the cluster, so that the Kubernetes Service spreads the requests over the Pods:
    kubectl exec -i load -- python - URL RATE SECONDS [TOKEN] < scripts/hpa_load.py
"""

import asyncio
import collections
import sys
import time

import httpx


async def main(url, rate, seconds, token=""):
    results, tasks = collections.Counter(), set()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    limits = httpx.Limits(max_keepalive_connections=0)

    async with httpx.AsyncClient(headers=headers, limits=limits, timeout=20) as client:
        async def send():
            try:
                results[(await client.get(url)).status_code] += 1
            except httpx.HTTPError as error:
                results[type(error).__name__] += 1

        start = time.monotonic()
        for number in range(int(float(rate) * float(seconds))):
            await asyncio.sleep(max(0, start + number / float(rate) - time.monotonic()))
            task = asyncio.create_task(send())
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        await asyncio.gather(*tasks)
    print(f"{rate} requests/s during {seconds} s: {dict(results)}")


asyncio.run(main(*sys.argv[1:]))
