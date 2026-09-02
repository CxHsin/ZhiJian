# 知笺（Wayfinder）

这是知笺首版本地 Web 应用的运行骨架。T01 建立了 FastAPI API、React/TypeScript/Vite 前端、PostgreSQL 16 + pgvector、独立 Worker、自动迁移、持久化目录和公开 HTTP 合同测试基线。账户、笔记、OCR、检索和问答由后续票据实现。

## Docker Compose 演示

需要 Docker Desktop（含 Compose）。首次运行：

```powershell
Copy-Item .env.example .env
# Set CONFIG_PROTECTION_KEY in the shell or provide it through an external Secret.
docker compose up --build
```

打开 <http://127.0.0.1:5173>。API 文档在 <http://127.0.0.1:8000/docs>，就绪检查在 <http://127.0.0.1:8000/api/v1/health/ready>。

Compose 将数据库写入 `data/postgres`，应用图片/临时文件写入 `data/app`。两者均为宿主机挂载目录；删除容器不会删除这些目录。API 启动时会执行迁移并要求 PostgreSQL 16 和 `vector` 扩展。缺少 PostgreSQL 或 pgvector 时，API/数据库健康检查会失败，不会回退到 SQLite 或其他存储。

## 不使用 Docker

完整的 Python 3.12、Node.js 22 LTS、PostgreSQL 16 + pgvector 本机启动步骤见 [`docs/development/local-run.md`](docs/development/local-run.md)。

## AI 模式边界

默认和 Compose 正式演示模式为 `AI_RUNTIME_MODE=real`；它只允许真实服务适配器。自动化测试使用 `APP_ENV=test` + `AI_RUNTIME_MODE=offline_test` 的确定性模式，运行时元信息会明确标记为 test-only，且配置校验禁止把它标记为正式演示。

## 测试

```powershell
python -m pip install -e ".\backend[dev]"
python -m pytest .\backend\tests
python -m ruff check .\backend
```

测试位于 HTTP/API 外部行为边界；数据库探针通过显式测试 seam 注入，因而不要求本机已有 PostgreSQL。Compose 配置可用 `docker compose config` 做静态校验。
