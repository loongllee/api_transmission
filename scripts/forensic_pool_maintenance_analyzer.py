from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path


ERROR_KEYWORDS = (
    "quota",
    "exhaust",
    "limit",
    "rate",
    "disabled",
    "invalid",
    "forbidden",
    "unauthorized",
    "blocked",
    "suspended",
)


@dataclass
class MaintenanceEvent:
    created_at: str
    event_type: str
    severity: str
    account_id: str
    request_id: str
    evidence: str
    interpretation: str


@dataclass
class AccountSignal:
    account_id: str
    requests: int
    errors: int
    official_cost_usd: float
    free_credit_used_usd: float
    first_seen: str
    last_seen: str
    signal: str


def parse_time(value: str) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def safe_float(value: object) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def safe_int(value: object) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    rows.sort(key=lambda row: parse_time(row.get("created_at", "")).timestamp())
    return rows


def is_error(row: dict[str, str]) -> bool:
    status = str(row.get("status", "")).lower()
    reason = str(row.get("rotation_reason", "")).lower()
    message = str(row.get("error", "") or row.get("error_code", "") or row.get("message", "")).lower()
    text = " ".join([status, reason, message])
    return status not in {"", "ok", "success", "succeeded"} or any(keyword in text for keyword in ERROR_KEYWORDS)


def account_id(row: dict[str, str]) -> str:
    return (
        row.get("account_id")
        or row.get("key_id")
        or row.get("channel_id")
        or row.get("provider_account")
        or "unknown"
    )


def request_id(row: dict[str, str], index: int) -> str:
    return row.get("request_id") or row.get("id") or f"row_{index:06d}"


def analyze(rows: list[dict[str, str]], free_credit_threshold_usd: float, burst_unique_accounts: int) -> tuple[
    list[MaintenanceEvent], list[AccountSignal], dict[str, object]
]:
    events: list[MaintenanceEvent] = []
    by_account: dict[str, list[dict[str, str]]] = defaultdict(list)
    hourly_accounts: dict[str, set[str]] = defaultdict(set)
    status_counter: Counter[str] = Counter()
    previous_account = ""
    previous_was_error = False

    for index, row in enumerate(rows, start=1):
        acct = account_id(row)
        rid = request_id(row, index)
        created = parse_time(row.get("created_at", "")).isoformat()
        hour_key = parse_time(row.get("created_at", "")).strftime("%Y-%m-%dT%H:00:00%z")
        status = str(row.get("status", "") or "unknown")
        reason = str(row.get("rotation_reason", "") or "")
        by_account[acct].append(row)
        hourly_accounts[hour_key].add(acct)
        status_counter[status] += 1

        if is_error(row):
            events.append(
                MaintenanceEvent(
                    created_at=created,
                    event_type="upstream_or_account_error",
                    severity="medium",
                    account_id=acct,
                    request_id=rid,
                    evidence=f"status={status}; reason={reason}",
                    interpretation="账号池型服务在额度耗尽、Key 失效、账号异常或限流时，通常会出现这类上游错误。",
                )
            )

        if reason and reason != "available_free_credit":
            events.append(
                MaintenanceEvent(
                    created_at=created,
                    event_type="rotation_or_replacement_signal",
                    severity="high" if "exhaust" in reason.lower() else "medium",
                    account_id=acct,
                    request_id=rid,
                    evidence=f"rotation_reason={reason}",
                    interpretation="日志中出现轮换原因，说明服务可能存在账号、Key 或通道调度维护逻辑。",
                )
            )

        if previous_was_error and previous_account and acct != previous_account:
            events.append(
                MaintenanceEvent(
                    created_at=created,
                    event_type="post_error_account_switch",
                    severity="high",
                    account_id=acct,
                    request_id=rid,
                    evidence=f"previous_account={previous_account}; current_account={acct}",
                    interpretation="错误后立即切换账号/通道，是疑似号池维护系统的典型取证线索之一。",
                )
            )

        previous_was_error = is_error(row)
        previous_account = acct

    signals: list[AccountSignal] = []
    for acct, account_rows in sorted(by_account.items()):
        account_rows.sort(key=lambda row: parse_time(row.get("created_at", "")).timestamp())
        official_cost = sum(safe_float(row.get("official_cost_usd")) for row in account_rows)
        free_credit_used = sum(safe_float(row.get("free_credit_used_usd")) for row in account_rows)
        errors = sum(1 for row in account_rows if is_error(row))
        signal_parts = []
        if free_credit_used >= free_credit_threshold_usd:
            signal_parts.append("free_credit_near_threshold")
        if errors:
            signal_parts.append("has_errors")
        if len(account_rows) <= 3 and free_credit_used > 0:
            signal_parts.append("short_lived_account_usage")
        if not signal_parts:
            signal_parts.append("normal_in_sample")
        signals.append(
            AccountSignal(
                account_id=acct,
                requests=len(account_rows),
                errors=errors,
                official_cost_usd=round(official_cost, 8),
                free_credit_used_usd=round(free_credit_used, 8),
                first_seen=parse_time(account_rows[0].get("created_at", "")).isoformat(),
                last_seen=parse_time(account_rows[-1].get("created_at", "")).isoformat(),
                signal=",".join(signal_parts),
            )
        )

    for hour, accounts in sorted(hourly_accounts.items()):
        if len(accounts) >= burst_unique_accounts:
            events.append(
                MaintenanceEvent(
                    created_at=hour,
                    event_type="many_accounts_in_short_window",
                    severity="high",
                    account_id="multiple",
                    request_id="aggregate",
                    evidence=f"unique_accounts_in_hour={len(accounts)}",
                    interpretation="短时间出现大量账号/通道，可能说明服务背后存在规模化资源池。",
                )
            )

    total_revenue = sum(safe_float(row.get("retail_revenue_usd")) for row in rows)
    total_official_cost = sum(safe_float(row.get("official_cost_usd")) for row in rows)
    total_free_credit = sum(safe_float(row.get("free_credit_used_usd")) for row in rows)
    summary: dict[str, object] = {
        "rows": len(rows),
        "unique_accounts": len(by_account),
        "events": len(events),
        "errors": sum(1 for row in rows if is_error(row)),
        "status_counts": dict(status_counter),
        "official_cost_without_free_credit_usd": round(total_official_cost, 6),
        "retail_revenue_usd": round(total_revenue, 6),
        "free_credit_used_usd": round(total_free_credit, 6),
        "paid_cost_after_free_credit_usd": round(max(0.0, total_official_cost - total_free_credit), 6),
        "profit_without_free_credit_usd": round(total_revenue - total_official_cost, 6),
        "profit_with_free_credit_usd": round(total_revenue - max(0.0, total_official_cost - total_free_credit), 6),
    }
    events.sort(key=lambda event: event.created_at)
    return events, signals, summary


