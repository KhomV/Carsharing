import time

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.middleware.base import RequestResponseEndpoint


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
    def find_template(route, prefix: str = "") -> str | None:
        direct_path = getattr(route, "path", None)
        if direct_path is not None:
            template = prefix + direct_path
            path_regex = getattr(route, "path_regex", None)
            methods = getattr(route, "methods", None)
            if (
                path_regex is not None
                and path_regex.match(request.url.path)
                and (methods is None or request.method in methods)
            ):
                return template
            return None

        original_router = getattr(route, "original_router", None)
        include_context = getattr(route, "include_context", None)
        if original_router is not None:
            nested_prefix = prefix
            if include_context is not None:
                nested_prefix += getattr(include_context, "prefix", "")
            for nested_route in original_router.routes:
                template = find_template(nested_route, nested_prefix)
                if template is not None:
                    return template
        return None

    for route in app.routes:
        template = find_template(route)
        if template is not None:
            return template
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
