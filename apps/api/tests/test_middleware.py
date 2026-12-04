from __future__ import annotations

from fastapi.testclient import TestClient

from azra_api.core.config import Settings
from azra_api.main import create_app


def test_generates_request_id_when_absent(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert len(response.headers["X-Request-ID"]) == 36


def test_echoes_valid_incoming_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "abc12345-trace"})

    assert response.headers["X-Request-ID"] == "abc12345-trace"


def test_replaces_malformed_incoming_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "bad id\r\nx"})

    assert response.headers["X-Request-ID"] != "bad id\r\nx"
    assert len(response.headers["X-Request-ID"]) == 36


def test_security_headers_on_api_responses(client: TestClient) -> None:
    headers = client.get("/api/v1/health").headers

    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"


def test_cors_allows_only_configured_origin(client: TestClient) -> None:
    allowed = client.options(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    denied = client.options(
        "/api/v1/health",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )

    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in denied.headers


def test_unhandled_error_returns_500_with_request_id_and_no_details(settings: Settings) -> None:
    app = create_app(settings)

    def boom() -> None:
        raise RuntimeError("secret internal detail")

    app.add_api_route("/api/v1/_test/boom", boom)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/_test/boom", headers={"X-Request-ID": "trace-12345678"})

    assert response.status_code == 500
    assert response.headers["X-Request-ID"] == "trace-12345678"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.json() == {"detail": "Internal server error", "request_id": "trace-12345678"}
    assert "secret internal detail" not in response.text
