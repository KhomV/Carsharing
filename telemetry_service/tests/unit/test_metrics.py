from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.metrics import setup_metrics


def test_metrics_endpoint_reports_request_using_route_template():
    app = FastAPI()

    @app.get("/cars/{car_id}")
    async def get_car(car_id: str) -> dict[str, str]:
        return {"car_id": car_id}

    setup_metrics(app, "telemetry_metrics_test")

    with TestClient(app) as client:
        assert client.get("/cars/car-123").status_code == 200
        response = client.get("/metrics")

    assert response.status_code == 200
    assert 'http_requests_total{method="GET",path="/cars/{car_id}",service="telemetry_metrics_test",status="200"} 1.0' in response.text
    assert "http_request_duration_seconds_bucket" in response.text
