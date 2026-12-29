"""Сервис заказов кофейни."""
import asyncio
import time
from enum import Enum
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from app.logging_config import setup_logger
from app.metrics import (HTTP_DURATION, HTTP_REQUESTS, ORDERS_CREATED,
                         ORDERS_IN_PROGRESS)

PRICES = {"espresso": 150, "cappuccino": 220, "tea": 120}
PAYMENT_SECONDS = 0.2
EXCLUDED_PATHS = {"/metrics", "/health"}


class Drink(str, Enum):
    espresso = "espresso"
    cappuccino = "cappuccino"
    tea = "tea"


class OrderIn(BaseModel):
    drink: Drink
    quantity: int = Field(ge=1, le=10, strict=True)


class Order(BaseModel):
    id: UUID
    drink: Drink
    quantity: int
    total: int
    status: str


app = FastAPI(title="Кофейня")
logger = setup_logger()
orders: dict[UUID, Order] = {}


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    if request.url.path in EXCLUDED_PATHS:
        return await call_next(request)
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        path = route.path if route else "unmatched"
        HTTP_REQUESTS.labels(request.method, path, str(status)).inc()
        HTTP_DURATION.labels(request.method, path).observe(time.perf_counter() - start)


async def pay(order_id: UUID, total: int) -> None:
    """Имитация оплаты: 200 мс, всегда успешна."""
    await asyncio.sleep(PAYMENT_SECONDS)


@app.post("/orders", status_code=201, response_model=Order)
async def create_order(data: OrderIn) -> Order:
    order_id = uuid4()  # идентификатор создаётся до оплаты
    total = PRICES[data.drink.value] * data.quantity
    await pay(order_id, total)
    order = Order(id=order_id, drink=data.drink, quantity=data.quantity,
                  total=total, status="in_progress")
    orders[order_id] = order
    ORDERS_CREATED.labels(data.drink.value).inc()
    ORDERS_IN_PROGRESS.inc()
    logger.info("order_created", extra={"order_id": str(order_id)})
    return order


@app.post("/orders/{order_id}/complete", response_model=Order)
async def complete_order(order_id: UUID) -> Order:
    order = orders.get(order_id)
    if order is None:
        raise HTTPException(404, "order not found")
    if order.status == "completed":
        raise HTTPException(409, "order already completed")
    order.status = "completed"
    ORDERS_IN_PROGRESS.dec()
    logger.info("order_completed", extra={"order_id": str(order_id)})
    return order


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
