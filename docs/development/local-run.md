# 本机启动（不使用 Docker）

本路径用于本机开发和正式演示。它不提供 SQLite 替代方案：必须安装并运行 PostgreSQL 16，并安装 pgvector 扩展（扩展名为 `vector`）。正式演示使用真实 AI 服务；`offline_test` 仅用于测试或开发验证。

## 前置条件

- Python 3.12
- Node.js 22 LTS 和 npm
- PostgreSQL 16
- PostgreSQL 的 pgvector 扩展

在目标数据库中确认扩展可用：

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

如果 PostgreSQL 不可达、版本不是 16，或服务器没有 `vector` 扩展，API 启动阶段会记录明确的依赖错误并退出；此时不会有可用的 readiness endpoint。对于已经成功启动后发生的依赖故障，readiness 会分别报告 PostgreSQL 或 pgvector 不可用；系统不会切换到 SQLite。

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

### 安装 pgvector

必须安装与 PostgreSQL 16 相匹配的 pgvector 扩展，使服务器能找到名为 `vector` 的扩展。优先使用操作系统或 PostgreSQL 发行版提供的、与当前 PostgreSQL 主版本一致的包；不同平台的官方安装选项见 [pgvector Installation](https://github.com/pgvector/pgvector#installation)。例如：

```bash
# Debian/Ubuntu（包名可能随发行版仓库略有不同）
sudo apt install postgresql-16-pgvector

# macOS/Homebrew
brew install pgvector
```

Windows 本机可以使用明确支持 PostgreSQL 16 的发行版扩展包；没有现成包时，可在 Visual Studio Developer Command Prompt 中按 pgvector 官方 Windows 流程编译当前 PostgreSQL 安装：

```cmd
set "PGROOT=C:\Program Files\PostgreSQL\16"
git clone https://github.com/pgvector/pgvector.git "%TEMP%\pgvector"
cd /d "%TEMP%\pgvector"
nmake /F Makefile.win
nmake /F Makefile.win install
```

`nmake` 来自 Visual Studio Developer Command Prompt；安装扩展通常需要管理员权限。不要把其他主版本的 `vector.dll` 混用。完成数据库初始化后，再用管理员账户执行 `SELECT extversion FROM pg_extension WHERE extname = 'vector';` 确认扩展已启用，再启动 API。

### 创建本机数据库和角色

`.env.example` 默认使用 `wayfinder` 角色和数据库。若尚未创建，可用 PostgreSQL 管理员账户执行下面的命令；`--pwprompt` 会在终端中询问应用角色密码，不把密码放进命令行：

```bash
# Linux/macOS
sudo -u postgres createuser --pwprompt wayfinder
sudo -u postgres createdb --owner=wayfinder wayfinder
sudo -u postgres psql -d wayfinder -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

```cmd
:: Windows：在 PostgreSQL 16 的命令提示符中运行
"C:\Program Files\PostgreSQL\16\bin\createuser.exe" -U postgres --pwprompt wayfinder
"C:\Program Files\PostgreSQL\16\bin\createdb.exe" -U postgres -O wayfinder wayfinder
"C:\Program Files\PostgreSQL\16\bin\psql.exe" -U postgres -d wayfinder -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

若角色或数据库已经存在，跳过对应的创建命令。然后把 `.env` 中的 `POSTGRES_PASSWORD` 和 `DATABASE_URL` 设置为该角色的实际本机凭据。

编辑未提交的 `.env`，至少确认 `POSTGRES_PASSWORD`、`DATABASE_URL` 和 `STORAGE_ROOT`。例如：

```text
postgresql://wayfinder:<本机密码>@127.0.0.1:5432/wayfinder
```

开发环境默认从操作系统 keyring 读取配置保护密钥。若 keyring 中还没有密钥，在已激活的虚拟环境中执行下面的命令并按提示输入一个稳定的本机密钥；输入内容不会回显：

```powershell
python -c "import getpass, keyring; keyring.set_password('zhijian', 'configuration', getpass.getpass('CONFIG_PROTECTION_KEY: '))"
```

不要把数据库密码、AI API Key 或配置保护密钥写入 Git。容器/无头环境则通过 `CONFIG_PROTECTION_KEY` 环境变量或外部 Secret 提供同一个稳定密钥；丢失该密钥后，受保护的 AI 配置需要重新录入，但笔记和关键词检索仍保留。

## 启动三个进程

分别打开三个终端，并在 API 与 Worker 终端激活虚拟环境。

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

访问 <http://127.0.0.1:5173>。API 默认只绑定 `127.0.0.1`；如需局域网访问，应由部署者显式修改绑定地址并自行承担网络边界责任。

## 首次启动行为

API 和 Worker 都会：

1. 创建 `STORAGE_ROOT`、`images` 和 `tmp` 目录；
2. 连接 PostgreSQL，并执行 `backend/migrations` 中未应用的 SQL 迁移；
3. 检查 PostgreSQL 主版本为 16、`vector` 扩展已启用；
4. 依赖不满足时失败，不静默切换到其他数据库。

因此，新环境不需要手工创建应用图片目录或逐条运行迁移。数据库数据在 PostgreSQL 自己的数据目录中，图片在 `STORAGE_ROOT\images` 中；备份或迁移时必须同时处理两者。

## 本机标准演示

浏览器流程与 Compose 相同：注册/登录 → 用真实服务配置向导测试并保存 OCR、Embedding、大模型 → 保存文字笔记 → 上传图片并校对 OCR → 正式化 → 关键词检索 → 创建检索会话并查看带引用的问答。完整的逐项检查表见 [`browser-smoke.md`](browser-smoke.md)。

没有 API Key 时，跳过配置向导仍可保存正式文字笔记和进行关键词检索；OCR、语义检索和问答会显示各自的不可用/降级原因，系统不会把确定性测试结果伪装成正式结果。

## 只运行测试

测试使用内存中的 HTTP 客户端和显式 readiness seam，不联系 AI 供应商，也不要求启动数据库：

```powershell
python -m pytest .\backend\tests
python -m ruff check .\backend .\worker
python scripts/static_validate.py
Set-Location frontend
npm run typecheck
npm run build
Set-Location ..
```

## 故障排查

- API 启动提示 PostgreSQL 不可用：检查服务是否运行、`DATABASE_URL` 用户/密码/端口是否正确。
- readiness 提示 `PostgreSQL 16 is required`：连接到了错误版本的服务器。
- readiness 提示 `pgvector extension is required`：在目标数据库安装 pgvector，并执行 `CREATE EXTENSION vector`。
- AI 配置提示“保护不可用”或“重新录入 API Key”：恢复同一个 keyring/`CONFIG_PROTECTION_KEY`，或在界面重新录入密钥；不要修改数据库中的密文。
- 检索显示降级：先检查 Embedding 配置、模型维度和 Worker 日志；关键词检索仍可用。
- 问答显示“大模型服务暂时不可用”：检查大模型 endpoint、模型、API Key 与服务额度；不要把该状态当作成功答案。
- 端口被占用：修改 `.env` 的 `API_PORT`/`WEB_PORT`，并让 `CORS_ORIGINS` 与新的前端地址一致。
