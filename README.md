# 知笺（Wayfinder）

知笺是一个本地运行的笔记 Web 应用：用户可以注册登录、创建正式文字笔记，或上传图片生成待校对草稿；只有确认保存后的正文才会参与关键词/语义检索和引用问答。PostgreSQL 16 与 pgvector 是必需依赖，图片和数据库都使用可持久化的本地目录。

## 推荐路径：Docker Compose

需要 Docker Desktop（含 Compose）。在仓库根目录执行：

```powershell
Copy-Item .env.example .env
# 编辑 .env：设置本机数据库密码和稳定的 CONFIG_PROTECTION_KEY。
# CONFIG_PROTECTION_KEY 用于解密 AI 配置；不要提交 .env 或把真实密钥写入仓库。
docker compose up --build
```

等待 `db`、`api` 和 `frontend` 变为 healthy 后，打开 <http://127.0.0.1:5173>。API 文档在 <http://127.0.0.1:8000/docs>，就绪检查在 <http://127.0.0.1:8000/api/v1/health/ready>。

Compose 使用 `pgvector/pgvector:pg16`，API/Worker 首次启动会自动执行 `backend/migrations` 中未应用的迁移并创建应用目录。宿主机目录如下：

| 数据 | 默认目录 | 作用 |
| --- | --- | --- |
| PostgreSQL | `data/postgres` | 用户、笔记、索引、会话和运行元数据 |
| 应用存储 | `data/app` | 上传图片及临时文件 |

`docker compose down` 或重建容器不会删除上述 bind mount。不要手动删除这些目录；它们才是本地数据备份与迁移的边界。

## 标准演示流程

标准演示必须使用真实 AI 服务，不使用 `offline_test`：

1. 打开前端，确认 API 状态为“已就绪”，数据存储显示 PostgreSQL 16。
2. 注册一个新账户；退出后使用同一账户登录，确认登录/退出路径可用。
3. 打开侧栏底部“设置”，切换到“模型”，分别配置 OCR、Embedding 和大模型。可选择服务预设，再按需修改服务地址和模型 ID。填入真实 API Key 及服务要求的向量维度，逐项测试连接并保存。Embedding 的维度必须与测试返回的实际维度一致。
4. 在“新建正式笔记”中保存一条文字笔记。保存后可先看到语义索引“生成中”，Worker 完成后会变为“已就绪”；即使语义服务暂时不可用，正文保存和关键词检索也不能被阻断。
5. 在“笔记”顶部点击导入、拖入或粘贴图片，多张图片默认合并为一篇。在下方校阅正文、选择分类和标签后点击“保存笔记”；标题留空时从正文生成。OCR 未配置时可手工录入，上传的图片草稿会保留。
6. 在“关键词检索”中搜索刚才正文里的独特词，确认结果包含标题、证据片段和匹配来源说明。
7. 点击左侧“新聊天”即可发消息；相关笔记作为回答依据，没有相关笔记时使用模型知识回答。历史会话位于同一侧栏，支持重命名和删除。

可复现的浏览器层检查见 [`docs/development/browser-smoke.md`](docs/development/browser-smoke.md)。
有 Playwright 的本机环境可运行 `node scripts/browser-smoke.mjs`；脚本默认验证无密钥的诚实降级路径，也支持 `WAYFINDER_REQUIRE_REAL_AI=1` 验证真实 OCR、Embedding 和引用问答。首次使用时可在 `frontend` 目录执行 `npm install --no-save playwright` 和 `npx playwright install chromium`，变量用法见 [`docs/development/browser-smoke.md`](docs/development/browser-smoke.md)。

持久化复验可运行 `node scripts/compose-persistence-smoke.mjs`。该脚本会创建临时账户、图片草稿和正式笔记，执行 `docker compose down` 后重新启动，再确认数据库记录与上传图片仍可读取；设置 `WAYFINDER_REQUIRE_FRESH_STORAGE=1` 并指定不存在的专用目录，还可验证新目录与迁移自动创建。脚本不会删除 `data/postgres` 或 `data/app`。

## 没有 API Key 时的诚实降级

不配置 AI 服务或服务不可用时，仍可以注册登录、创建/编辑/浏览正式文字笔记，并使用关键词检索。界面会把 OCR、Embedding 或大模型标记为“未配置/不可用”，图片 OCR 失败会保留原图并允许手工录入；问答在大模型不可用时只显示安全的服务错误，不生成离线假答案。检索界面会明确显示“已降级为关键词检索，结果可能不完整”。

`AI_RUNTIME_MODE=offline_test` 只允许测试或开发验证，且会显示为确定性测试模式，不能与正式演示混用。

## 不使用 Docker

Python 3.12、Node.js 22 LTS、PostgreSQL 16 和 pgvector 的本机安装、启动、密钥保护与排错步骤见 [`docs/development/local-run.md`](docs/development/local-run.md)。

## 测试

```powershell
python -m pip install -e ".\backend[dev]"
python -m pytest .\backend\tests
python -m ruff check .\backend .\worker
python scripts/static_validate.py

Set-Location frontend
npm install
npm run typecheck
npm run build
Set-Location ..
```

测试通过显式的 HTTP/API seam 注入确定性 AI 结果，不需要本机已有 PostgreSQL 或供应商服务。Docker 可用时，再执行 `docker compose config` 检查 Compose 展开结果。
