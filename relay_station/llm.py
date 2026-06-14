from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.request
import uuid
from typing import Any

from .config import Settings
from .db import Database, InsufficientPoints
from .security import decrypt_secret, estimate_messages_tokens, estimate_tokens


MODEL_MULTIPLIERS = {
    "basic": 1,
    "standard": 3,
    "advanced": 10,
}


class LlmError(RuntimeError):
    def __init__(self, message: str, code: str = "llm_error", status: int = 500):
        super().__init__(message)
        self.code = code
        self.status = status


def normalize_messages(payload: dict[str, Any]) -> list[dict[str, str]]:
    messages = payload.get("messages")
    if isinstance(messages, list) and messages:
        normalized = []
        for message in messages:
            if not isinstance(message, dict):
                continue
            role = str(message.get("role", "user"))
            content = message.get("content", "")
            if isinstance(content, list):
                content = " ".join(str(item.get("text", item)) for item in content)
            normalized.append({"role": role, "content": str(content)})
        if normalized:
            return normalized

    prompt = payload.get("prompt") or payload.get("input") or payload.get("text")
    if prompt:
        return [{"role": "user", "content": str(prompt)}]

    raise LlmError("messages 或 prompt 不能为空", "bad_request", 400)


def estimate_points(model_level: str, input_tokens: int, output_tokens: int) -> int:
    multiplier = MODEL_MULTIPLIERS.get(model_level, 1)
    return max(1, math.ceil(((input_tokens + output_tokens) / 100) * multiplier))


def _mock_response(messages: list[dict[str, str]], model_level: str, task_type: str) -> dict[str, Any]:
    last_user = ""
    for message in reversed(messages):
        if message.get("role") == "user":
            last_user = message.get("content", "")
            break
    trimmed = last_user.strip().replace("\n", " ")
    if len(trimmed) > 180:
        trimmed = trimmed[:180] + "..."
    text = (
        f"这是内置测试模型的回复。已接收到 {model_level} / {task_type} 请求。"
        f"\n\n你可以先用它验证中转站的认证、额度、扣费和日志流程。"
    )
    if trimmed:
        text += f"\n\n用户输入摘要：{trimmed}"
    return {
        "content": text,
        "raw": {
            "id": "mock-" + uuid.uuid4().hex,
            "object": "chat.completion",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        },
    }


def _call_openai_compatible(
    settings: Settings,
    api_key: str,
    base_url: str,
    model_name: str,
    messages: list[dict[str, str]],
    payload: dict[str, Any],
) -> dict[str, Any]:
    url = base_url.rstrip("/") + "/chat/completions"
    body = {
        "model": model_name,
        "messages": messages,
        "temperature": payload.get("temperature", 0.7),
    }
    if "max_tokens" in payload:
        body["max_tokens"] = payload["max_tokens"]
    if "top_p" in payload:
        body["top_p"] = payload["top_p"]

    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.upstream_timeout_seconds) as response:
            raw_text = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise LlmError(f"上游模型返回错误：{exc.code} {detail[:300]}", "upstream_http_error", 502) from exc
    except urllib.error.URLError as exc:
        raise LlmError(f"无法连接上游模型：{exc.reason}", "upstream_connection_error", 502) from exc
    except TimeoutError as exc:
        raise LlmError("上游模型请求超时", "upstream_timeout", 504) from exc

    try:
        raw = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise LlmError("上游模型返回了非 JSON 内容", "upstream_bad_json", 502) from exc
    content = (
        raw.get("choices", [{}])[0]
        .get("message", {})
        .get("content")
    )
    if content is None:
        content = raw.get("choices", [{}])[0].get("text", "")
    return {"content": str(content), "raw": raw}


