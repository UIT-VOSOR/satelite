from fastapi import FastAPI

from satelite.core import health
from satelite.core.config import Settings
from satelite.core.errors import register_error_handlers
from satelite.core.logging import configure_logging
from satelite.core.middleware import RequestMiddleware
from satelite.recommendation import router as recommendation


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)

    app = FastAPI(title="VOSOR AI Service", openapi_url=None)
    app.state.settings = settings
    app.add_middleware(RequestMiddleware, internal_token=settings.internal_token.get_secret_value())
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(recommendation.router)
    return app
