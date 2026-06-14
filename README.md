<<<<<<< HEAD
# 实验组 AI 大模型 API 中转站

这是按 `AI+大模型+API+中转站构建方案.docx` 搭建的第一阶段最小可用版本，重点覆盖：

- 统一登录和轻量网页聊天
- 用户级内部 API Token
- 真实供应商 API Key 后端加密保存
- 模型等级到真实模型的路由
- Key 池管理：学校主资源池、课题组资源池、学生自愿贡献备用池
- 点数账户、按量扣费、消费流水
- 调用日志、限流、日额度检查
- 批量任务接口和后台处理
- 管理员后台：用户、模型、Key 池、统计
- OpenAI 兼容 `/v1/chat/completions` 接口

当前版本使用 Python 标准库 + SQLite，不需要安装第三方依赖。适合作为实验组试点原型；扩展到学院/学校级时，建议替换为 FastAPI/Spring Boot + PostgreSQL/MySQL + Redis + Nginx/Kong。

## 本地启动

```powershell
python run.py
```

如果使用 Codex 自带 Python，可运行：

```powershell
C:\Users\LoongLee\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe run.py
```

打开：

```text
http://127.0.0.1:8000/app
```

默认本地管理员：

```text
用户名：admin
密码：admin123456
```

正式使用前请复制 `.env.example` 为 `.env`，修改 `APP_SECRET`、`ADMIN_PASSWORD`，并通过环境变量启动。

## Docker 启动

```powershell
copy .env.example .env
docker compose up -d --build
```

## 配置真实模型供应商

默认内置三个 mock 模型，用于验证登录、Token、扣费、日志链路。

要转发到真实 OpenAI 兼容供应商：

1. 登录网页后台。
2. 在“管理 / 添加供应商 Key”填写：
   - 资源池：学校主资源池、课题组资源池或学生自愿贡献备用池
   - 供应商：例如 `openai`
   - Base URL：例如 `https://api.openai.com/v1`
   - API Key：真实供应商 Key
   - 支持模型：例如 `gpt-4.1-mini,gpt-4.1`
3. 在“管理 / 添加模型映射”填写：
   - 供应商：与 Key 的供应商一致
   - 真实模型名：例如 `gpt-4.1-mini`
   - 模型等级：基础、标准或高级

用户侧只选择模型等级，后端负责映射到真实模型和 Key 池。

## 科研 API

### 通用聊天接口

```http
POST /api/v1/llm/chat
Authorization: Bearer <平台内部 API Token>
Content-Type: application/json
```

```json
{
  "model_level": "standard",
  "task_type": "research_chat",
  "messages": [
    {"role": "user", "content": "请帮我解释这段实验结果可能说明什么问题。"}
  ]
}
```

### OpenAI 兼容接口

```http
POST /v1/chat/completions
Authorization: Bearer <平台内部 API Token>
Content-Type: application/json
```

```json
{
  "model": "standard",
  "messages": [
    {"role": "user", "content": "总结这段文本"}
  ]
}
```

### 批量任务

```http
POST /api/v1/jobs
Authorization: Bearer <平台内部 API Token>
Content-Type: application/json
```

```json
{
  "job_type": "batch_summary",
  "model_level": "basic",
  "items": [
    {"id": "paper_001", "text": "Large language models have demonstrated..."},
    {"id": "paper_002", "text": "Experimental results show..."}
  ]
}
```

查询：

```http
GET /api/v1/jobs/{job_id}
Authorization: Bearer <平台内部 API Token>
```

## 重要说明

- 平台 Token 与真实供应商 Key 分离，数据库只保存平台 Token 哈希。
- 真实供应商 Key 已做应用层加密保存；生产环境建议改为 Vault、KMS 或学校统一密钥管理。
- 当前限流为单进程内存限流；多实例部署时应替换为 Redis 限流。
- 当前 SQLite 适合试点；多人长期使用建议迁移到 PostgreSQL 或 MySQL。
- 平台不是公开代理服务，不提供任意 URL 转发，不应对外开放注册。

## Linux 服务器稳定试点部署

推荐 Ubuntu 24.04 LTS，也兼容 Ubuntu 22.04 LTS。部署方式为 Python venv + SQLite + systemd + Nginx HTTPS，不安装 Docker、PostgreSQL 或 Redis。

在服务器上准备好域名解析后执行：

```bash
sudo APP_DOMAIN=ai.example.edu CERTBOT_EMAIL=admin@example.edu bash deploy/linux/install.sh
```

如果不传 `ADMIN_PASSWORD`，脚本会自动生成管理员密码，并保存到：

```text
/root/relay-station-admin-password.txt
```

主要路径：

```text
程序目录：/opt/relay-station
配置文件：/etc/relay-station/relay-station.env
SQLite 数据：/var/lib/relay-station/relay_station.sqlite3
日志目录：/var/log/relay-station
备份目录：/var/backups/relay-station
```

常用运维命令：

```bash
sudo systemctl status relay-station
sudo systemctl restart relay-station
curl -fsS http://127.0.0.1:8000/healthz
sudo /usr/local/bin/relay-station-backup
sudo /usr/local/bin/relay-station-healthcheck
```

生产环境保护：

- 设置 `APP_ENV=production` 后，必须显式配置 `APP_SECRET`。
- `ADMIN_PASSWORD` 不能使用默认值。
- 真实供应商 API Key 不写入仓库，只通过后台或服务器本地配置注入。

## 多供应商预设

后台已预设国内外混合供应商模板：

- OpenAI
- DeepSeek
- 通义千问 OpenAI-compatible
- SiliconFlow

管理员进入“管理 / 添加供应商 Key”，选择供应商模板后会自动填充供应商、Base URL 和支持模型。保存 Key 后，同等级请求会优先走已配置 Key 的真实模型；没有真实 Key 时仍可用内置 mock 模型验证链路。
=======
# api_transmission
>>>>>>> 56d0fcd68648596bbb4e56118c615d59aa83f782
