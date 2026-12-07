import time

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.middleware.base import RequestResponseEndpoint
from starlette.routing import Match


HTTP_REQUESTS = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ("service", "method", "path", "status"),
)
HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ("service", "method", "path"),
)


def _route_template(app: FastAPI, request: Request) -> str:
    for route in app.routes:
        match, _ = route.matches(request.scope)
        if match == Match.FULL:
            return getattr(route, "path", "unmatched")
    return "unmatched"


def setup_metrics(app: FastAPI, service_name: str) -> None:
    @app.middleware("http")
    async def record_http_metrics(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if request.url.path == "/metrics":
            return await call_next(request)

        started_at = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            path = _route_template(app, request)
            labels = (service_name, request.method, path)
            HTTP_REQUESTS.labels(*labels, str(status_code)).inc()
            HTTP_REQUEST_DURATION.labels(*labels).observe(
                time.perf_counter() - started_at
            )

    async def metrics() -> Response:
        return Response(
            generate_latest(),
            headers={"Content-Type": CONTENT_TYPE_LATEST},
        )

    app.add_api_route("/metrics", metrics, methods=["GET"], include_in_schema=False)
