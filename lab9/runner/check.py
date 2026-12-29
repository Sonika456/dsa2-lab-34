"""Контрольные запросы к отдельному экземпляру приложения перед нагрузкой."""
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families
from app.main import app

directory = Path("results")
directory.mkdir(exist_ok=True)
client = TestClient(app)
assert client.get("/health").json() == {"status": "ok"}
orders = []
for drink, qty, price in (("tea", 2, 240), ("espresso", 1, 150), ("cappuccino", 10, 2200),
                          ("tea", 1, 120), ("espresso", 3, 450)):
    result = client.post("/orders", json={"drink": drink, "quantity": qty})
    item = result.json()
    assert result.status_code == 201 and item["status"] == "in_progress"
    assert item["total"] == price and item["drink"] == drink and item["quantity"] == qty
    orders.append(item)
(directory / "tea.json").write_text(json.dumps(orders[0], indent=4))

def complete(order_id):
    return client.post(f"/orders/{order_id}/complete")

for item in orders[:3]:
    result = complete(item["id"])
    assert result.status_code == 200 and result.json()["status"] == "completed"
assert complete(orders[0]["id"]).status_code == 409
assert complete(uuid4()).status_code == 404
for drink, qty in (("tea", 0), ("tea", 11), ("juice", 1), ("tea", 1.5), ("tea", "1"), ("tea", True)):
    assert client.post("/orders", json={"drink": drink, "quantity": qty}).status_code == 422
client.get("/metrics")
raw = client.get("/metrics").text
samples = [s for f in text_string_to_metric_families(raw) for s in f.samples]
counts = {s.labels["status"]: s.value for s in samples if s.name == "http_requests_total"}
assert counts == {"201": 5, "200": 3, "409": 1, "404": 1, "422": 6}
assert [s.value for s in samples if s.name == "orders_in_progress"] == [2]
assert {s.labels["path"]: s.value for s in samples if s.name == "http_request_duration_seconds_count"} == {
    "/orders": 11, "/orders/{order_id}/complete": 5}
assert not any("order_id" in s.labels for s in samples)
(directory / "checks.txt").write_text("\n".join(
    line for line in raw.splitlines() if line.startswith(("http_requests_total{", "orders_in_progress "))))
print("Контрольная серия пройдена. Коды 201, 200, 409, 404, 422 и метрики проверены.")
