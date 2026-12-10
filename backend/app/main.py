import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from app.config import get_settings
from app.database import Base, check_db_health, get_engine, get_session_factory
from app.models import User
from app.routers import auctions, auth, live, players, reports, teams, ws
from app.security import enforce_rate_limit
from app.seed import seed_default_data
from app.services.auction_service import sweep_expired_bidding

logger = logging.getLogger("sdcc_auction")


async def _expiry_sweeper_loop(interval_sec: float) -> None:
    factory = get_session_factory()
    while True:
        try:
            async with factory() as db:
                await sweep_expired_bidding(db)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Expiry sweeper error: %s", exc)
        await asyncio.sleep(interval_sec)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.upload_path.mkdir(parents=True, exist_ok=True)

    if settings.AUTO_CREATE_TABLES_ON_STARTUP:
        try:
            engine = get_engine()
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        except Exception as exc:
            logger.error("Database initialization failed: %s", exc)

    # Seed initial users & 30-player tournament if empty, and recover expired timers
    try:
        factory = get_session_factory()
        async with factory() as db:
            user_count = await db.scalar(select(func.count(User.id)))
            if (user_count or 0) == 0:
                await seed_default_data(db)
            await sweep_expired_bidding(db)
    except Exception as exc:
        logger.error("Startup recovery/seeding warning: %s", exc)

    sweeper_task = asyncio.create_task(_expiry_sweeper_loop(settings.EXPIRY_SWEEP_INTERVAL_MS / 1000.0))
    try:
        yield
    finally:
        sweeper_task.cancel()
        try:
            await sweeper_task
        except asyncio.CancelledError:
            pass


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        lifespan=lifespan,
        dependencies=[Depends(enforce_rate_limit)],
    )

    cors_kwargs: dict = {
        "allow_origins": settings.cors_origin_list,
        "allow_credentials": True,
        "allow_methods": ["*"],
        "allow_headers": ["*"],
    }
    if settings.ORIGIN_REGEX:
        cors_kwargs["allow_origin_regex"] = settings.ORIGIN_REGEX
    elif settings.ENVIRONMENT == "development":
        cors_kwargs["allow_origin_regex"] = r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+)(:\d+)?$"

    app.add_middleware(CORSMiddleware, **cors_kwargs)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request, exc: Exception):
        logger.exception("Unhandled error: %s", exc)
        msg = str(exc)
        is_db_err = any(
            k in msg.lower()
            for k in ("connection refused", "could not connect", "operationalerror", "timeout", "database")
        )
        return JSONResponse(
            status_code=503 if is_db_err else 500,
            content={
                "detail": (
                    "Database unavailable. Ensure PostgreSQL is running or set DATABASE_URL=sqlite+aiosqlite:///./local_auction.db"
                    if is_db_err
                    else f"Internal server error: {type(exc).__name__}"
                )
            },
        )

    settings.upload_path.mkdir(parents=True, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=str(settings.upload_path)), name="uploads")

    app.include_router(auth.router)
    app.include_router(auctions.router)
    app.include_router(teams.router)
    app.include_router(players.router)
    app.include_router(live.router)
    app.include_router(reports.router)
    app.include_router(ws.router)

    @app.get("/api/health")
    async def health():
        db_ok = await check_db_health()
        status_code = 200 if db_ok else 503
        return JSONResponse(
            status_code=status_code,
            content={
                "status": "ok" if db_ok else "degraded",
                "database": "connected" if db_ok else "unavailable",
                "server_time": datetime.now(timezone.utc).isoformat(),
            },
        )

    return app


app = create_app()
