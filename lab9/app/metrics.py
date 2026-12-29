"""Технические метрики и метрики бизнес-процесса."""
from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS = Counter(
    "http_requests_total", "Число обработанных HTTP-запросов",
    ["method", "path", "status"],
)
HTTP_DURATION = Histogram(
    "http_request_duration_seconds", "Длительность обработки запроса",
    ["method", "path"],
    buckets=(0.01, 0.05, 0.1, 0.2, 0.25, 0.3, 0.5, 1.0, 2.5, 5.0),
)
ORDERS_CREATED = Counter("orders_created_total", "Число созданных заказов", ["drink"])
ORDERS_IN_PROGRESS = Gauge("orders_in_progress", "Число заказов в статусе in_progress")
