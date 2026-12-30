"""Constant load for Q2/Q3:  python lab9/load.py --rate 20 --seconds 180 --url http://localhost:30083"""
import argparse
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

args = argparse.ArgumentParser()
args.add_argument("--rate", type=float, required=True, help="requests per second")
args.add_argument("--seconds", type=int, default=180)
args.add_argument("--url", default="http://localhost:30083")
a = args.parse_args()
local, errors, sent = threading.local(), [], 0


def one():
    try:
        if not hasattr(local, "client"):
            local.client = httpx.Client(timeout=10)
        local.client.get(a.url + "/api/inventory/1").raise_for_status()
    except Exception as error:
        errors.append(error)


with ThreadPoolExecutor(50) as pool:
    start = time.monotonic()
    while time.monotonic() - start < a.seconds:
        pool.submit(one)
        sent += 1
        time.sleep(max(0, start + sent / a.rate - time.monotonic()))
print(f"sent={sent} failed={len(errors)}")
