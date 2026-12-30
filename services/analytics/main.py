import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from database import close_db, init_db
from security import public_key
from consumer import start_consumer, stop_consumer
from routes import router
from activity_routes import router as activity_router

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    public_key()  # without the key of Auth, nobody could be checked: do not start
    init_db()
    start_consumer()
    logging.info("Analytics Service started")

    yield

    stop_consumer()
    close_db()
    logging.info("Analytics Service stopped")


app = FastAPI(
    title="Analytics Service",
    version="3.0.0",
    description="Kafka-based e-commerce analytics service with HTTP activity tracking",
    lifespan=lifespan
)

# Lab 4: Kafka analytics routes
app.include_router(router)

# Lab 5: HTTP activity routes
app.include_router(activity_router)


@app.get("/")
def home():
    return {
        "service": "Analytics Service",
        "status": "UP"
    }


@app.get("/health")
def health():
    return {"status": "UP"}
