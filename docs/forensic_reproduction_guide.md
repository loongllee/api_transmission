# 疑似免费账号号池的安全复现与举报指南

## 原则

不要真实复现批量注册、薅新手礼包、账号共享、规避限额或转售链路。安全复现的目标是解释商业和技术模式，而不是复制违规操作。

本项目提供的 `scripts/forensic_reproduction.py` 只做本地模拟：

- 不注册账号
- 不请求真实上游 API
- 不生成真实 API Key
- 不绕过任何平台限制
- 只生成模拟日志、账号池消耗分布和报告

## 如何运行

```powershell
python scripts\forensic_reproduction.py --output forensic_output
```

也可以调整参数：

```powershell
python scripts\forensic_reproduction.py `
  --accounts 80 `
  --requests 1200 `
  --free-credit-usd 5 `
  --official-input-price-per-1m 0.40 `
  --official-output-price-per-1m 1.60 `
  --retail-price-per-1m 0.25 `
  --output forensic_output
```

输出文件：

- `summary.json`：模拟参数和汇总指标
- `simulated_usage_logs.csv`：模拟请求日志
- `simulated_account_pool.csv`：模拟账号池消耗分布
- `forensic_reproduction_report.md`：可放入举报材料的说明报告

## 分析疑似“号池自动维护”痕迹

不要编写或运行真实账号维护、注册、轮换、绕限额代码。可以用日志分析方式说明“如果存在维护系统，日志会留下哪些痕迹”。

运行：

```powershell
python scripts\forensic_pool_maintenance_analyzer.py `
  --input forensic_output\simulated_usage_logs.csv `
  --output forensic_pool_maintenance_output
```

输出文件：

- `maintenance_events.csv`：疑似维护事件，例如额度耗尽、错误后切换账号、短时间大量账号出现。
- `account_pool_signals.csv`：按账号/通道聚合的消耗、错误和异常信号。
- `maintenance_summary.json`：汇总指标。
- `maintenance_forensic_report.md`：可放进举报材料的维护痕迹说明。

如果你有自己合法取得的调用日志，也可以先脱敏成 CSV 再分析。建议字段包括：

- `request_id`
- `created_at`
- `account_id` 或 `key_id` 或 `channel_id`
- `status`
- `rotation_reason`
- `official_cost_usd`
- `retail_revenue_usd`
- `free_credit_used_usd`

## 如何和真实证据对应

模拟报告只能说明“这种模式为何可能盈利、会留下什么痕迹”。举报时还需要真实证据支撑：

1. 价格页、套餐页、群公告、客服话术截图。
2. 订单、付款、发票或无法开票的说明。
3. 你本人合法调用产生的请求时间、模型名、返回状态、错误信息。
4. 低价长期低于官方成本的对比表。
5. 上游平台服务条款中关于免费额度、账号共享、转售、规避限制的条款。

## 可核验的技术痕迹

- 频繁出现 quota exceeded、rate limit、account disabled、key invalid 等错误。
- 客服反复要求“换线路”“等通道恢复”“切备用池”。
- 同一套餐表现出明显的模型能力波动。
- 售价长期低于官方成本价，却宣称可稳定大量供应。
- 无法提供正规上游采购、企业合同或发票证明。

## 举报材料建议结构

```text
一、被举报对象
平台名称、网址、群号、客服号、收款主体。

二、核心事实
该平台以明显低于官方成本的价格出售大模型 API 服务，疑似利用大量新用户免费额度账号构成资源池并转售。

三、证据目录
公开宣传、价格对比、购买记录、合法调用日志、错误记录、客服话术、官方条款。

四、技术模式说明
附本地模拟报告，说明号池调度、免费额度抵扣和低价盈利之间的关系。

五、请求核查
请求上游平台核查注册批量性、免费额度消耗集中性、请求来源 IP 聚集性、账号/Key 轮换和商业转售行为。
```

## 不建议做的事

- 不要批量注册账号或指导他人注册账号。
- 不要购买、借用或收集他人的账号和 Key。
- 不要绕过验证码、风控、实名、设备限制或地域限制。
- 不要入侵对方后台、扫描未授权接口或抓取用户隐私。
- 不要伪造客服记录、订单或调用日志。