def write_csv(path: Path, records: list[object]) -> None:
    if not records:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(asdict(records[0]).keys()))
        writer.writeheader()
        for record in records:
            writer.writerow(asdict(record))


def render_report(summary: dict[str, object], events: list[MaintenanceEvent], signals: list[AccountSignal]) -> str:
    high_events = [event for event in events if event.severity == "high"]
    top_signals = sorted(signals, key=lambda item: (item.errors, item.free_credit_used_usd), reverse=True)[:10]
    signal_lines = "\n".join(
        f"- `{item.account_id}`：requests={item.requests}, errors={item.errors}, "
        f"free_credit_used={item.free_credit_used_usd}, signal={item.signal}"
        for item in top_signals
    )
    return f"""# 疑似号池维护痕迹分析报告

## 说明

本报告只基于日志字段做取证分析，不包含真实账号维护、自动注册、Key 轮换或上游调用代码。它用于说明：如果一个服务背后存在账号/Key/通道池维护系统，日志中可能出现哪些可核验痕迹。

## 汇总

- 日志行数：{summary["rows"]}
- 唯一账号/通道数：{summary["unique_accounts"]}
- 疑似维护事件数：{summary["events"]}
- 高风险事件数：{len(high_events)}
- 错误数：{summary["errors"]}
- 无免费额度时利润：{summary["profit_without_free_credit_usd"]} USD
- 使用免费额度后利润：{summary["profit_with_free_credit_usd"]} USD

## 重点账号/通道信号

{signal_lines or "- 暂无明显账号/通道信号。"}

## 事件类型解释

- `upstream_or_account_error`：出现额度、限流、账号异常、Key 失效等错误。
- `rotation_or_replacement_signal`：日志包含轮换、替换、额度耗尽等原因。
- `post_error_account_switch`：错误后立刻切换账号或通道。
- `many_accounts_in_short_window`：短时间内出现大量账号或通道。

## 举报使用建议

将本报告与真实证据一起提交：价格页、订单记录、客服话术、合法调用日志、错误截图、官方条款。请监管方或上游平台核查注册批量性、免费额度消耗集中性、请求来源 IP 聚集性、账号/Key 轮换和商业转售行为。
"""


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Analyze logs for safe forensic indicators of account-pool maintenance behavior.",
    )
    parser.add_argument("--input", required=True, help="CSV log file. The simulated_usage_logs.csv output is supported.")
    parser.add_argument("--output", default="forensic_pool_maintenance_output")
    parser.add_argument("--free-credit-threshold-usd", type=float, default=4.75)
    parser.add_argument("--burst-unique-accounts", type=int, default=12)
    args = parser.parse_args()

    input_path = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = read_rows(input_path)
    events, signals, summary = analyze(rows, args.free_credit_threshold_usd, args.burst_unique_accounts)

    write_csv(output_dir / "maintenance_events.csv", events)
    write_csv(output_dir / "account_pool_signals.csv", signals)
    (output_dir / "maintenance_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / "maintenance_forensic_report.md").write_text(
        render_report(summary, events, signals),
        encoding="utf-8",
    )
    print("Maintenance forensic analysis completed.")
    print(f"Report: {(output_dir / 'maintenance_forensic_report.md').resolve()}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
