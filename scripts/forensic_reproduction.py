from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path


UTC = timezone.utc


@dataclass
class FakeAccount:
    account_id: str
    free_credit_usd: float
    used_credit_usd: float = 0.0
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def remaining_credit_usd(self) -> float:
        return max(0.0, self.free_credit_usd - self.used_credit_usd)


@dataclass
class SimulatedRequest:
    request_id: str
    created_at: str
    account_id: str
    model_level: str
    input_tokens: int
    output_tokens: int
    official_cost_usd: float
    retail_revenue_usd: float
    free_credit_used_usd: float
    status: str
    rotation_reason: str


def token_cost_usd(
    input_tokens: int,
    output_tokens: int,
    official_input_per_1m: float,
    official_output_per_1m: float,
) -> float:
    return (input_tokens / 1_000_000) * official_input_per_1m + (
        output_tokens / 1_000_000
    ) * official_output_per_1m


def retail_revenue_usd(total_tokens: int, retail_price_per_1m: float) -> float:
    return (total_tokens / 1_000_000) * retail_price_per_1m


def choose_account(accounts: list[FakeAccount], min_remaining_usd: float) -> tuple[FakeAccount, str]:
    candidates = [account for account in accounts if account.remaining_credit_usd >= min_remaining_usd]
    if candidates:
        candidates.sort(key=lambda account: (account.used_credit_usd, account.requests))
        return candidates[0], "available_free_credit"
    accounts.sort(key=lambda account: (account.remaining_credit_usd, -account.requests), reverse=True)
    return accounts[0], "free_credit_exhausted"


def simulate(args: argparse.Namespace) -> tuple[list[FakeAccount], list[SimulatedRequest], dict[str, float]]:
    rng = random.Random(args.seed)
    accounts = [
        FakeAccount(account_id=f"acct_{idx:04d}", free_credit_usd=args.free_credit_usd)
        for idx in range(1, args.accounts + 1)
    ]
    requests: list[SimulatedRequest] = []
    start = datetime.now(UTC) - timedelta(hours=args.hours)

    for idx in range(1, args.requests + 1):
        created_at = start + timedelta(seconds=(args.hours * 3600 / max(1, args.requests)) * idx)
        input_tokens = rng.randint(args.min_input_tokens, args.max_input_tokens)
        output_tokens = rng.randint(args.min_output_tokens, args.max_output_tokens)
        official_cost = token_cost_usd(
            input_tokens,
            output_tokens,
            args.official_input_price_per_1m,
            args.official_output_price_per_1m,
        )
        revenue = retail_revenue_usd(input_tokens + output_tokens, args.retail_price_per_1m)
        account, reason = choose_account(accounts, official_cost)
        free_credit_used = min(account.remaining_credit_usd, official_cost)
        account.used_credit_usd += free_credit_used
        account.requests += 1
        account.input_tokens += input_tokens
        account.output_tokens += output_tokens
        status = "success" if free_credit_used >= official_cost else "quota_exhausted"
        requests.append(
            SimulatedRequest(
                request_id=f"req_{idx:06d}",
                created_at=created_at.isoformat(),
                account_id=account.account_id,
                model_level=args.model_level,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                official_cost_usd=round(official_cost, 8),
                retail_revenue_usd=round(revenue, 8),
                free_credit_used_usd=round(free_credit_used, 8),
                status=status,
                rotation_reason=reason,
            )
        )

    total_official_cost = sum(item.official_cost_usd for item in requests)
    total_revenue = sum(item.retail_revenue_usd for item in requests)
    total_free_credit_used = sum(item.free_credit_used_usd for item in requests)
    paid_cost_after_free_credit = max(0.0, total_official_cost - total_free_credit_used)
    accounts_used = len([account for account in accounts if account.requests > 0])
    exhausted_accounts = len([account for account in accounts if account.remaining_credit_usd <= 0.000001])
    quota_errors = len([item for item in requests if item.status == "quota_exhausted"])
    rotations = len([item for item in requests if item.rotation_reason == "free_credit_exhausted"])

    summary = {
        "accounts": float(args.accounts),
        "accounts_used": float(accounts_used),
        "exhausted_accounts": float(exhausted_accounts),
        "requests": float(args.requests),
        "quota_errors": float(quota_errors),
        "rotations_after_exhaustion": float(rotations),
        "total_input_tokens": float(sum(item.input_tokens for item in requests)),
        "total_output_tokens": float(sum(item.output_tokens for item in requests)),
        "official_cost_without_free_credit_usd": round(total_official_cost, 6),
        "retail_revenue_usd": round(total_revenue, 6),
        "free_credit_used_usd": round(total_free_credit_used, 6),
        "paid_cost_after_free_credit_usd": round(paid_cost_after_free_credit, 6),
        "profit_without_free_credit_usd": round(total_revenue - total_official_cost, 6),
        "profit_with_free_credit_usd": round(total_revenue - paid_cost_after_free_credit, 6),
    }
    return accounts, requests, summary