def run_chat(
    settings: Settings,
    db: Database,
    auth: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    request_id = uuid.uuid4().hex
    started = time.perf_counter()
    model_level = str(payload.get("model_level") or payload.get("model") or "basic")
    if model_level not in MODEL_MULTIPLIERS:
        model_level = "standard"
    task_type = str(payload.get("task_type") or "research_chat")
    messages = normalize_messages(payload)
    input_tokens = estimate_messages_tokens(messages)
    max_output_tokens = int(payload.get("max_output_tokens") or payload.get("max_tokens") or 1024)
    estimated_points = estimate_points(model_level, input_tokens, max_output_tokens)

    token_scope = {item.strip() for item in str(auth.get("model_scope") or "").split(",") if item.strip()}
    if token_scope and model_level not in token_scope:
        raise LlmError("当前 API Token 无权使用该模型等级", "model_forbidden", 403)

    quota = db.quota_usage_today(int(auth["user_id"]), int(auth["id"]))
    daily_request_limit = int(auth.get("daily_request_limit") or 0)
    daily_token_limit = int(auth.get("daily_token_limit") or 0)
    if daily_request_limit and quota["request_count"] >= daily_request_limit:
        raise LlmError("今日请求次数已达上限", "daily_request_limit", 429)
    if daily_token_limit and quota["token_count"] + input_tokens + max_output_tokens > daily_token_limit:
        raise LlmError("今日 Token 额度已达上限", "daily_token_limit", 429)

    wallet = db.wallet(int(auth["user_id"]))
    if db.wallet_balance(wallet) < estimated_points:
        raise LlmError("点数余额不足", "insufficient_points", 402)

    model = db.select_model(model_level)
    if not model:
        raise LlmError("没有可用模型", "model_not_configured", 503)

    key = None
    provider = model["provider"]
    try:
        if provider == "mock":
            llm_result = _mock_response(messages, model_level, task_type)
        else:
            key = db.select_key(provider, model["model_name"])
            if not key:
                raise LlmError("没有可用供应商 Key", "key_not_configured", 503)
            api_key = decrypt_secret(str(key["encrypted_api_key"]), settings.app_secret)
            base_url = key.get("base_url") or "https://api.openai.com/v1"
            llm_result = _call_openai_compatible(
                settings,
                api_key=api_key,
                base_url=base_url,
                model_name=str(model["model_name"]),
                messages=messages,
                payload=payload,
            )
            db.update_key_error(int(key["id"]), None)
    except LlmError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        db.record_usage(
            user_id=int(auth["user_id"]),
            token_id=int(auth["id"]),
            group_id=auth.get("group_id"),
            provider=str(provider),
            model_name=str(model["model_name"]),
            key_id=int(key["id"]) if key else None,
            task_type=task_type,
            input_tokens=input_tokens,
            output_tokens=0,
            estimated_cost=0,
            latency_ms=latency_ms,
            status="error",
            error_code=exc.code,
        )
        if key:
            db.update_key_error(int(key["id"]), str(exc))
        raise

    content = llm_result["content"]
    raw = llm_result["raw"]
    usage = raw.get("usage", {}) if isinstance(raw, dict) else {}
    output_tokens = int(usage.get("completion_tokens") or estimate_tokens(content))
    actual_input_tokens = int(usage.get("prompt_tokens") or input_tokens)
    points_used = estimate_points(model_level, actual_input_tokens, output_tokens)
    estimated_cost = ((actual_input_tokens * float(model.get("input_price") or 0)) + (
        output_tokens * float(model.get("output_price") or 0)
    )) / 1_000_000

    try:
        wallet_after, _ = db.deduct_points(int(auth["user_id"]), points_used)
    except InsufficientPoints as exc:
        raise LlmError("点数余额不足", "insufficient_points", 402) from exc

    latency_ms = int((time.perf_counter() - started) * 1000)
    db.record_billing(
        user_id=int(auth["user_id"]),
        request_id=request_id,
        model_level=model_level,
        model_name=str(model["model_name"]),
        task_type=task_type,
        input_tokens=actual_input_tokens,
        output_tokens=output_tokens,
        points_used=points_used,
        estimated_cost=estimated_cost,
        balance_after=db.wallet_balance(wallet_after),
    )
    db.record_usage(
        user_id=int(auth["user_id"]),
        token_id=int(auth["id"]),
        group_id=auth.get("group_id"),
        provider=str(provider),
        model_name=str(model["model_name"]),
        key_id=int(key["id"]) if key else None,
        task_type=task_type,
        input_tokens=actual_input_tokens,
        output_tokens=output_tokens,
        estimated_cost=estimated_cost,
        latency_ms=latency_ms,
        status="success",
        error_code=None,
    )
    if key:
        db.increment_key_usage(int(key["id"]), actual_input_tokens + output_tokens, estimated_cost)

    return {
        "request_id": request_id,
        "model_level": model_level,
        "model_name": model["model_name"],
        "provider": provider,
        "task_type": task_type,
        "message": {"role": "assistant", "content": content},
        "usage": {
            "input_tokens": actual_input_tokens,
            "output_tokens": output_tokens,
            "points_used": points_used,
            "balance_after": db.wallet_balance(wallet_after),
            "latency_ms": latency_ms,
        },
        "raw": raw,
    }


def to_openai_response(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "chatcmpl-" + result["request_id"],
        "object": "chat.completion",
        "created": int(time.time()),
        "model": result["model_name"],
        "choices": [
            {
                "index": 0,
                "message": result["message"],
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": result["usage"]["input_tokens"],
            "completion_tokens": result["usage"]["output_tokens"],
            "total_tokens": result["usage"]["input_tokens"] + result["usage"]["output_tokens"],
        },
        "relay": {
            "model_level": result["model_level"],
            "points_used": result["usage"]["points_used"],
            "balance_after": result["usage"]["balance_after"],
        },
    }
