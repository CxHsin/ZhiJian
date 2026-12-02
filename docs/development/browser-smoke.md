# 浏览器核心冒烟测试

这份清单覆盖首版唯一需要浏览器验收的核心路径。详细的业务正确性和授权边界由 `backend/tests` 的 HTTP 合同测试负责；浏览器检查只确认用户能完成流程并看到诚实的状态提示。

## 前置条件

1. 按根目录 [`README.md`](../../README.md) 使用 Compose，或按 [`local-run.md`](local-run.md) 启动 API、Worker 和前端。
2. 打开 <http://127.0.0.1:5173>，确认登录页运行状态为“已就绪”，数据存储为 PostgreSQL 16；登录后可在底部“设置”的“运行状态”中查看。
3. 若要验收完整 AI 演示，准备用户自己拥有的真实 OCR、Embedding 和大模型服务配置。不要在截图、录屏、Issue 或仓库中留下 API Key。

## 核心路径

使用一组全新的邮箱和密码，逐项检查：

| 步骤 | 浏览器操作 | 通过条件 |
| --- | --- | --- |
| 注册 | 点击“创建账户”，填写邮箱和至少 8 位密码，点击“注册” | 出现当前账户栏，并进入笔记工作区 |
| 登录/退出 | 点击“退出登录”，再填写同一凭据并点击“登录” | 同一账户重新进入工作区；错误凭据不会登录 |
| AI 配置 | 打开侧栏底部“设置”，在“AI 服务”中对 OCR、Embedding、大模型分别填写真实服务并点击“测试连接”“保存配置” | 每项显示“可用”；Embedding 维度与服务实际返回值一致 |
| 文字笔记 | 打开“笔记”，点击“＋ 新建笔记”，填写标题和正文，点击“保存正式笔记”；保存后再次点击顶部新建 | 笔记出现在“我的笔记”，正文可重新打开；再次新建会清空编辑器 |
| 图片 OCR | 在“笔记”顶部导入、拖入或粘贴印刷体中文/英文图片 | 出现私有草稿；真实 OCR 成功时显示“已完成”及可编辑正文 |
| OCR 校对保存 | 在同一编辑区修改正文，点击“保存笔记” | 草稿变为正式笔记；修改后的正文能在笔记列表中打开 |
| 搜索 | 在“关键词检索”输入文字笔记或 OCR 笔记中的独特词，点击“检索” | 结果只来自正式笔记，显示标题、证据片段和关键词/语义/混合来源；语义未就绪时明确显示降级 |
| 引用问答 | 点击左侧“新聊天”，提问一个正式笔记中有明确答案的问题 | 回答显示引用的笔记标题和证据片段；没有大模型配置时显示安全的不可用提示，不显示伪造答案 |

## 持久化复验

在产生至少一条文字笔记和一条图片正式笔记后：

```powershell
docker compose down
docker compose up --build
```

重新登录并检查两条笔记、原图和检索结果仍存在。不要删除 `data/postgres` 或 `data/app`；删除它们属于主动删除数据，不是容器重建。

也可以使用可执行的 Compose 检查脚本：

```powershell
node scripts/compose-persistence-smoke.mjs
```

脚本会在重建前后通过 API 验证正式笔记元数据、正式化草稿和上传图片；成功后保留 Compose 服务运行，便于继续浏览器验收。

要验证“全新目录自动创建”而不是只验证已有目录，请先确认下面两个专用目录不存在，再在当前 shell 中运行：

```powershell
$env:POSTGRES_DATA_DIR = "data/t15-fresh/postgres"
$env:APP_DATA_DIR = "data/t15-fresh/app"
$env:WAYFINDER_REQUIRE_FRESH_STORAGE = "1"
node scripts/compose-persistence-smoke.mjs
```

脚本会拒绝使用已存在的专用目录，等待 readiness 同时确认迁移、PostgreSQL、pgvector 和应用存储均已就绪；它不会自动删除这些目录。

## 无 API Key 降级检查

这是独立的诚实性检查，不要求 AI 服务：跳过配置向导，保存一条文字笔记并搜索它。页面应允许该流程完成，同时显示 AI 能力“未配置”或“不可用”；搜索应明确为关键词检索且结果可能不完整。上传图片后 OCR 可以失败，但原图和草稿必须保留，允许手工录入后正式化。若创建问答会话，缺少大模型时只能显示服务错误，不能显示离线模拟回答。

## 记录结果

记录日期、提交版本、启动方式、浏览器版本和每个步骤的通过/失败。失败时保留安全的页面状态和 readiness 响应；不要复制密码、API Key、完整私人笔记、完整问答或供应商原始错误。

## 可执行浏览器检查

需要 Node.js 22 和本机 Chromium：

```powershell
Set-Location frontend
npm install --no-save playwright
npx playwright install chromium
Set-Location ..
node scripts/browser-smoke.mjs
```

脚本默认走无 API Key 的安全降级路径，因此不需要供应商密钥；它会验证注册/登录、文字笔记、图片上传后的手工校对与正式化、关键词搜索和问答不可用提示。要使用有文字的图片，可设置 `WAYFINDER_SMOKE_IMAGE` 为本机图片绝对路径。

要让脚本验收真实 OCR、Embedding 和引用问答，设置 `WAYFINDER_REQUIRE_REAL_AI=1`，并提供以下仅存在于当前 shell 的变量：

```powershell
$env:WAYFINDER_REQUIRE_REAL_AI = "1"
$env:WAYFINDER_SMOKE_IMAGE = "C:\path\to\printed-note.png"
$env:WAYFINDER_SMOKE_EXPECTED_OCR_TEXT = "图片中人工确认的短语"
$env:WAYFINDER_OCR_ENDPOINT = "https://your-ocr.example/v1"
$env:WAYFINDER_OCR_API_KEY = "<在 shell 中临时提供>"
$env:WAYFINDER_EMBEDDING_ENDPOINT = "https://your-embedding.example/v1"
$env:WAYFINDER_EMBEDDING_API_KEY = "<在 shell 中临时提供>"
$env:WAYFINDER_EMBEDDING_MODEL = "<服务模型>"
$env:WAYFINDER_EMBEDDING_DIMENSION = "<服务实际维度>"
$env:WAYFINDER_LLM_ENDPOINT = "https://your-llm.example/v1"
$env:WAYFINDER_LLM_API_KEY = "<在 shell 中临时提供>"
$env:WAYFINDER_LLM_MODEL = "<服务模型>"
node scripts/browser-smoke.mjs
```

`WAYFINDER_SMOKE_EXPECTED_OCR_TEXT` 是图片的人工参考短语，用于将真实 OCR 输出与这张图片的已知文本进行比对；脚本还会检查校对后的正文出现在搜索结果中、引用对应的笔记标题和证据片段，以及回答非空。真实密钥不会被脚本打印或写入仓库；命令完成后可用 `Remove-Item Env:WAYFINDER_*` 清理当前 shell。完整真实 AI 演示仍应记录真实服务版本与结果，但不要记录密钥或完整私人内容。
