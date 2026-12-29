"""Заполняет шаблон только данными текущего запуска. В архив входит экспорт Grafana."""
from datetime import datetime
import json
import os
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from docx import Document
from docx.shared import Cm
from prometheus_client.parser import text_string_to_metric_families

folder = Path("results")
doc = Document("runner/template.docx")
paragraphs = doc.paragraphs
fields = {p.text: p.runs[0] for p in paragraphs if p.text.startswith("@") and p.text.endswith("@")}

def put(index, text):
    fields.pop(f"@{index}@").text = text

def cell(table, row, col, value):
    doc.tables[table].cell(row, col).paragraphs[0].runs[0].text = str(value)

def read(name):
    return (folder / name).read_text().strip()

def num(value, digits=2):
    return f"{value:.{digits}f}".rstrip("0").rstrip(".").replace(".", ",")

def verify_rule(name, state):
    groups = json.loads(read(name))["groups"]
    assert any(r["name"] == "ServiceDown" and r["state"] == state for g in groups for r in g["rules"])

repo = "https://github.com/" + os.environ["GITHUB_REPOSITORY"]
put(28, f"Для сервиса использован Python 3.12. Проект находится в папке lab9 репозитория {repo}. Сценарий проверки записан в .github/workflows/lab9.yml.")
put(55, read("tea.json"))
put(83, read("checks.txt"))
raw = read("containers.json")
containers = json.loads(raw) if raw.startswith("[") else [json.loads(s) for s in raw.splitlines()]
assert len(containers) == 3 and all(c["State"] == "running" for c in containers)
for row, container in enumerate(sorted(containers, key=lambda x:x["Service"]), 1):
    for col, key in enumerate(("Name","Image","State")):
        cell(4, row, col, container[key])
put(99, "\n".join(f'{c["Name"]}    {c["Status"]}' for c in containers))

series = len(read("load.txt").splitlines())
created, done, active = series * 5, series * 3, series * 2
raw = read("metrics.txt")
samples = [s for f in text_string_to_metric_families(raw) for s in f.samples]
drinks = {s.labels["drink"]: int(s.value) for s in samples if s.name == "orders_created_total"}
status = {s.labels["status"]: int(s.value) for s in samples if s.name == "http_requests_total"}
assert series > 0 and sum(drinks.values()) == created
assert [s.value for s in samples if s.name == "orders_in_progress"] == [active]
assert status == {"201": created, "200": done}
put(107, f"Число серий за время проверки составило {series}. В каждой серии создавалось пять заказов. Три заказа завершались, ещё два оставались в работе.")
rows = [(f"{series} × 5", created), (f"{series} × 3", done),
        (f"{created} − {done}", active), (f"{created} + {done}", created + done)]
for row, (expression, amount) in enumerate(rows, 1):
    cell(5, row, 1, expression)
    cell(5, row, 2, amount)
put(110, "\n".join(s for s in raw.splitlines() if s.startswith(("orders_created_total{", "orders_in_progress "))))
put(111, f"Суммарное число заказов по напиткам равно {created}. Метрика orders_in_progress совпала с расчётным остатком ({active}).")
lines = read("order.txt").splitlines()
events = [json.loads(line[line.index("{"):]) for line in lines if "{" in line]
assert [e["event"] for e in events] == ["order_created", "order_completed"]
assert events[0]["order_id"] == events[1]["order_id"] == read("load.txt").splitlines()[0].split()[-1]
put(114, "\n".join(lines))
t1, t2 = [datetime.fromisoformat(e["timestamp"]) for e in events]
put(115, f"Обе записи содержат одинаковый UUID. От создания до завершения заказа прошло около {num((t2 - t1).total_seconds(), 3)} с. В этот интервал входит создание остальных заказов серии.")

graphs = json.loads(read("graphs.json"))
rates = {entry["metric"]["path"]: num(float(entry["value"][1])) for entry in graphs["Запросы в секунду"]}
ratio = num(float(graphs["Доля ошибок"][0]["value"][1]))
p95 = num(float(graphs["Время ответа"][0]["value"][1]), 3)
r1, r2 = rates["/orders"], rates["/orders/{order_id}/complete"]
put(132, f"Нагрузка повторена. По данным Prometheus за последнюю минуту частота создания заказов составила {r1} запроса/с, а выполнения – {r2} запроса/с.")
put(135, f"Доля ответов с кодами 5xx в момент считывания данных составила {ratio} %. Значение получено по приросту счётчиков за минуту.")
put(136, f"Оценка 95-го процентиля времени создания заказа составила {p95} с. Функция histogram_quantile вычисляет эту величину по интервалам гистограммы. В длительность запроса входит ожидание оплаты в течение 0,2 с.")
put(162, f"При выполнении нагрузки создано заказов – {created}, завершено – {done}. Число заказов в работе составило {active}. Результат подтверждён метрикой orders_in_progress.")
put(163, f"Prometheus опрашивал сервис каждые 5 секунд. На панели «Кофейня» показаны частоты обращений к обоим маршрутам. При повторной нагрузке доля ошибок 5xx составила {ratio} %, а 95-й процентиль времени создания заказа – {p95} с.")
for index in (1,2):
    verify_rule(f"firing-{index}.json","firing")
    verify_rule(f"resolved-{index}.json","inactive")
for i, name, width in [(102,"targets",16), (133,"grafana",16), (147,"firing-1",16),
                       (152,"resolved-1",16), (156,"firing-2",15.6), (158,"resolved-2",15.6)]:
    paragraphs[i].add_run().add_picture(str(folder / (name + ".png")), width=Cm(width))
assert not fields and len(doc.inline_shapes) == 6
doc.save(folder / "report.docx")
with ZipFile(folder / "lab9-project.zip", "w", compression=ZIP_DEFLATED) as z:
    for name in ("app", "grafana", "prometheus", "scripts"):
        for p in sorted(Path(name).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                if p.as_posix() == "grafana/dashboard.json":
                    z.write(folder / "dashboard.json", p.as_posix())
                else:
                    z.write(p)
    for name in ("Dockerfile", "docker-compose.yml", "requirements.txt", "README-lab9.md"):
        z.write(name)
print("В results готовы report.docx и lab9-project.zip.")
