import asyncio

from fastapi import APIRouter, FastAPI

from app.metrics import setup_metrics


def asgi_get(app: FastAPI, path: str) -> tuple[int, bytes]:
    async def send_request() -> tuple[int, bytes]:
        messages: list[dict] = []
        request_sent = False

        async def receive() -> dict:
            nonlocal request_sent
            if request_sent:
                return {"type": "http.disconnect"}
            request_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict) -> None:
            messages.append(message)

        raw_path = path.encode()
        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": path,
            "raw_path": raw_path,
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"testserver")],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        await app(scope, receive, send)
        status = next(
            message["status"]
            for message in messages
            if message["type"] == "http.response.start"
        )
        body = b"".join(
            message.get("body", b"")
            for message in messages
            if message["type"] == "http.response.body"
        )
        return status, body

    return asyncio.run(send_request())


def test_metrics_endpoint_reports_request_using_route_template():
    app = FastAPI()
    router = APIRouter(prefix="/api")

    @router.get("/cars/{car_id}")
    async def get_car(car_id: str) -> dict[str, str]:
        return {"car_id": car_id}

    app.include_router(router)
    setup_metrics(app, "telemetry_metrics_test")

    status, _ = asgi_get(app, "/api/cars/car-123")
    metrics_status, metrics_body = asgi_get(app, "/metrics")

    assert status == 200
    assert metrics_status == 200
    metrics = metrics_body.decode()
    assert 'http_requests_total{method="GET",path="/api/cars/{car_id}",service="telemetry_metrics_test",status="200"} 1.0' in metrics
    assert "http_request_duration_seconds_bucket" in metrics
