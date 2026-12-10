"""FastAPI application factory."""

from fastapi import FastAPI

from carhub.api.routers import health, vehicles


def create_app() -> FastAPI:
    app = FastAPI(
        title="Car Ownership Hub API",
        version="0.1.0",
        description=(
            "Vehicle recalls and complaint data from NHTSA and Transport Canada, "
            "matched to the vehicles you own."
        ),
    )
    app.include_router(health.router)
    app.include_router(vehicles.router)
    return app


app = create_app()
