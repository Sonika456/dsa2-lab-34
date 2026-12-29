"""Нагрузка для проверки: python scripts/load.py [секунды]. Только стандартная библиотека."""
import json
import random
import sys
import time
import urllib.request

BASE = "http://localhost:8000"


def post(path, body=None):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode() if body else b"",
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req) as resp:
        return json.load(resp)


end = time.time() + int(sys.argv[1] if len(sys.argv) > 1 else 60)
while True:
    ids = [post("/orders", {"drink": random.choice(["espresso", "cappuccino", "tea"]),
                            "quantity": random.randint(1, 3)})["id"] for _ in range(5)]
    for order_id in ids[:3]:
        post(f"/orders/{order_id}/complete")
    print("создано 5, выполнено 3; первый id:", ids[0])
    if time.time() >= end:
        break
    time.sleep(1)
