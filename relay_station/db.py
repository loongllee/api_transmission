from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import Settings
from .security import (
    hash_api_token,
    hash_password,
    make_api_token,
    token_prefix,
    verify_password,
)
from .provider_presets import PROVIDER_PRESETS


UTC = timezone.utc


class DatabaseError(RuntimeError):
    pass


class InsufficientPoints(DatabaseError):
    pass


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA foreign_keys=ON")

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def init_schema(self) -> None:
        with self.lock, self.conn:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    email TEXT,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL,
                    group_id INTEGER,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS user_api_tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    token_prefix TEXT NOT NULL,
                    token_name TEXT,
                    status TEXT NOT NULL,
                    model_scope TEXT,
                    daily_request_limit INTEGER,
                    daily_token_limit INTEGER,
                    monthly_cost_limit REAL,
                    rate_limit_per_minute INTEGER,
                    allow_batch INTEGER DEFAULT 0,
                    expires_at TEXT,
                    created_at TEXT NOT NULL,
                    last_used_at TEXT,
                    FOREIGN KEY(user_id) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS models (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    model_level TEXT NOT NULL,
                    context_length INTEGER,
                    input_price REAL,
                    output_price REAL,
                    capability_tags TEXT,
                    enabled INTEGER DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS api_key_pool (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    resource_pool_type TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    account_name TEXT,
                    base_url TEXT,
                    encrypted_api_key TEXT NOT NULL,
                    supported_models TEXT,
                    status TEXT NOT NULL,
                    priority INTEGER DEFAULT 0,
                    rpm_limit INTEGER,
                    tpm_limit INTEGER,
                    daily_token_limit INTEGER,
                    monthly_budget REAL,
                    used_tokens_today INTEGER DEFAULT 0,
                    used_budget_month REAL DEFAULT 0,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS wallet_account (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL UNIQUE,
                    free_points INTEGER DEFAULT 0,
                    paid_points INTEGER DEFAULT 0,
                    subsidy_points INTEGER DEFAULT 0,
                    project_points INTEGER DEFAULT 0,
                    total_used_points INTEGER DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS billing_record (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    request_id TEXT,
                    model_level TEXT,
                    model_name TEXT,
                    task_type TEXT,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    points_used INTEGER,
                    estimated_cost REAL,
                    balance_after INTEGER,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS contributed_api_keys (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    contributor_user_id INTEGER NOT NULL,
                    provider TEXT NOT NULL,
                    encrypted_api_key TEXT NOT NULL,
                    allowed_model_levels TEXT,
                    daily_cost_limit REAL,
                    monthly_cost_limit REAL,
                    used_cost_today REAL DEFAULT 0,
                    used_cost_month REAL DEFAULT 0,
                    allowed_task_types TEXT,
                    allow_sensitive_data INTEGER DEFAULT 0,
                    status TEXT NOT NULL,
                    consent_version TEXT,
                    consent_time TEXT,
                    revoked_at TEXT,
                    expires_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(contributor_user_id) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS usage_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    token_id INTEGER,
                    group_id INTEGER,
                    provider TEXT,
                    model_name TEXT,
                    key_id INTEGER,
                    task_type TEXT,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    estimated_cost REAL,
                    latency_ms INTEGER,
                    status TEXT,
                    error_code TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id),
                    FOREIGN KEY(token_id) REFERENCES user_api_tokens(id)
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    token_id INTEGER,
                    job_type TEXT NOT NULL,
                    model_level TEXT NOT NULL,
                    status TEXT NOT NULL,
                    request_json TEXT NOT NULL,
                    result_json TEXT,
                    estimated_points INTEGER DEFAULT 0,
                    points_used INTEGER DEFAULT 0,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id),
                    FOREIGN KEY(token_id) REFERENCES user_api_tokens(id)
                );

                CREATE INDEX IF NOT EXISTS idx_usage_user_created
                    ON usage_logs(user_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_billing_user_created
                    ON billing_record(user_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_tokens_user_status
                    ON user_api_tokens(user_id, status);
                """
            )

    def seed(self, settings: Settings) -> dict[str, str | None]:
        now = self.now()
        bootstrap_token: str | None = None
        with self.lock, self.conn:
            admin = self.query_one("SELECT * FROM users WHERE username = ?", [settings.admin_username])
            if not admin:
                cursor = self.conn.execute(
                    """
                    INSERT INTO users(username, email, password_hash, role, status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        settings.admin_username,
                        "admin@example.local",
                        hash_password(settings.admin_password),
                        "admin",
                        "active",
                        now,
                        now,
                    ],
                )
                admin_id = int(cursor.lastrowid)
                self._ensure_wallet(admin_id, settings.default_free_points * 5)
            else:
                admin_id = int(admin["id"])
                self._ensure_wallet(admin_id, settings.default_free_points * 5)

            token_count = self.query_one(
                "SELECT COUNT(*) AS count FROM user_api_tokens WHERE user_id = ?",
                [admin_id],
            )["count"]
            if int(token_count) == 0:
                bootstrap_token = self._issue_api_token(
                    user_id=admin_id,
                    token_name="bootstrap-admin-token",
                    model_scope="basic,standard,advanced",
                    daily_request_limit=10_000,
                    daily_token_limit=10_000_000,
                    rate_limit_per_minute=120,
                    allow_batch=True,
                    expires_at=(datetime.now(UTC) + timedelta(days=180)).isoformat(),
                    app_secret=settings.app_secret,
                )

            model_count = self.query_one("SELECT COUNT(*) AS count FROM models", [])["count"]
            if int(model_count) == 0:
                for provider, model_name, level, multiplier in [
                    ("mock", "mock-basic", "basic", 1.0),
                    ("mock", "mock-standard", "standard", 3.0),
                    ("mock", "mock-advanced", "advanced", 10.0),
                ]:
                    self.conn.execute(
                        """
                        INSERT INTO models(
                            provider, model_name, model_level, context_length,
                            input_price, output_price, capability_tags, enabled, created_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        [
                            provider,
                            model_name,
                            level,
                            32_000,
                            multiplier,
                            multiplier,
                            "chat,research,translation,code",
                            1,
                            now,
                        ],
                    )
            for preset in PROVIDER_PRESETS:
                for level, model_name, context_length, input_price, output_price in preset.models:
                    exists = self.query_one(
                        """
                        SELECT id FROM models
                        WHERE provider = ? AND model_name = ? AND model_level = ?
                        LIMIT 1
                        """,
                        [preset.provider, model_name, level],
                    )
                    if exists:
                        continue
                    self.conn.execute(
                        """
                        INSERT INTO models(
                            provider, model_name, model_level, context_length,
                            input_price, output_price, capability_tags, enabled, created_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        [
                            preset.provider,
                            model_name,
                            level,
                            context_length,
                            input_price,
                            output_price,
                            "chat,research,translation,code,preset",
                            1,
                            now,
                        ],
                    )

        if bootstrap_token:
            token_file = settings.data_dir / "bootstrap_admin_api_token.txt"
            token_file.write_text(bootstrap_token, encoding="utf-8")
        return {"bootstrap_token": bootstrap_token}

    @staticmethod
    def now() -> str:
        return datetime.now(UTC).isoformat()

    @staticmethod
    def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {key: row[key] for key in row.keys()}

    def query_one(self, sql: str, params: list[Any] | tuple[Any, ...]) -> sqlite3.Row | None:
        return self.conn.execute(sql, params).fetchone()

    def query_all(self, sql: str, params: list[Any] | tuple[Any, ...]) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def create_user(
        self,
        username: str,
        password: str,
        email: str | None,
        role: str,
        free_points: int,
    ) -> dict[str, Any]:
        now = self.now()
        with self.lock, self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO users(username, email, password_hash, role, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'active', ?, ?)
                """,
                [username, email, hash_password(password), role, now, now],
            )
            user_id = int(cursor.lastrowid)
            self._ensure_wallet(user_id, free_points)
            return self.get_user(user_id) or {}

    def get_user(self, user_id: int) -> dict[str, Any] | None:
        with self.lock:
            return self.row_to_dict(self.query_one("SELECT * FROM users WHERE id = ?", [user_id]))

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        with self.lock:
            return self.row_to_dict(self.query_one("SELECT * FROM users WHERE username = ?", [username]))

    def verify_login(self, username: str, password: str) -> dict[str, Any] | None:
        user = self.get_user_by_username(username)
        if not user or user["status"] != "active":
            return None
        if not verify_password(password, user["password_hash"]):
            return None
        return user

    def issue_api_token(
        self,
        user_id: int,
        token_name: str,
        model_scope: str,
        daily_request_limit: int,
        daily_token_limit: int,
        rate_limit_per_minute: int,
        allow_batch: bool,
        expires_days: int,
        app_secret: str,
    ) -> str:
        expires_at = (datetime.now(UTC) + timedelta(days=expires_days)).isoformat()
        with self.lock, self.conn:
            return self._issue_api_token(
                user_id=user_id,
                token_name=token_name,
                model_scope=model_scope,
                daily_request_limit=daily_request_limit,
                daily_token_limit=daily_token_limit,
                rate_limit_per_minute=rate_limit_per_minute,
                allow_batch=allow_batch,
                expires_at=expires_at,
                app_secret=app_secret,
            )

    def _issue_api_token(
        self,
        user_id: int,
        token_name: str,
        model_scope: str,
        daily_request_limit: int,
        daily_token_limit: int,
        rate_limit_per_minute: int,
        allow_batch: bool,
        expires_at: str,
        app_secret: str,
    ) -> str:
        token = make_api_token()
        now = self.now()
        self.conn.execute(
            """
            INSERT INTO user_api_tokens(
                user_id, token_hash, token_prefix, token_name, status, model_scope,
                daily_request_limit, daily_token_limit, monthly_cost_limit,
                rate_limit_per_minute, allow_batch, expires_at, created_at
            )
            VALUES (?, ?, ?, ?, 'active', ?, ?, ?, NULL, ?, ?, ?, ?)
            """,
            [
                user_id,
                hash_api_token(token, app_secret),
                token_prefix(token),
                token_name,
                model_scope,
                daily_request_limit,
                daily_token_limit,
                rate_limit_per_minute,
                1 if allow_batch else 0,
                expires_at,
                now,
            ],
        )
        return token

    def authenticate_api_token(self, token: str, app_secret: str) -> dict[str, Any] | None:
        digest = hash_api_token(token, app_secret)
        now = self.now()
        with self.lock, self.conn:
            row = self.query_one(
                """
                SELECT
                    t.*,
                    u.username,
                    u.email,
                    u.role,
                    u.group_id,
                    u.status AS user_status
                FROM user_api_tokens t
                JOIN users u ON u.id = t.user_id
                WHERE t.token_hash = ?
                """,
                [digest],
            )
            if not row:
                return None
            token_data = self.row_to_dict(row)
            if token_data["status"] != "active" or token_data["user_status"] != "active":
                return None
            expires_at = token_data.get("expires_at")
            if expires_at and expires_at < now:
                return None
            self.conn.execute(
                "UPDATE user_api_tokens SET last_used_at = ? WHERE id = ?",
                [now, token_data["id"]],
            )
            return token_data

    def revoke_user_tokens(self, user_id: int) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                "UPDATE user_api_tokens SET status = 'revoked' WHERE user_id = ?",
                [user_id],
            )

    def list_user_tokens(self, user_id: int) -> list[dict[str, Any]]:
        with self.lock:
            return [
                self.row_to_dict(row) or {}
                for row in self.query_all(
                    """
                    SELECT id, token_prefix, token_name, status, model_scope, daily_request_limit,
                           daily_token_limit, rate_limit_per_minute, allow_batch, expires_at,
                           created_at, last_used_at
                    FROM user_api_tokens
                    WHERE user_id = ?
                    ORDER BY id DESC
                    """,
                    [user_id],
                )
            ]

    def first_active_token_for_user(self, user_id: int) -> dict[str, Any] | None:
        with self.lock:
            row = self.query_one(
                """
                SELECT
                    t.*,
                    u.username,
                    u.email,
                    u.role,
                    u.group_id,
                    u.status AS user_status
                FROM user_api_tokens t
                JOIN users u ON u.id = t.user_id
                WHERE t.user_id = ?
                  AND t.status = 'active'
                  AND u.status = 'active'
                  AND (t.expires_at IS NULL OR t.expires_at > ?)
                ORDER BY t.id DESC
                LIMIT 1
                """,
                [user_id, self.now()],
            )
            return self.row_to_dict(row)

    def _ensure_wallet(self, user_id: int, free_points: int = 0) -> None:
        exists = self.query_one("SELECT id FROM wallet_account WHERE user_id = ?", [user_id])
        if exists:
            return
        self.conn.execute(
            """
            INSERT INTO wallet_account(user_id, free_points, updated_at)
            VALUES (?, ?, ?)
            """,
            [user_id, free_points, self.now()],
        )

    def wallet(self, user_id: int) -> dict[str, Any]:
        with self.lock, self.conn:
            self._ensure_wallet(user_id, 0)
            row = self.query_one("SELECT * FROM wallet_account WHERE user_id = ?", [user_id])
            wallet = self.row_to_dict(row) or {}
            wallet["balance"] = self.wallet_balance(wallet)
            return wallet

    @staticmethod
    def wallet_balance(wallet: dict[str, Any]) -> int:
        return int(wallet.get("free_points") or 0) + int(wallet.get("paid_points") or 0) + int(
            wallet.get("subsidy_points") or 0
        ) + int(wallet.get("project_points") or 0)

    def add_points(
        self,
        user_id: int,
        free_points: int = 0,
        paid_points: int = 0,
        subsidy_points: int = 0,
        project_points: int = 0,
    ) -> dict[str, Any]:
        with self.lock, self.conn:
            self._ensure_wallet(user_id, 0)
            self.conn.execute(
                """
                UPDATE wallet_account
                SET free_points = free_points + ?,
                    paid_points = paid_points + ?,
                    subsidy_points = subsidy_points + ?,
                    project_points = project_points + ?,
                    updated_at = ?
                WHERE user_id = ?
                """,
                [free_points, paid_points, subsidy_points, project_points, self.now(), user_id],
            )
            return self.wallet(user_id)

    def deduct_points(self, user_id: int, points: int) -> tuple[dict[str, Any], dict[str, int]]:
        if points <= 0:
            return self.wallet(user_id), {}
        with self.lock, self.conn:
            self._ensure_wallet(user_id, 0)
            row = self.query_one("SELECT * FROM wallet_account WHERE user_id = ?", [user_id])
            wallet = self.row_to_dict(row) or {}
            if self.wallet_balance(wallet) < points:
                raise InsufficientPoints("余额不足")
            remaining = points
            deduction: dict[str, int] = {}
            fields = ["project_points", "subsidy_points", "free_points", "paid_points"]
            for field in fields:
                available = int(wallet.get(field) or 0)
                take = min(available, remaining)
                if take:
                    wallet[field] = available - take
                    deduction[field] = take
                    remaining -= take
                if remaining == 0:
                    break
            self.conn.execute(
                """
                UPDATE wallet_account
                SET project_points = ?,
                    subsidy_points = ?,
                    free_points = ?,
                    paid_points = ?,
                    total_used_points = total_used_points + ?,
                    updated_at = ?
                WHERE user_id = ?
                """,
                [
                    wallet["project_points"],
                    wallet["subsidy_points"],
                    wallet["free_points"],
                    wallet["paid_points"],
                    points,
                    self.now(),
                    user_id,
                ],
            )
            refreshed = self.wallet(user_id)
            return refreshed, deduction

    def list_users(self) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.query_all(
                """
                SELECT u.id, u.username, u.email, u.role, u.status, u.created_at,
                       COALESCE(w.free_points, 0) AS free_points,
                       COALESCE(w.paid_points, 0) AS paid_points,
                       COALESCE(w.subsidy_points, 0) AS subsidy_points,
                       COALESCE(w.project_points, 0) AS project_points,
                       COALESCE(w.total_used_points, 0) AS total_used_points
                FROM users u
                LEFT JOIN wallet_account w ON w.user_id = u.id
                ORDER BY u.id DESC
                """,
                [],
            )
            return [self.row_to_dict(row) or {} for row in rows]

    def select_model(self, model_level: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.query_one(
                """
                SELECT
                    m.*,
                    CASE
                        WHEN EXISTS (
                            SELECT 1 FROM api_key_pool k
                            WHERE k.provider = m.provider
                              AND k.status = 'active'
                              AND (
                                k.supported_models IS NULL OR k.supported_models = ''
                                OR k.supported_models LIKE '%' || m.model_name || '%'
                              )
                        ) THEN 0
                        WHEN m.provider = 'mock' THEN 1
                        ELSE 2
                    END AS route_rank
                FROM models m
                WHERE m.enabled = 1 AND m.model_level = ?
                ORDER BY route_rank ASC, m.id ASC
                LIMIT 1
                """,
                [model_level],
            )
            return self.row_to_dict(row)

    def create_model(
        self,
        provider: str,
        model_name: str,
        model_level: str,
        context_length: int,
        input_price: float,
        output_price: float,
        capability_tags: str,
    ) -> dict[str, Any]:
        with self.lock, self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO models(
                    provider, model_name, model_level, context_length, input_price,
                    output_price, capability_tags, enabled, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                [
                    provider,
                    model_name,
                    model_level,
                    context_length,
                    input_price,
                    output_price,
                    capability_tags,
                    self.now(),
                ],
            )
            return self.row_to_dict(self.query_one("SELECT * FROM models WHERE id = ?", [cursor.lastrowid])) or {}

    def list_models(self) -> list[dict[str, Any]]:
        with self.lock:
            return [self.row_to_dict(row) or {} for row in self.query_all("SELECT * FROM models ORDER BY id", [])]

    def select_key(self, provider: str, model_name: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.query_one(
                """
                SELECT * FROM api_key_pool
                WHERE provider = ?
                  AND status = 'active'
                  AND (
                    supported_models IS NULL OR supported_models = ''
                    OR supported_models LIKE ?
                  )
                ORDER BY
                  CASE resource_pool_type
                    WHEN 'school' THEN 1
                    WHEN 'project' THEN 2
                    WHEN 'contributed' THEN 3
                    ELSE 4
                  END ASC,
                  priority DESC,
                  used_budget_month ASC,
                  id ASC
                LIMIT 1
                """,
                [provider, f"%{model_name}%"],
            )
            return self.row_to_dict(row)

    def create_key(
        self,
        resource_pool_type: str,
        provider: str,
        account_name: str | None,
        base_url: str | None,
        encrypted_api_key: str,
        supported_models: str | None,
        priority: int,
        rpm_limit: int | None,
        tpm_limit: int | None,
        daily_token_limit: int | None,
        monthly_budget: float | None,
    ) -> dict[str, Any]:
        now = self.now()
        with self.lock, self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO api_key_pool(
                    resource_pool_type, provider, account_name, base_url, encrypted_api_key,
                    supported_models, status, priority, rpm_limit, tpm_limit,
                    daily_token_limit, monthly_budget, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    resource_pool_type,
                    provider,
                    account_name,
                    base_url,
                    encrypted_api_key,
                    supported_models,
                    priority,
                    rpm_limit,
                    tpm_limit,
                    daily_token_limit,
                    monthly_budget,
                    now,
                    now,
                ],
            )
            return self.mask_key_row(
                self.row_to_dict(self.query_one("SELECT * FROM api_key_pool WHERE id = ?", [cursor.lastrowid])) or {}
            )

    @staticmethod
    def mask_key_row(row: dict[str, Any]) -> dict[str, Any]:
        if "encrypted_api_key" in row:
            row["encrypted_api_key"] = "***"
        return row

    def list_keys(self) -> list[dict[str, Any]]:
        with self.lock:
            return [
                self.mask_key_row(self.row_to_dict(row) or {})
                for row in self.query_all("SELECT * FROM api_key_pool ORDER BY id DESC", [])
            ]

    def update_key_error(self, key_id: int, error: str | None) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                "UPDATE api_key_pool SET last_error = ?, updated_at = ? WHERE id = ?",
                [error, self.now(), key_id],
            )

    def increment_key_usage(self, key_id: int, tokens: int, cost: float) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                """
                UPDATE api_key_pool
                SET used_tokens_today = used_tokens_today + ?,
                    used_budget_month = used_budget_month + ?,
                    updated_at = ?
                WHERE id = ?
                """,
                [tokens, cost, self.now(), key_id],
            )

    def record_billing(
        self,
        user_id: int,
        request_id: str,
        model_level: str,
        model_name: str,
        task_type: str,
        input_tokens: int,
        output_tokens: int,
        points_used: int,
        estimated_cost: float,
        balance_after: int,
    ) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                """
                INSERT INTO billing_record(
                    user_id, request_id, model_level, model_name, task_type,
                    input_tokens, output_tokens, points_used, estimated_cost,
                    balance_after, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    user_id,
                    request_id,
                    model_level,
                    model_name,
                    task_type,
                    input_tokens,
                    output_tokens,
                    points_used,
                    estimated_cost,
                    balance_after,
                    self.now(),
                ],
            )

    def record_usage(
        self,
        user_id: int,
        token_id: int | None,
        group_id: int | None,
        provider: str,
        model_name: str,
        key_id: int | None,
        task_type: str,
        input_tokens: int,
        output_tokens: int,
        estimated_cost: float,
        latency_ms: int,
        status: str,
        error_code: str | None,
    ) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                """
                INSERT INTO usage_logs(
                    user_id, token_id, group_id, provider, model_name, key_id,
                    task_type, input_tokens, output_tokens, estimated_cost,
                    latency_ms, status, error_code, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    user_id,
                    token_id,
                    group_id,
                    provider,
                    model_name,
                    key_id,
                    task_type,
                    input_tokens,
                    output_tokens,
                    estimated_cost,
                    latency_ms,
                    status,
                    error_code,
                    self.now(),
                ],
            )

    def list_billing(self, user_id: int, limit: int = 50) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.query_all(
                """
                SELECT * FROM billing_record
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                [user_id, limit],
            )
            return [self.row_to_dict(row) or {} for row in rows]

    def quota_usage_today(self, user_id: int, token_id: int) -> dict[str, int]:
        with self.lock:
            row = self.query_one(
                """
                SELECT
                    COUNT(*) AS request_count,
                    COALESCE(SUM(input_tokens + output_tokens), 0) AS token_count
                FROM usage_logs
                WHERE user_id = ?
                  AND token_id = ?
                  AND date(created_at) = date('now')
                """,
                [user_id, token_id],
            )
            return {
                "request_count": int(row["request_count"] or 0),
                "token_count": int(row["token_count"] or 0),
            }

    def summary(self) -> dict[str, Any]:
        with self.lock:
            counts = {}
            for name, table in [
                ("users", "users"),
                ("tokens", "user_api_tokens"),
                ("models", "models"),
                ("keys", "api_key_pool"),
                ("logs", "usage_logs"),
                ("jobs", "jobs"),
            ]:
                counts[name] = int(self.query_one(f"SELECT COUNT(*) AS count FROM {table}", [])["count"])
            spend = self.query_one(
                """
                SELECT COALESCE(SUM(points_used), 0) AS points,
                       COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens
                FROM billing_record
                """,
                [],
            )
            counts["points_used"] = int(spend["points"] or 0)
            counts["tokens_used"] = int(spend["tokens"] or 0)
            return counts

    def create_job(
        self,
        job_id: str,
        user_id: int,
        token_id: int | None,
        job_type: str,
        model_level: str,
        request_json: str,
        estimated_points: int,
    ) -> dict[str, Any]:
        now = self.now()
        with self.lock, self.conn:
            self.conn.execute(
                """
                INSERT INTO jobs(
                    id, user_id, token_id, job_type, model_level, status,
                    request_json, estimated_points, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?)
                """,
                [job_id, user_id, token_id, job_type, model_level, request_json, estimated_points, now, now],
            )
            return self.get_job(job_id) or {}

    def update_job(
        self,
        job_id: str,
        status: str,
        result_json: str | None = None,
        points_used: int | None = None,
        error_message: str | None = None,
    ) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                """
                UPDATE jobs
                SET status = ?,
                    result_json = COALESCE(?, result_json),
                    points_used = COALESCE(?, points_used),
                    error_message = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                [status, result_json, points_used, error_message, self.now(), job_id],
            )

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self.lock:
            return self.row_to_dict(self.query_one("SELECT * FROM jobs WHERE id = ?", [job_id]))
