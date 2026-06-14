from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.request
import sys
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from relay_station.config import load_settings
from relay_station.db import Database
from relay_station.http_app import RelayHTTPServer


BASE_URL = "http://127.0.0.1:8765"


class Client:
    def __init__(self) -> None:
        jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def request(self, path: str, method: str = "GET", payload: dict | None = None, token: str | None = None) -> dict:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(urljoin(BASE_URL, path), data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"{method} {path} failed: {exc.code} {body}") from exc


def main() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="relay-station-test-"))
    old_env = {key: os.environ.get(key) for key in ["HOST", "PORT", "DATA_DIR", "DB_PATH", "APP_SECRET"]}
    os.environ["HOST"] = "127.0.0.1"
    os.environ["PORT"] = "8765"
    os.environ["DATA_DIR"] = str(temp_dir)
    os.environ["DB_PATH"] = str(temp_dir / "test.sqlite3")
    os.environ["APP_SECRET"] = "integration-test-secret"

    settings = load_settings()
    db = Database(settings.db_path)
    db.init_schema()
    db.seed(settings)
    server = RelayHTTPServer((settings.host, settings.port), settings, db)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.3)

    try:
        client = Client()
        assert client.request("/healthz")["ok"] is True
        assert "AI API 中转站" in urllib.request.urlopen(BASE_URL + "/app", timeout=10).read().decode("utf-8")
        login = client.request("/api/auth/login", "POST", {"username": "admin", "password": "admin123456"})
        assert login["role"] == "admin"
        token = client.request("/api/auth/token/reset", "POST", {})["token"]
        chat = client.request(
            "/api/v1/llm/chat",
            "POST",
            {
                "model_level": "standard",
                "task_type": "research_chat",
                "messages": [{"role": "user", "content": "请确认中转站可用。"}],
            },
            token=token,
        )
        assert chat["usage"]["points_used"] > 0
        compatible = client.request(
            "/v1/chat/completions",
            "POST",
            {"model": "standard", "messages": [{"role": "user", "content": "OpenAI 兼容接口测试"}]},
            token=token,
        )
        assert compatible["choices"][0]["message"]["content"]
        presets = client.request("/api/admin/provider-presets")
        assert any(item["key"] == "openai" for item in presets["provider_presets"])
        key = client.request(
            "/api/admin/keys",
            "POST",
            {"provider_preset": "openai", "resource_pool_type": "school", "api_key": "test-key"},
        )
        assert key["key"]["provider"] == "openai"
        assert key["key"]["base_url"] == "https://api.openai.com/v1"
        wallet = client.request("/api/v1/wallet/me", token=token)
        usage = client.request("/api/v1/usage/me", token=token)
        assert wallet["balance"] >= 0
        assert len(usage["records"]) >= 2
        print("integration test passed")
        print(json.dumps({"balance": wallet["balance"], "records": len(usage["records"])}, ensure_ascii=False))
    finally:
        server.shutdown()
        server.server_close()
        db.close()
        shutil.rmtree(temp_dir, ignore_errors=True)
        for key, value in old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


if __name__ == "__main__":
    main()
