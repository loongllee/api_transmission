from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from .config import Settings
from .db import Database
from .llm import LlmError, estimate_points, normalize_messages, run_chat, to_openai_response
from .provider_presets import find_provider_preset, provider_presets_for_api
from .security import encrypt_secret, estimate_messages_tokens, hash_api_token, make_session, read_session
from .web import APP_HTML


class RateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[int, list[float]] = {}

    def allow(self, key: int, limit_per_minute: int | None) -> bool:
        if not limit_per_minute:
            return True
        now = time.time()
        cutoff = now - 60
        with self._lock:
            hits = [hit for hit in self._hits.get(key, []) if hit >= cutoff]
            if len(hits) >= limit_per_minute:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            return True


class RelayHTTPServer(ThreadingHTTPServer):
    def __init__(self, server_address: tuple[str, int], settings: Settings, db: Database):
        super().__init__(server_address, RelayHandler)
        self.settings = settings
        self.db = db
        self.rate_limiter = RateLimiter()


class RelayHandler(BaseHTTPRequestHandler):
    server: RelayHTTPServer

    def log_message(self, fmt: str, *args: Any) -> None:
        print("%s - - [%s] %s" % (self.client_address[0], self.log_date_time_string(), fmt % args))

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors_headers()
        self.end_headers()

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        try:
            if path in {"/", "/app"}:
                return self._html(APP_HTML)
            if path == "/healthz":
                return self._json({"ok": True, "service": "relay-station"})
            if path == "/api/auth/me":
                user = self._require_session()
                return self._json(self._safe_user(user))
            if path == "/api/auth/tokens":
                user = self._require_session()
                return self._json({"tokens": self.server.db.list_user_tokens(int(user["id"]))})
            if path == "/api/v1/wallet/me":
                actor = self._actor_from_bearer_or_session()
                return self._json(self.server.db.wallet(int(actor["user_id"])))
            if path == "/api/v1/quota/me":
                actor = self._actor_from_bearer_or_session()
                quota = self.server.db.quota_usage_today(int(actor["user_id"]), int(actor["id"]))
                return self._json(
                    {
                        "today": quota,
                        "limits": {
                            "daily_request_limit": actor.get("daily_request_limit"),
                            "daily_token_limit": actor.get("daily_token_limit"),
                            "rate_limit_per_minute": actor.get("rate_limit_per_minute"),
                        },
                    }
                )
            if path == "/api/v1/usage/me":
                actor = self._actor_from_bearer_or_session()
                return self._json({"records": self.server.db.list_billing(int(actor["user_id"]))})
            if path.startswith("/api/v1/jobs/"):
                actor = self._require_bearer()
                job_id = path.rsplit("/", 1)[-1]
                job = self.server.db.get_job(job_id)
                if not job or (int(job["user_id"]) != int(actor["user_id"]) and actor.get("role") != "admin"):
                    return self._error(404, "任务不存在")
                return self._json(self._decode_job(job))
            if path == "/api/admin/summary":
                self._require_session(admin=True)
                return self._json(self.server.db.summary())
            if path == "/api/admin/users":
                self._require_session(admin=True)
                return self._json({"users": self.server.db.list_users()})
            if path == "/api/admin/models":
                self._require_session(admin=True)
                return self._json({"models": self.server.db.list_models()})
            if path == "/api/admin/keys":
                self._require_session(admin=True)
                return self._json({"keys": self.server.db.list_keys()})
            if path == "/api/admin/provider-presets":
                self._require_session(admin=True)
                return self._json({"provider_presets": provider_presets_for_api()})
            return self._error(404, "接口不存在")
        except AuthError as exc:
            return self._error(exc.status, exc.message)
        except Exception as exc:
            return self._error(500, str(exc))

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            if path == "/api/auth/login":
                return self._login()
            if path == "/api/auth/logout":
                return self._logout()
            if path == "/api/auth/token/reset":
                return self._reset_token()
            if path == "/api/web/chat":
                return self._web_chat()
            if path == "/api/v1/llm/chat":
                return self._api_chat(openai_compatible=False)
            if path == "/api/v1/llm/completions":
                return self._api_completion()
            if path == "/v1/chat/completions":
                return self._api_chat(openai_compatible=True)
            if path == "/api/v1/jobs":
                return self._create_job()
            if path == "/api/admin/users":
                return self._admin_create_user()
            if path == "/api/admin/models":
                return self._admin_create_model()
            if path == "/api/admin/keys":
                return self._admin_create_key()
            return self._error(404, "接口不存在")
        except AuthError as exc:
            return self._error(exc.status, exc.message)
        except LlmError as exc:
            return self._error(exc.status, str(exc), exc.code)
        except sqlite3.IntegrityError as exc:
            return self._error(409, "数据已存在或不符合唯一约束", "integrity_error", str(exc))
        except ValueError as exc:
            return self._error(400, str(exc), "bad_request")
        except Exception as exc:
            return self._error(500, str(exc), "server_error")

    def _cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin", "*"))
        self.send_header("Access-Control-Allow-Credentials", "true")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def _json(self, payload: dict[str, Any], status: int = 200, headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _html(self, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str, code: str = "error", detail: str | None = None) -> None:
        payload: dict[str, Any] = {"error": message, "code": code}
        if detail:
            payload["detail"] = detail
        self._json(payload, status=status)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length > 5 * 1024 * 1024:
            raise ValueError("请求体过大")
        if length == 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("请求体不是有效 JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return payload

    def _cookie_value(self, name: str) -> str | None:
        header = self.headers.get("Cookie")
        if not header:
            return None
        jar = cookies.SimpleCookie()
        jar.load(header)
        if name not in jar:
            return None
        return jar[name].value

    def _set_cookie(self, value: str, max_age: int = 7 * 24 * 3600) -> str:
        cookie = cookies.SimpleCookie()
        cookie["relay_session"] = value
        cookie["relay_session"]["path"] = "/"
        cookie["relay_session"]["httponly"] = True
        cookie["relay_session"]["samesite"] = "Lax"
        cookie["relay_session"]["max-age"] = max_age
        return cookie.output(header="").strip()

    def _safe_user(self, user: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in user.items() if k != "password_hash"}

    def _require_session(self, admin: bool = False) -> dict[str, Any]:
        session = self._cookie_value("relay_session")
        if not session:
            raise AuthError("未登录", 401)
        payload = read_session(session, self.server.settings.app_secret)
        if not payload:
            raise AuthError("登录已失效", 401)
        user = self.server.db.get_user(int(payload["uid"]))
        if not user or user.get("status") != "active":
            raise AuthError("用户不可用", 403)
        if admin and user.get("role") != "admin":
            raise AuthError("需要管理员权限", 403)
        return user

    def _require_bearer(self) -> dict[str, Any]:
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            raise AuthError("缺少 Authorization: Bearer Token", 401)
        token = auth.removeprefix("Bearer ").strip()
        actor = self.server.db.authenticate_api_token(token, self.server.settings.app_secret)
        if not actor:
            raise AuthError("API Token 无效或已过期", 401)
        limit = int(actor.get("rate_limit_per_minute") or 0)
        if not self.server.rate_limiter.allow(int(actor["id"]), limit):
            raise AuthError("请求过于频繁", 429)
        return actor

    def _actor_from_bearer_or_session(self) -> dict[str, Any]:
        if self.headers.get("Authorization", "").startswith("Bearer "):
            return self._require_bearer()
        user = self._require_session()
        actor = self._web_actor_for_user(int(user["id"]))
        return actor

    def _web_actor_for_user(self, user_id: int) -> dict[str, Any]:
        actor = self.server.db.first_active_token_for_user(user_id)
        if actor:
            return actor
        token = self.server.db.issue_api_token(
            user_id=user_id,
            token_name="web-session-token",
            model_scope="basic,standard,advanced",
            daily_request_limit=200,
            daily_token_limit=200_000,
            rate_limit_per_minute=10,
            allow_batch=False,
            expires_days=180,
            app_secret=self.server.settings.app_secret,
        )
        actor = self.server.db.authenticate_api_token(token, self.server.settings.app_secret)
        if not actor:
            raise AuthError("无法创建网页 Token", 500)
        return actor

    def _login(self) -> None:
        payload = self._read_json()
        user = self.server.db.verify_login(str(payload.get("username", "")), str(payload.get("password", "")))
        if not user:
            return self._error(401, "用户名或密码错误")
        session = make_session(int(user["id"]), self.server.settings.app_secret)
        return self._json(
            self._safe_user(user),
            headers={"Set-Cookie": self._set_cookie(session)},
        )

    def _logout(self) -> None:
        return self._json({"ok": True}, headers={"Set-Cookie": self._set_cookie("", max_age=0)})

    def _reset_token(self) -> None:
        user = self._require_session()
        self.server.db.revoke_user_tokens(int(user["id"]))
        role = user.get("role")
        allow_batch = role in {"admin", "teacher", "member", "graduate"}
        model_scope = "basic,standard,advanced" if role in {"admin", "teacher"} else "basic,standard"
        token = self.server.db.issue_api_token(
            user_id=int(user["id"]),
            token_name="user-api-token",
            model_scope=model_scope,
            daily_request_limit=10_000 if role == "admin" else 200,
            daily_token_limit=10_000_000 if role == "admin" else 200_000,
            rate_limit_per_minute=120 if role == "admin" else 10,
            allow_batch=allow_batch,
            expires_days=180,
            app_secret=self.server.settings.app_secret,
        )
        return self._json({"token": token, "token_hash": hash_api_token(token, self.server.settings.app_secret)})

    def _web_chat(self) -> None:
        user = self._require_session()
        actor = self._web_actor_for_user(int(user["id"]))
        if not self.server.rate_limiter.allow(int(actor["id"]), int(actor.get("rate_limit_per_minute") or 0)):
            raise AuthError("请求过于频繁", 429)
        result = run_chat(self.server.settings, self.server.db, actor, self._read_json())
        return self._json(result)

    def _api_chat(self, openai_compatible: bool) -> None:
        actor = self._require_bearer()
        payload = self._read_json()
        if "model" in payload and "model_level" not in payload:
            model_value = str(payload.get("model") or "")
            for level in ["basic", "standard", "advanced"]:
                if level in model_value:
                    payload["model_level"] = level
                    break
        result = run_chat(self.server.settings, self.server.db, actor, payload)
        if openai_compatible:
            return self._json(to_openai_response(result))
        return self._json(result)

    def _api_completion(self) -> None:
        actor = self._require_bearer()
        payload = self._read_json()
        if "messages" not in payload:
            prompt = payload.get("prompt") or payload.get("input") or payload.get("text")
            payload["messages"] = [{"role": "user", "content": str(prompt or "")}]
        return self._json(run_chat(self.server.settings, self.server.db, actor, payload))

    def _create_job(self) -> None:
        actor = self._require_bearer()
        if not int(actor.get("allow_batch") or 0):
            raise AuthError("当前 Token 未开启批量任务权限", 403)
        payload = self._read_json()
        model_level = str(payload.get("model_level") or "basic")
        job_type = str(payload.get("job_type") or "batch")
        items = payload.get("items")
        if not isinstance(items, list) or not items:
            raise ValueError("items 必须是非空数组")
        estimated_input = 0
        for item in items:
            if isinstance(item, dict):
                text = str(item.get("text") or item.get("content") or "")
            else:
                text = str(item)
            estimated_input += estimate_messages_tokens([{"role": "user", "content": text}])
        estimated = estimate_points(model_level, estimated_input, len(items) * 512)
        if self.server.db.wallet_balance(self.server.db.wallet(int(actor["user_id"]))) < estimated:
            raise LlmError("点数余额不足", "insufficient_points", 402)
        job_id = uuid.uuid4().hex
        job = self.server.db.create_job(
            job_id=job_id,
            user_id=int(actor["user_id"]),
            token_id=int(actor["id"]),
            job_type=job_type,
            model_level=model_level,
            request_json=json.dumps(payload, ensure_ascii=False),
            estimated_points=estimated,
        )
        thread = threading.Thread(target=self._process_job, args=(job_id, actor), daemon=True)
        thread.start()
        return self._json(self._decode_job(job), status=202)

    def _process_job(self, job_id: str, actor: dict[str, Any]) -> None:
        db = self.server.db
        job = db.get_job(job_id)
        if not job:
            return
        db.update_job(job_id, "running")
        try:
            payload = json.loads(job["request_json"])
            results = []
            points_used = 0
            for item in payload.get("items", []):
                item_id = item.get("id") if isinstance(item, dict) else None
                text = str(item.get("text") or item.get("content") or "") if isinstance(item, dict) else str(item)
                result = run_chat(
                    self.server.settings,
                    db,
                    actor,
                    {
                        "model_level": job["model_level"],
                        "task_type": job["job_type"],
                        "messages": [{"role": "user", "content": text}],
                        "max_output_tokens": payload.get("max_output_tokens", 512),
                    },
                )
                points_used += int(result["usage"]["points_used"])
                results.append({"id": item_id, "content": result["message"]["content"], "usage": result["usage"]})
            db.update_job(
                job_id,
                "done",
                result_json=json.dumps({"items": results}, ensure_ascii=False),
                points_used=points_used,
            )
        except Exception as exc:
            db.update_job(job_id, "failed", error_message=str(exc))

    def _decode_job(self, job: dict[str, Any]) -> dict[str, Any]:
        result = dict(job)
        for key in ["request_json", "result_json"]:
            if result.get(key):
                try:
                    result[key] = json.loads(result[key])
                except json.JSONDecodeError:
                    pass
        return result

    def _admin_create_user(self) -> None:
        self._require_session(admin=True)
        payload = self._read_json()
        username = str(payload.get("username") or "").strip()
        password = str(payload.get("password") or "").strip()
        if not username or not password:
            raise ValueError("用户名和密码不能为空")
        user = self.server.db.create_user(
            username=username,
            password=password,
            email=str(payload.get("email") or "").strip() or None,
            role=str(payload.get("role") or "student"),
            free_points=int(payload.get("free_points") or self.server.settings.default_free_points),
        )
        return self._json({"user": self._safe_user(user)}, status=201)

    def _admin_create_model(self) -> None:
        self._require_session(admin=True)
        payload = self._read_json()
        provider = str(payload.get("provider") or "").strip()
        model_name = str(payload.get("model_name") or "").strip()
        if not provider or not model_name:
            raise ValueError("Provider and model_name are required")
        model = self.server.db.create_model(
            provider=provider,
            model_name=model_name,
            model_level=str(payload.get("model_level") or "basic").strip(),
            context_length=int(payload.get("context_length") or 32_000),
            input_price=float(payload.get("input_price") or 0),
            output_price=float(payload.get("output_price") or 0),
            capability_tags=str(payload.get("capability_tags") or "chat,research"),
        )
        return self._json({"model": model}, status=201)

    def _admin_create_key(self) -> None:
        self._require_session(admin=True)
        payload = self._read_json()
        api_key = str(payload.get("api_key") or "").strip()
        if not api_key:
            raise ValueError("API Key 不能为空")
        preset = find_provider_preset(str(payload.get("provider_preset") or ""))
        provider = str(payload.get("provider") or "").strip()
        base_url = str(payload.get("base_url") or "").strip()
        supported_models = str(payload.get("supported_models") or "").strip()
        account_name = str(payload.get("account_name") or "").strip()
        if preset:
            provider = provider or preset.provider
            base_url = base_url or preset.base_url
            supported_models = supported_models or preset.supported_models
            account_name = account_name or preset.label
        if not provider:
            raise ValueError("Provider is required")
        key = self.server.db.create_key(
            resource_pool_type=str(payload.get("resource_pool_type") or "school"),
            provider=provider,
            account_name=account_name or None,
            base_url=base_url or None,
            encrypted_api_key=encrypt_secret(api_key, self.server.settings.app_secret),
            supported_models=supported_models or None,
            priority=int(payload.get("priority") or 0),
            rpm_limit=int(payload["rpm_limit"]) if payload.get("rpm_limit") else None,
            tpm_limit=int(payload["tpm_limit"]) if payload.get("tpm_limit") else None,
            daily_token_limit=int(payload["daily_token_limit"]) if payload.get("daily_token_limit") else None,
            monthly_budget=float(payload["monthly_budget"]) if payload.get("monthly_budget") else None,
        )
        return self._json({"key": key}, status=201)


class AuthError(RuntimeError):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.message = message
        self.status = status
