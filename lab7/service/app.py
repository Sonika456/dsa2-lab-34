import os
import socket
import time
import threading
from flask import Flask, jsonify, request
import psycopg2

app = Flask(__name__)

INSTANCE_ID = os.environ.get("INSTANCE_ID", socket.gethostname())
PORT = int(os.environ.get("PORT", 5000))
DATABASE_URL = os.environ.get("DATABASE_URL", "")

# Счётчик в памяти процесса
visits_counter = 0

# Эндпоинты 
@app.get("/health")
def health():
    return {"status": "ok", "instance_id": INSTANCE_ID}

@app.get("/process")
def process():
    return {"instance_id": INSTANCE_ID}

@app.post("/visits")
def visits_post():
    global visits_counter
    if DATABASE_URL:
        # счётчик в PostgreSQL
        conn = psycopg2.connect(DATABASE_URL)
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE counters SET value = value + 1 WHERE name = 'visits'")
            conn.commit()
        finally:
            conn.close()
        return {"instance_id": INSTANCE_ID, "ok": True}
    else:
        # счётчик в памяти
        visits_counter += 1
        return {"instance_id": INSTANCE_ID, "count": visits_counter}

@app.get("/visits")
def visits_get():
    if DATABASE_URL:
        conn = psycopg2.connect(DATABASE_URL)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT value FROM counters WHERE name = 'visits'")
                value = cur.fetchone()[0]
        finally:
            conn.close()
        return {"instance_id": INSTANCE_ID, "count": value}
    else:
        return {"instance_id": INSTANCE_ID, "count": visits_counter}


# Фоновая задача с распределённой блокировкой
JOB_KEY = 7001

def job_loop():
    while True:
        try:
            conn = psycopg2.connect(DATABASE_URL)
            conn.autocommit = False
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_try_advisory_xact_lock(%s)", (JOB_KEY,))
                    locked = cur.fetchone()[0]
                    if not locked:
                        print(f"[{INSTANCE_ID}] Блокировка занята, пропуск")
                        conn.commit()
                        continue

                    slot = int(time.time()) // 10 * 10
                    cur.execute(
                        "SELECT 1 FROM job_runs WHERE slot = %s", (slot,)
                    )
                    if cur.fetchone() is None:
                        cur.execute(
                            "INSERT INTO job_runs (slot, instance_id, started_at) "
                            "VALUES (%s, %s, now())",
                            (slot, INSTANCE_ID),
                        )
                        print(f"[{INSTANCE_ID}] Задача выполнена, slot={slot}")
                    else:
                        print(f"[{INSTANCE_ID}] Задача уже выполнена для slot={slot}")
                conn.commit()
            finally:
                conn.close()
        except Exception as e:
            print(f"[{INSTANCE_ID}] Ошибка в job_loop: {e}")
        time.sleep(10)

if __name__ == "__main__":
    if DATABASE_URL:
        t = threading.Thread(target=job_loop, daemon=True)
        t.start()
    app.run(host="0.0.0.0", port=PORT, debug=False)