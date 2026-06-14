from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from urllib.parse import urljoin


BASE_URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"


jar = CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def request(path: str, method: str = "GET", payload: dict | None = None, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(urljoin(BASE_URL, path), data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"{method} {path} failed: {exc.code} {body}") from exc


def main() -> None:
    health = request("/healthz")
    assert health["ok"] is True

    login = request(
        "/api/auth/login",
        "POST",
        {"username": "admin", "password": "admin123456"},
    )
    assert login["username"] == "admin"

    token_response = request("/api/auth/token/reset", "POST", {})
    token = token_response["token"]
    assert token.startswith("sk-lab-")

    chat = request(
        "/api/v1/llm/chat",
        "POST",
        {
            "model_level": "standard",
            "task_type": "research_chat",
            "messages": [{"role": "user", "content": "请用一句话确认中转站可用。"}],
        },
        token=token,
    )
    assert "message" in chat
    assert chat["usage"]["points_used"] > 0

    wallet = request("/api/v1/wallet/me", token=token)
    assert wallet["balance"] >= 0

    print("smoke test passed")
    print(json.dumps({"reply": chat["message"]["content"], "wallet": wallet["balance"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
