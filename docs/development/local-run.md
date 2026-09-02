# 本机启动（不使用 Docker）

本路径用于本地开发和正式演示。它不提供 SQLite 替代方案：必须安装并运行 PostgreSQL 16，并安装 `pgvector` 扩展。AI 离线模式只用于自动化测试或开发验证，不能作为正式演示模式。

## 前置条件

- Python 3.12
- Node.js 22 LTS 和 npm
- PostgreSQL 16
- PostgreSQL 的 pgvector 扩展（扩展名为 `vector`）

在目标数据库中确认扩展可用：

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

如果服务器没有 pgvector，API 启动会以清晰的依赖错误退出，readiness 也会报告 `pgvector extension is required`。

## 安装

在仓库根目录执行：

```powershell
Copy-Item .env.example .env
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".\backend[dev]"
Set-Location frontend
npm install
Set-Location ..
```

编辑 `.env` 中的 `POSTGRES_PASSWORD` 和 `DATABASE_URL`。桌面/本机运行的配置保护密钥从操作系统安全存储读取，不要写入 `.env`。`DATABASE_URL` 应指向本机 PostgreSQL，例如：

```text
postgresql://wayfinder:<password>@127.0.0.1:5432/wayfinder
```

不要把真实密码、API Key 或配置保护密钥写入仓库。无界面部署应通过 `CONFIG_PROTECTION_KEY` 环境变量或外部 Secret 提供保护密钥，不以明文配置文件作为兜底。

## 启动三个进程

分别打开三个终端，并在第一个终端激活虚拟环境。

API：

```powershell
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "$PWD\backend"
if (-not $env:API_HOST) { $env:API_HOST = "127.0.0.1" }
if (-not $env:API_PORT) { $env:API_PORT = "8000" }
python -m uvicorn app.main:app --host $env:API_HOST --port $env:API_PORT
```

Worker：

```powershell
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "$PWD\backend"
python -m worker.main
```

前端：

```powershell
Set-Location frontend
npm run dev
```

访问 <http://127.0.0.1:5173>。API 默认只绑定 `127.0.0.1`；如需局域网访问，应由部署者显式修改绑定地址，并自行承担网络边界责任。

## 首次启动行为

API 和 Worker 都会：

1. 创建 `STORAGE_ROOT`、`images` 和 `tmp` 目录；
2. 连接 PostgreSQL，并执行 `backend/migrations` 中未应用的 SQL 迁移；
3. 检查 PostgreSQL 主版本为 16、`vector` 扩展已启用；
4. 依赖不满足时失败，不静默切换到其他数据库。

## 只运行测试

测试使用内存中的 HTTP 客户端和显式 readiness seam，不联系 AI 供应商，也不要求启动数据库：

```powershell
python -m pytest .\backend\tests
python -m ruff check .\backend
```

若要手工查看离线测试配置，可复制 `.env.test.example`；不要将该配置用于 `FORMAL_DEMO=true`。应用会拒绝这种组合。
