import os
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel


# PostgreSQL configuration
POSTGRES_DSN = os.getenv(
    "DATABASE_URL",
    "postgresql://catalog:catalog@127.0.0.1:5438/catalog"
)

DB_DIR = Path(__file__).resolve().parent / "db"


def initialize_database():
    """Create the table, and add the products only when it is empty (fresh container)."""
    with psycopg.connect(POSTGRES_DSN) as connection:
        # Replicas starting together do this one after the other.
        connection.execute("SELECT pg_advisory_xact_lock(8082)")
        connection.execute((DB_DIR / "schema.postgres.sql").read_text(encoding="utf-8"))
        if connection.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
            connection.execute((DB_DIR / "seed.sql").read_text(encoding="utf-8-sig"))
            connection.execute(
                "SELECT setval(pg_get_serial_sequence('products', 'id'), (SELECT MAX(id) FROM products))"
            )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()
    yield


# FastAPI application
app = FastAPI(
    title="Catalog Microservice",
    description="REST API for e-commerce products",
    version="2.0.0",
    lifespan=lifespan,
)


# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:5175",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "http://127.0.0.1:5175",
    ],
    allow_credentials=True,
    allow_methods=["GET"],
    allow_headers=["*"],
)


# Product models
class Product(BaseModel):
    id: int
    name: str
    category: str
    price: float
    image: str
    description: str


class Price(BaseModel):
    amount: float
    currency: str


class ProductV2(BaseModel):
    id: int
    name: str
    category: str
    price: Price
    image: str
    description: str


# PostgreSQL connection
def get_connection():
    return psycopg.connect(
        POSTGRES_DSN,
        row_factory=dict_row
    )


# GET /products
@app.get("/products", response_model=list[Product])
def get_products():
    connection = get_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, category, price, image, description
                FROM products
                ORDER BY id
                """
            )
            return cursor.fetchall()

    finally:
        connection.close()


# GET /products/{id}
@app.get("/products/{product_id}", response_model=Product)
def get_product_by_id(product_id: int):
    connection = get_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, category, price, image, description
                FROM products
                WHERE id = %s
                """,
                (product_id,)
            )

            product = cursor.fetchone()

            if product is None:
                raise HTTPException(
                    status_code=404,
                    detail="Product not found"
                )

            return product

    finally:
        connection.close()


# Convert product to API v2 format
def to_v2(product: dict) -> dict:
    result = dict(product)

    amount = result.pop("price")
    currency = result.pop("currency", "MAD")

    result["price"] = {
        "amount": amount,
        "currency": currency
    }

    return result


# Legacy API v1
@app.get("/api/v1/products", response_model=list[Product])
def get_products_v1():
    return get_products()


@app.get("/api/v1/products/{product_id}", response_model=Product)
def get_product_v1(product_id: int):
    return get_product_by_id(product_id)


# Currency-aware API v2
@app.get("/api/v2/products", response_model=list[ProductV2])
def get_products_v2():
    connection = get_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, category, price, currency, image, description
                FROM products
                ORDER BY id
                """
            )

            rows = cursor.fetchall()
            return [to_v2(row) for row in rows]

    finally:
        connection.close()


@app.get("/api/v2/products/{product_id}", response_model=ProductV2)
def get_product_v2(product_id: int):
    connection = get_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, category, price, currency, image, description
                FROM products
                WHERE id = %s
                """,
                (product_id,)
            )

            product = cursor.fetchone()

            if product is None:
                raise HTTPException(
                    status_code=404,
                    detail="Product not found"
                )

            return to_v2(product)

    finally:
        connection.close()
