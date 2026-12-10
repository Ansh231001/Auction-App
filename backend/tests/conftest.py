import os
import tempfile
from pathlib import Path
import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
async def test_env(tmp_path: Path):
    db_file = tmp_path / "test_auction.db"
    test_db_url = os.environ.get("TEST_DATABASE_URL", f"sqlite+aiosqlite:///{db_file.as_posix()}")

    os.environ["DATABASE_URL"] = test_db_url
    os.environ["UPLOAD_DIR"] = str(tmp_path / "uploads")
    os.environ["RATE_LIMIT_PER_MINUTE"] = "0"
    os.environ["BID_RATE_LIMIT_PER_MINUTE"] = "0"

    from app.config import get_settings
    from app.database import Base, get_engine, get_session_factory, reset_engine_cache
    from app.seed import seed_default_data

    get_settings.cache_clear()
    reset_engine_cache()

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    factory = get_session_factory()
    async with factory() as db:
        auction_id = await seed_default_data(db)

    from app.main import create_app

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {
            "app": app,
            "client": client,
            "auction_id": auction_id,
            "db_url": test_db_url,
            "factory": factory,
        }

    await engine.dispose()
    reset_engine_cache()
    get_settings.cache_clear()
