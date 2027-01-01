from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from satelite.core import health
from satelite.core.config import Settings
from satelite.core.database import create_pool
from satelite.core.errors import register_error_handlers
from satelite.core.logging import configure_logging
from satelite.core.middleware import RequestMiddleware
from satelite.helpdesk import router as helpdesk
from satelite.helpdesk.checkpoint import create_checkpointer
from satelite.recommendation import router as recommendation


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)

    pool = create_pool(settings.database_url.get_secret_value())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # Không chờ kết nối: DB lỗi thì Recommendation vẫn phải chạy được
        pool.open(wait=False)
        yield
        pool.close()

    app = FastAPI(title="VOSOR AI Service", openapi_url=None, lifespan=lifespan)
    app.state.settings = settings
    app.state.checkpointer = create_checkpointer(pool)
    app.add_middleware(RequestMiddleware, internal_token=settings.internal_token.get_secret_value())
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(recommendation.router)
    app.include_router(helpdesk.router)
    return app
