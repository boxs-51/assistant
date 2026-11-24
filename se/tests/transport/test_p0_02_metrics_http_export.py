"""P0-02: /metrics remains wire-compatible across repeated setup."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from se.src.infrastructure.observability.config import ObservabilityConfig
from se.src.transport.gateway.api.v1.health_router import router
from se.src.transport.gateway.middleware.metris import setup_gateway_observability


def test_metrics_http_endpoint_retains_counter_and_names_after_reinit():
    config = ObservabilityConfig(service_name="p0_02_metrics_export", service_version="qa")
    first = setup_gateway_observability(config)
    first.REQUESTS_TOTAL.labels(method="GET", endpoint="/v1/sessions").inc()
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        before = client.get("/metrics")
        assert before.status_code == 200
        assert "text/plain" in before.headers["content-type"]
        text = before.text
        assert text.count("# HELP p0_02_metrics_export_requests_total ") == 1
        assert 'p0_02_metrics_export_requests_total{endpoint="/v1/sessions",method="GET"} 1.0' in text
        second = setup_gateway_observability(config)
        after = client.get("/metrics")
    assert second is first
    assert after.status_code == 200
    assert after.text.count("# HELP p0_02_metrics_export_requests_total ") == 1
    assert 'p0_02_metrics_export_requests_total{endpoint="/v1/sessions",method="GET"} 1.0' in after.text
