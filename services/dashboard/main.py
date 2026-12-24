"""Dashboard service: Kafka consumer + read-only REST endpoint."""
import json
import logging
import os
import threading
from contextlib import asynccontextmanager

from confluent_kafka import Consumer
from fastapi import FastAPI

import read_model

logger = logging.getLogger("uvicorn.error")
stop = threading.Event()


def consume():
    consumer = Consumer({
        "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
        "group.id": "dashboard-service",
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
    })
    consumer.subscribe([os.getenv("KAFKA_TOPIC", "ecommerce-events")])
    try:
        while not stop.is_set():
            message = consumer.poll(1.0)
            if message is None:
                continue
            if message.error():
                logger.warning("Kafka: %s", message.error())
                continue
            while not stop.is_set():
                try:
                    read_model.apply(json.loads(message.value()))
                except (ValueError, KeyError, TypeError):
                    logger.exception("Invalid event skipped")
                except Exception:
                    # database unavailable: retry, do not lose the event
                    logger.exception("Read Model not updated, retrying")
                    stop.wait(2)
                    continue
                consumer.commit(message=message, asynchronous=False)
                break
    finally:
        consumer.close()


@asynccontextmanager
async def lifespan(_app):
    read_model.initialize()
    stop.clear()
    thread = threading.Thread(target=consume)
    thread.start()
    yield
    stop.set()
    thread.join()


app = FastAPI(title="Dashboard Service", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "UP"}


@app.get("/api/dashboard")
def get_dashboard():
    return read_model.dashboard()
