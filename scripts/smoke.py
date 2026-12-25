"""Exercise the local dashboard proxy and API using an isolated database."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=15) as response:
        return response.read()


def wait_for(url):
    for _ in range(80):
        try:
            return request(url)
        except OSError:
            time.sleep(0.5)
    raise RuntimeError("Service did not start: " + url)


with tempfile.TemporaryDirectory() as tmp:
    os.environ["TMS_API_KEY"] = ""
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["TMS_POLL"] = "false"
    os.environ["DATABASE_URL"] = "sqlite:///" + (Path(tmp) / "smoke.db").as_posix()
    import uvicorn
    from app.main import app
    from app.database import engine

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=18000, access_log=False))
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    vite = None
    try:
        wait_for("http://127.0.0.1:18000/api/health")
        env = os.environ.copy()
        env["VITE_BACKEND_URL"] = "http://127.0.0.1:18000"
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        vite = subprocess.Popen(["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1",
                                 "--port", "15173", "--strictPort"], cwd=root / "frontend",
                                env=env, creationflags=flags, stdout=subprocess.DEVNULL)
        wait_for("http://127.0.0.1:15173/")
        base = "http://127.0.0.1:15173/api"
        cases = json.loads(request(base + "/cases?status=open"))
        ident = cases["data"][0]["id"]
        request(base + f"/cases/{ident}/turn", {"text": "prepaid"})
        request(base + f"/cases/{ident}/turn", {"text": "YES"})
        result = json.loads(request(base + f"/cases/{ident}"))
        assert result["status"] == "prepaid" and result["actions"][0]["status"] == "done"
        print("Smoke test passed: frontend, proxy, backend, database and confirmation flow.")
    finally:
        if vite:
            vite.terminate()
            vite.wait(timeout=10)
        server.should_exit = True
        worker.join(timeout=15)
        engine.dispose()
