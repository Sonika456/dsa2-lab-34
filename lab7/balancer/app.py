import threading
import time
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)

# Начальный пул экземпляров
pool = [
    {"host": "localhost", "port": 5001, "active": True},
    {"host": "localhost", "port": 5002, "active": True},
    {"host": "localhost", "port": 5003, "active": True},
]

rr_counter = 0
pool_lock = threading.Lock()

# Фоновая проверка работоспособности (health check)
def health_check_loop():
    while True:
        for inst in pool:
            try:
                resp = requests.get(f"http://{inst['host']}:{inst['port']}/health", timeout=1)
                inst['active'] = (resp.status_code == 200)
            except requests.RequestException:
                inst['active'] = False
        time.sleep(5)

# Маршруты управления пулом
@app.get('/instances')
def get_instances():
    return jsonify(pool)

@app.post('/instances')
def add_instance():
    data = request.json
    pool.append({"host": data['host'], "port": data['port'], "active": True})
    return jsonify({"ok": True})

@app.delete('/instances/<host>:<port>')
def delete_instance(host, port):
    global pool
    port = int(port)
    pool = [i for i in pool if not (i['host'] == host and i['port'] == port)]
    return jsonify({"ok": True})

# Проксирование всех остальных запросов (round robin)
@app.route('/', defaults={'path': ''}, methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH'])
@app.route('/<path:path>', methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH'])
def proxy(path):
    global rr_counter
    
    with pool_lock:
        active = [i for i in pool if i['active']]
        if not active:
            return jsonify({"error": "No active instances"}), 503
        
        target = active[rr_counter % len(active)]
        rr_counter += 1

    url = f"http://{target['host']}:{target['port']}/{path}"
    
    # Фильтруем заголовок Host, чтобы не ломать маршрутизацию на целевом сервере
    headers = {k: v for k, v in request.headers if k.lower() != 'host'}
    
    try:
        resp = requests.request(
            method=request.method,
            url=url,
            headers=headers,
            data=request.get_data(),
            cookies=request.cookies,
            allow_redirects=False,
            timeout=5
        )
        return resp.content, resp.status_code, resp.headers.items()
    except requests.RequestException as e:
        return jsonify({"error": str(e)}), 502

if __name__ == '__main__':
    # Запускаем фоновый поток проверки
    t = threading.Thread(target=health_check_loop, daemon=True)
    t.start()
    app.run(host='0.0.0.0', port=8000, debug=False)