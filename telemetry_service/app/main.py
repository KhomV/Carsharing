from fastapi import FastAPI

from app.endpoints.telemetry_router import telemetry_router
from app.metrics import setup_metrics


app = FastAPI(
    title="Сервис телеметрии",
)

app.include_router(
    telemetry_router,
    prefix="/api",
)

setup_metrics(app, "telemetry_service")
