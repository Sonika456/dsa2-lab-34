"""Проверка данных по API и снимки интерфейсов во время запуска."""
from pathlib import Path
import math
import json
import sys
import time

import requests
from playwright.sync_api import sync_playwright

folder = Path("results")
prom = "http://127.0.0.1:9090"
grafana = "http://127.0.0.1:3000"
app = "http://127.0.0.1:8000"
mode = sys.argv[1]
cycle = sys.argv[2] if len(sys.argv) > 2 else ""

def save(name, value):
    (folder / name).write_text(json.dumps(value, ensure_ascii=False, indent=2))

def api(endpoint, **params):
    response = requests.get(prom + "/api/v1/" + endpoint, params=params, timeout=8)
    response.raise_for_status()
    return response.json()["data"]

def wait_for(check, goal, seconds=100):
    end = time.monotonic() + seconds
    message = ""
    while time.monotonic() < end:
        try:
            if check():
                return
        except (requests.RequestException, ValueError, KeyError) as error:
            message = str(error)
        time.sleep(2)
    raise RuntimeError(f"Не дождались состояния {goal}. {message}")

def up():
    return any(t["labels"].get("job") == "app" and t["health"] == "up"
               for t in api("targets")["activeTargets"])

def rule_is(state):
    data = api("rules")
    for group in data["groups"]:
        for rule in group["rules"]:
            if rule["name"] == "ServiceDown" and rule["state"] == state:
                if state == "inactive" and not up():
                    return False
                save(f"{mode}-{cycle}.json", data)
                return True
    return False

def export():
    r = requests.get(grafana + "/api/dashboards/uid/coffee", auth=("admin","admin"), timeout=8)
    r.raise_for_status()
    dashboard = r.json()["dashboard"]
    if len(dashboard["panels"]) != 3 or dashboard["title"] != "Кофейня":
        return False
    save("dashboard.json", dashboard)
    return True

def read_graphs():
    data = {}
    dashboard = json.loads((folder / "dashboard.json").read_text())
    for panel in dashboard["panels"]:
        query = panel["targets"][0]["expr"]
        values = api("query", query=query)["result"]
        if not values or not all(math.isfinite(float(x["value"][1])) for x in values):
            return False
        data[panel["title"]] = values
    if len(data["Запросы в секунду"]) != 2:
        return False
    save("graphs.json", data)
    return True

if mode == "ready":
    wait_for(lambda: requests.get(app + "/health", timeout=5).json()["status"] == "ok", "FastAPI")
    wait_for(up, "app UP")
    wait_for(export, "панель Grafana")
    print("Сервис доступен. Prometheus собирает данные. Панель экспортирована.")
    sys.exit(0)

if mode == "dashboard":
    wait_for(read_graphs, "все три графика", seconds=40)
else:
    state = {"firing": "firing", "resolved": "inactive"}[mode]
    wait_for(lambda: rule_is(state), state)
    print(f"Цикл {cycle}. ServiceDown — {state}")

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 900}, locale="en-US")
    def picture(name, height):
        page.screenshot(path=str(folder / name), clip={"x": 0, "y": 0, "width": 1440, "height": height})
    try:
        if mode == "dashboard":
            login = page.request.post(grafana + "/login", data={"user":"admin", "password":"admin"})
            if not login.ok:
                raise RuntimeError("Не удалось войти в Grafana")
            page.goto(grafana + "/d/coffee?from=now-5m&to=now&kiosk", wait_until="domcontentloaded")
            for title in ("Запросы в секунду", "Доля ошибок", "Время ответа"):
                page.get_by_text(title, exact=True).first.wait_for(timeout=45000)
            page.wait_for_timeout(6500)
            picture("grafana.png", 780)
            page.goto(prom + "/targets")
            page.get_by_text("app:8000", exact=False).first.wait_for()
            page.wait_for_timeout(2400)
            picture("targets.png", 340)
        else:
            page.goto(prom + "/alerts")
            service = page.get_by_text("ServiceDown", exact=False).first
            service.wait_for()
            if mode == "firing":
                service.click()
            page.wait_for_timeout(2000)
            picture(f"{mode}-{cycle}.png", 630 if mode == "firing" else 320)
    except Exception:
        page.screenshot(path=str(folder / "problem.png"))
        raise
    finally:
        browser.close()
