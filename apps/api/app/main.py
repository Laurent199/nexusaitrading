import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.config import get_settings
from app.websocket.broadcaster import broadcaster_loop
from app.websocket.endpoints import router as ws_router

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Serverless (Vercel) has no persistent process — skip the WS
    # broadcaster loop; REST polling covers data delivery there.
    if os.environ.get("VERCEL"):
        yield
        return
    task = asyncio.create_task(broadcaster_loop())
    yield
    task.cancel()


api = FastAPI(
    title="NEXUS Trading Signals API",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

api.include_router(api_router, prefix="/api/v1")
api.include_router(ws_router)


@api.get("/health")
async def health():
    return {"status": "ok", "trading_enabled": settings.trading_enabled}


api.add_api_route("/api/v1/health", health, include_in_schema=False)


app = CORSMiddleware(
    app=api,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
