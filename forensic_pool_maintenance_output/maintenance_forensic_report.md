# 疑似号池维护痕迹分析报告

## 说明

本报告只基于日志字段做取证分析，不包含真实账号维护、自动注册、Key 轮换或上游调用代码。它用于说明：如果一个服务背后存在账号/Key/通道池维护系统，日志中可能出现哪些可核验痕迹。

## 汇总

- 日志行数：800
- 唯一账号/通道数：60
- 疑似维护事件数：24
- 高风险事件数：24
- 错误数：0
- 无免费额度时利润：-1.746369 USD
- 使用免费额度后利润：0.720903 USD

## 重点账号/通道信号

- `acct_0033`：requests=16, errors=0, free_credit_used=0.04369, signal=normal_in_sample
- `acct_0051`：requests=16, errors=0, free_credit_used=0.0435556, signal=normal_in_sample
- `acct_0047`：requests=13, errors=0, free_credit_used=0.0435344, signal=normal_in_sample
- `acct_0045`：requests=13, errors=0, free_credit_used=0.0431536, signal=normal_in_sample
- `acct_0053`：requests=13, errors=0, free_credit_used=0.043038, signal=normal_in_sample
- `acct_0027`：requests=12, errors=0, free_credit_used=0.0430036, signal=normal_in_sample
- `acct_0041`：requests=12, errors=0, free_credit_used=0.0427896, signal=normal_in_sample
- `acct_0060`：requests=14, errors=0, free_credit_used=0.0427092, signal=normal_in_sample
- `acct_0005`：requests=13, errors=0, free_credit_used=0.0426372, signal=normal_in_sample
- `acct_0043`：requests=12, errors=0, free_credit_used=0.042328, signal=normal_in_sample

## 事件类型解释

- `upstream_or_account_error`：出现额度、限流、账号异常、Key 失效等错误。
- `rotation_or_replacement_signal`：日志包含轮换、替换、额度耗尽等原因。
- `post_error_account_switch`：错误后立刻切换账号或通道。
- `many_accounts_in_short_window`：短时间内出现大量账号或通道。

## 举报使用建议

将本报告与真实证据一起提交：价格页、订单记录、客服话术、合法调用日志、错误截图、官方条款。请监管方或上游平台核查注册批量性、免费额度消耗集中性、请求来源 IP 聚集性、账号/Key 轮换和商业转售行为。
