from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from contextlib import asynccontextmanager

import psycopg

import database
import tokens
from oauth import router as oauth_router
from routes import router as auth_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    tokens.check_keys()
    database.open_pool()
    try:
        database.initialize_database()
        yield
    finally:
        database.close_pool()


app = FastAPI(
    title="Auth Service",
    description="Microservice responsible for authentication, registration, signed JWTs and OAuth 2.0 clients. "
                "All errors are returned as {\"message\": \"...\"}.",
    version="2.0.0",
    lifespan=lifespan,
)

# إعدادات CORS للسماح لـ React Frontend بالاتصال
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
    allow_methods=["*"],
    allow_headers=["*"],
)

# تسجيل الـ Router
app.include_router(auth_router)
app.include_router(oauth_router)


# Error schema shared with the other services: always {"message": "..."}
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return JSONResponse(status_code=exc.status_code, content={"message": message}, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()
    first = errors[0] if errors else {}
    field = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
    if first.get("type") == "missing":
        message = f"{field} is required." if field else "All fields are required."
    else:
        message = f"{field}: {first.get('msg', 'invalid value')}" if field else "Invalid request body."
    return JSONResponse(status_code=400, content={"message": message})


# Lab 8: the database is now a separate server, so it can be down while Auth is up.
# psycopg_pool.PoolTimeout is a psycopg.OperationalError too.
@app.exception_handler(psycopg.OperationalError)
async def database_unavailable_handler(request: Request, exc: psycopg.OperationalError):
    return JSONResponse(status_code=503, content={"message": "Database unavailable."})


@app.exception_handler(Exception)
async def unexpected_exception_handler(request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={"message": "Internal server error."})

@app.get("/")
def health_check():
    return {"service": "Auth Service", "status": "UP", "port": 8081}

@app.get("/health")
def database_health():
    """200 only when the database answers (GET / says only that the process runs)."""
    with database.transaction() as conn:
        conn.execute("SELECT 1")
    return {"status": "UP", "database": "UP"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8081, reload=True)
