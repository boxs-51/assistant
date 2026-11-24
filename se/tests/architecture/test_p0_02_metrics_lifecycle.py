"""P0-02-METRICS-FIX: RED-first app bootstrap and Prometheus registration."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from prometheus_client import REGISTRY, generate_latest

from se.src.infrastructure.config.schemas import ConfigSchema
from se.src.infrastructure.observability import init_observability
from se.src.infrastructure.observability.config import ObservabilityConfig
from se.src.infrastructure.observability.metrics import BaseMetrics
from se.src.transport.gateway.middleware.metris import (
    GatewayMetrics,
    setup_gateway_observability,
)


def config(namespace):
    return ObservabilityConfig(service_name=namespace, service_version="test")


def test_m01_same_gateway_bootstrap_reuses_collectors_after_restart():
    cfg = config("p0_02_metrics_m01")
    first = setup_gateway_observability(cfg)
    first.REQUESTS_TOTAL.labels(method="GET", endpoint="/health").inc()
    second = setup_gateway_observability(cfg)
    assert second is first, "Same-process Gateway restart cannot re-register metrics"
    text = generate_latest(REGISTRY).decode("utf8")
    assert text.count("# HELP p0_02_metrics_m01_requests_total ") == 1
    assert 'p0_02_metrics_m01_requests_total{endpoint="/health",method="GET"} 1.0' in text


def test_m02_simultaneous_setup_is_single_registration():
    cfg = config("p0_02_metrics_m02")
    with ThreadPoolExecutor(max_workers=6) as threads:
        results = list(threads.map(lambda _: init_observability(cfg, GatewayMetrics), range(12)))
    assert len({id(x) for x in results}) == 1
    assert generate_latest(REGISTRY).decode("utf8").count(
        "# HELP p0_02_metrics_m02_requests_total "
    ) == 1


def test_m03_distinct_namespaces_preserve_metrics_endpoint():
    left = setup_gateway_observability(config("p0_02_metrics_m03_a"))
    right = setup_gateway_observability(config("p0_02_metrics_m03_b"))
    assert left is not right
    text = generate_latest(REGISTRY).decode("utf8")
    for name in ("p0_02_metrics_m03_a", "p0_02_metrics_m03_b"):
        assert text.count(f"# HELP {name}_requests_total ") == 1


def test_m04_same_namespace_different_metric_class_fails_closed():
    cfg = config("p0_02_metrics_m04")
    first = init_observability(cfg, BaseMetrics)
    assert isinstance(first, BaseMetrics)
    with pytest.raises(RuntimeError, match="metric"):
        init_observability(cfg, GatewayMetrics)
    assert generate_latest(REGISTRY).decode("utf8").count(
        "# HELP p0_02_metrics_m04_requests_total "
    ) == 1