def write_outputs(
    output_dir: Path,
    accounts: list[FakeAccount],
    requests: list[SimulatedRequest],
    summary: dict[str, float],
    args: argparse.Namespace,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "summary.json").write_text(
        json.dumps({"parameters": vars(args), "summary": summary}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    with (output_dir / "simulated_usage_logs.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(asdict(requests[0]).keys()) if requests else [])
        writer.writeheader()
        for item in requests:
            writer.writerow(asdict(item))

    with (output_dir / "simulated_account_pool.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "account_id",
                "free_credit_usd",
                "used_credit_usd",
                "remaining_credit_usd",
                "requests",
                "input_tokens",
                "output_tokens",
            ],
        )
        writer.writeheader()
        for account in accounts:
            row = asdict(account)
            row["remaining_credit_usd"] = round(account.remaining_credit_usd, 8)
            writer.writerow(row)

    report = render_report(summary, args)
    (output_dir / "forensic_reproduction_report.md").write_text(report, encoding="utf-8")


def render_report(summary: dict[str, float], args: argparse.Namespace) -> str:
    return f"""# 疑似免费额度号池商业模式复现实验报告

## 说明

本报告是本地模拟实验，不包含真实账号注册、真实 API Key、真实上游调用或任何绕过平台限制的行为。它的用途是帮助举报材料解释：如果一个平台用大量新用户免费额度账号组成资源池，为什么可以以低于官方成本的价格对外出售，并会呈现哪些可核验的技术痕迹。

## 模拟参数

- 模拟账号数：{int(summary["accounts"])}
- 模拟请求数：{int(summary["requests"])}
- 单账号免费额度：{args.free_credit_usd} USD
- 官方输入价格：{args.official_input_price_per_1m} USD / 1M tokens
- 官方输出价格：{args.official_output_price_per_1m} USD / 1M tokens
- 对外销售价格：{args.retail_price_per_1m} USD / 1M tokens
- 模型等级：{args.model_level}

## 关键结果

- 无免费额度时官方成本：{summary["official_cost_without_free_credit_usd"]} USD
- 对外销售收入：{summary["retail_revenue_usd"]} USD
- 免费额度抵扣：{summary["free_credit_used_usd"]} USD
- 使用免费额度后的实际付费成本：{summary["paid_cost_after_free_credit_usd"]} USD
- 无免费额度利润：{summary["profit_without_free_credit_usd"]} USD
- 使用免费额度利润：{summary["profit_with_free_credit_usd"]} USD
- 被使用账号数：{int(summary["accounts_used"])}
- 额度耗尽账号数：{int(summary["exhausted_accounts"])}
- 额度耗尽类错误数：{int(summary["quota_errors"])}

## 可用于举报的核验点

1. 如果对方售价长期低于官方成本，但仍能盈利，需核查其是否依赖免费额度、补贴额度或非授权账号池。
2. 如果真实日志中出现频繁的额度耗尽、Key 失效、账号异常、线路切换，可能与账号池轮换有关。
3. 如果客服话术出现“备用号池”“新号”“共享额度”“通道恢复”等表述，应与调用失败记录、价格页、订单记录一起提交。
4. 请求上游平台核查该服务的注册批量性、免费额度消耗集中性、请求来源 IP 聚集性、支付主体与转售行为。

## 输出文件

- `simulated_usage_logs.csv`：模拟请求日志
- `simulated_account_pool.csv`：模拟账号池消耗分布
- `summary.json`：参数和汇总指标
- `forensic_reproduction_report.md`：本报告
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a local, non-abusive forensic simulation of a free-credit account-pool relay model.",
    )
    parser.add_argument("--output", default="forensic_output", help="Output directory.")
    parser.add_argument("--accounts", type=int, default=60, help="Number of simulated free-credit accounts.")
    parser.add_argument("--requests", type=int, default=800, help="Number of simulated customer requests.")
    parser.add_argument("--hours", type=int, default=24, help="Simulated traffic window.")
    parser.add_argument("--free-credit-usd", type=float, default=5.0, help="Free credit per simulated account.")
    parser.add_argument("--official-input-price-per-1m", type=float, default=0.40)
    parser.add_argument("--official-output-price-per-1m", type=float, default=1.60)
    parser.add_argument("--retail-price-per-1m", type=float, default=0.25)
    parser.add_argument("--model-level", default="standard")
    parser.add_argument("--min-input-tokens", type=int, default=400)
    parser.add_argument("--max-input-tokens", type=int, default=4000)
    parser.add_argument("--min-output-tokens", type=int, default=200)
    parser.add_argument("--max-output-tokens", type=int, default=2500)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    accounts, requests, summary = simulate(args)
    write_outputs(Path(args.output), accounts, requests, summary, args)
    print("Forensic simulation completed.")
    print(f"Report: {Path(args.output, 'forensic_reproduction_report.md').resolve()}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
