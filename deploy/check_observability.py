"""Check metrics AND centralized logs from inside the Compose network.

Run from the project directory:
  docker compose --env-file .env.server -f compose.server.yaml \
    -f compose.observability.yaml exec -T auth_service python - \
    < deploy/check_observability.py

Only reads APIs and generates GET requests with a random, non-sensitive marker.
No accounts, bookings, rentals, photos or payments are changed.
"""
import json
import time
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4


SERVICES = (
    "rental_service", "booking_service", "payment_service", "telemetry_service",
    "auth_service", "license_service", "vehicle_condition_service", "support_service",
)
http = build_opener(ProxyHandler({}))


def read(url):
    with http.open(url, timeout=10) as response:
        return response.read().decode()


def json_get(base, path, **params):
    query = "?" + urlencode(params) if params else ""
    return json.loads(read(base + path + query))


def wait_for(description, check, timeout=90):
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            result = check()
            if result:
                print("PASS:", description, flush=True)
                return result
        except (OSError, ValueError, KeyError, AssertionError) as error:
            last_error = error
        time.sleep(3)
    raise RuntimeError(f"Timed out: {description}; last error: {last_error}")


def main():
    marker = "observability-check-" + uuid4().hex
    started_ns = time.time_ns()
    for service in SERVICES:
        base = f"http://{service}:8000"
        read(base + "/openapi.json?" + urlencode({"check": marker}))
        metrics = read(base + "/metrics")
        assert f'service="{service}"' in metrics, service
        assert "http_requests_total" in metrics, service
        assert "http_request_duration_seconds_bucket" in metrics, service
        print(f"PASS: {service} counter and latency histogram", flush=True)

    def check_targets():
        data = json_get("http://prometheus:9090", "/api/v1/targets")
        targets = {
            target["labels"].get("service"): target["health"]
            for target in data["data"]["activeTargets"]
        }
        missing = [service for service in SERVICES if targets.get(service) != "up"]
        assert not missing, f"Targets not UP: {missing}"
        return True

    wait_for("Prometheus scrapes all eight services", check_targets)

    def check_stored_metrics():
        data = json_get(
            "http://prometheus:9090", "/api/v1/query",
            query='sum by (service) (http_requests_total{path="/openapi.json"})',
        )
        seen = {
            row["metric"].get("service") for row in data["data"]["result"]
            if float(row["value"][1]) > 0
        }
        missing = sorted(set(SERVICES) - seen)
        assert not missing, f"No stored metrics for: {missing}"
        return True

    wait_for("Prometheus stores request metrics for all eight services", check_stored_metrics)

    def check_logs():
        data = json_get(
            "http://loki:3100", "/loki/api/v1/query_range",
            query='{job="carsharing"} |= "' + marker + '"',
            start=str(started_ns - 5_000_000_000), end=str(time.time_ns()), limit="1000",
        )
        seen = {
            stream["stream"].get("service")
            for stream in data["data"]["result"] if stream["values"]
        }
        missing = sorted(set(SERVICES) - seen)
        assert not missing, f"No fresh centralized logs for: {missing}"
        return True

    wait_for("Alloy delivers fresh logs from all eight services to Loki", check_logs)
    def check_grafana():
        health = json_get("http://grafana:3000", "/grafana/api/health")
        assert health["database"] == "ok", "Grafana database is not ready"
        return True

    wait_for("Grafana database and HTTP API", check_grafana)
    print("PASS: practical work 10 metrics and centralized logging", flush=True)


if __name__ == "__main__":
    main()
