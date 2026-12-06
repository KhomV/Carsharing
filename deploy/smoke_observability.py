"""Verify that every application service exposes Prometheus metrics."""
import time
from urllib.error import URLError
from urllib.request import urlopen

REQUEST_TIMEOUT_SECONDS = 3
SERVICE_READY_TIMEOUT_SECONDS = 15
RETRY_INTERVAL_SECONDS = 0.5


SERVICES = {
    "rental_service": 8001,
    "booking_service": 8002,
    "payment_service": 8003,
    "telemetry_service": 8004,
    "auth_service": 8005,
    "license_service": 8006,
    "vehicle_condition_service": 8007,
    "support_service": 8008,
}


def verify_service_metrics(service: str, port: int) -> None:
    url = f"http://127.0.0.1:{port}/metrics"
    deadline = time.monotonic() + SERVICE_READY_TIMEOUT_SECONDS
    last_error: OSError | URLError | None = None

    while time.monotonic() < deadline:
        try:
            with urlopen(url, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                metrics = response.read().decode()
            if "http_requests_total" not in metrics:
                raise RuntimeError(f"{service} returned no HTTP request metrics")
            print(f"{service}: /metrics OK")
            return
        except (OSError, URLError) as error:
            last_error = error
            time.sleep(RETRY_INTERVAL_SECONDS)

    raise RuntimeError(
        f"{service} did not expose metrics at {url} within "
        f"{SERVICE_READY_TIMEOUT_SECONDS}s: {last_error}"
    ) from last_error


def main() -> None:
    for service, port in SERVICES.items():
        verify_service_metrics(service, port)


if __name__ == "__main__":
    main()
