from .config import ObservabilityConfig, LoggingConfig, TracingConfig
from .logging import init_logging
from .tracing import init_tracing
from threading import Lock
from ..observability import metrics as metrics_module

# Prometheus registry ownership is process-global. Reuse the registered
# collectors across repeated app lifespans instead of registering duplicates.
_metrics_lock = Lock()
_metrics_by_namespace = {}

def init_observability(config: ObservabilityConfig, custom_metrics_class=None):
    """
    Hàm khởi tạo duy nhất cho toàn bộ hệ thống Observability.
    """
    # 1. Khởi tạo Log
    init_logging(config.logging)
    
    # 2. Khởi tạo Trace
    init_tracing(config)
    
    # 3. Khởi tạo Metrics (Sử dụng Base hoặc Class custom của service con)
    metrics_cls = custom_metrics_class or metrics_module.BaseMetrics
    namespace = config.service_name.replace("-", "_")

    # Preserve Prometheus metric names and monotonic values. Never clear
    # REGISTRY, which also holds collectors owned by unrelated components.
    with _metrics_lock:
        existing = _metrics_by_namespace.get(namespace)
        if existing is None:
            existing = metrics_cls(namespace=namespace)
            _metrics_by_namespace[namespace] = existing
        elif type(existing) is not metrics_cls:
            raise RuntimeError(
                "Prometheus metric namespace already belongs to a different metric class"
            )
        metrics_module.metrics = existing
        return existing
