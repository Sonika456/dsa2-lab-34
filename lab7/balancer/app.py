import os
import socket
import threading
import time
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)

SERVICE_HOST = os.environ.get("SERVICE_HOST", "service")
SERVICE_PORT = int(os.environ.get("SERVICE_PORT", 5000))

def resolve_instances():
    """Получаем все IP-адреса сервиса из Docker DNS."""
    try:
        infos = socket.getaddrinfo(SERVICE_HOST, SERVICE_PORT, socket.AF_INET)
        hosts = list(set(info[4][0] for info in infos))
        return [{"host": h, "port": SERVICE_PORT, "active": True} for h in hosts]
    except socket.gaierror:
        return []

pool = []
rr_counter = 0
pool_lock = threading.Lock()

def health_check_loop():
    global pool
    while True:
        # Обновляем список экземпляров из DNS
        new_pool = resolve_instances()
        with pool_lock:
            # Сохраняем статус active для известных хостов
            old_status = {i["host"]: i["active"] for i in pool}
            for inst in new_pool:
                inst["active"] = old_status.get(inst["host"], True)
            pool = new_pool

        # Проверяем health каждого
        for inst in pool:
            try:
                resp = requests.get(
                    f"http://{inst['host']}:{inst['port']}/health", timeout=1
                )
                inst["active"] = (resp.status_code == 200)
            except requests.RequestException:
                inst["active"] = False
        time.sleep(5)

@app.get('/instances')
def get_instances():
    return jsonify(pool)

@app.post('/instances')
def add_instance():
    data = request.json
    pool.append({"host": data["host"], "port": data["port"], "active": True})
    return jsonify({"ok": True})

@app.delete('/instances/<host>:<port>')
def delete_instance(host, port):
    global pool
    port = int(port)
    pool = [i for i in pool if not (i["host"] == host and i["port"] == port)]
    return jsonify({"ok": True})

@app.route('/', defaults={'path': ''}, methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH'])
@app.route('/<path:path>', methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH'])
def proxy(path):
    global rr_counter
    with pool_lock:
        active = [i for i in pool if i["active"]]
        if not active:
            return jsonify({"error": "No active instances"}), 503
        target = active[rr_counter % len(active)]
        rr_counter += 1

    url = f"http://{target['host']}:{target['port']}/{path}"
    headers = {k: v for k, v in request.headers if k.lower() != 'host'}
    try:
        resp = requests.request(
            method=request.method,
            url=url,
            headers=headers,
            data=request.get_data(),
            cookies=request.cookies,
            allow_redirects=False,
            timeout=5,
        )
        return resp.content, resp.status_code, resp.headers.items()
    except requests.RequestException as e:
        return jsonify({"error": str(e)}), 502

if __name__ == '__main__':
    t = threading.Thread(target=health_check_loop, daemon=True)
    t.start()
    app.run(host='0.0.0.0', port=8000, debug=False)