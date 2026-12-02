# 免费 Embedding 与 OCR 资源核对

核对日期：2026-11-18。范围为知笺的中文/英文印刷体笔记。仅核对公开官方资料，未登录 Cloudflare、未消耗额度、未使用密钥或进行在线推理。

## 建议

优先采用 **Cloudflare Workers AI 的 BGE-M3 做 Embedding，PaddleOCR 在本机做 OCR**。前者有每日免费层，后者没有按次 API 费用但占用本机算力。若希望全部托管，可试 Cloudflare Moondream 的视觉问答能力提取文字，但要补适配、测试中文逐字准确率，不能当作已经验证的专用 OCR。

## Cloudflare 免费额度

- Workers Free 和 Paid 都有 **10,000 Neurons/日**免费额度，所有使用这些算力的模型共享；不是每个模型各有一份。
- 每日 **00:00 UTC（北京时间 08:00）**重置。Free 超额请求失败，需要升级才能继续；Paid 超出部分按 **0.011 美元/1,000 Neurons**计费。
- 部分前沿模型要求付费计费方式；当前官方所列限制名单不含下面的 BGE-M3 和 Moondream。免费层不等于无限请求或永久不变的价格承诺。

来源：[Workers AI Pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)、[官方文档仓库对应源文件](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/docs/workers-ai/platform/pricing.mdx)。文档站在此次工具访问中返回 403，使用其官方公开仓库核实。

## Embedding：可以优先接 Cloudflare

| 项目 | 建议值与依据 |
| --- | --- |
| 模型 | `@cf/baai/bge-m3` |
| 维度 | **1024**，来自 BAAI 官方模型卡；接入时仍需以测试接口返回实际维度为准 |
| 语言 | 多语言模型，适合作为中文/英文混合笔记的起点；BAAI 声明支持 100 多种语言，实际检索效果需要自己的样例验证 |
| 用量 | 官方价格表为 **1,075 Neurons/百万输入 tokens**，约 0.012 美元/百万 tokens；如果当天免费额度全部用于它，理论约 930 万输入 tokens/日。该数值是按表计算，不是吞吐或请求数量承诺 |
| 适配器 | 知笺现有 `openai_compatible` |
| Endpoint | `https://api.cloudflare.com/client/v4/accounts/<ACCOUNT_ID>/ai/v1` |
| API Key | 有 Workers AI 权限的 Cloudflare API Token，不能填 Account ID 代替 |

Cloudflare 官方明确支持 OpenAI Embeddings API。上面的 base URL 对应 `POST .../ai/v1/embeddings`，请求使用 `model` 和 `input`。**不要把原生 `/ai/run/@cf/baai/bge-m3` 地址直接填进知笺当前的 OpenAI 兼容栏**：原生请求字段为 `text`，返回也是不同的二维数组结构。

知笺当前还会发送 `dimensions`。Cloudflare 的兼容说明未逐模型保证该参数的处理方式，因此配置成功须以“测试连接”实际通过为准；这里没有声称已用真实 Token 测通。建议超时先设为 30 秒，属于项目接入建议，不是 Cloudflare SLA。

`@cf/baai/bge-base-en-v1.5` 也存在，输出 **768 维**，但属于英语模型，因此不作为本项目中文笔记的首选。`@cf/qwen/qwen3-embedding-0.6b` 也已列入当前目录，可作为后续比较对象，不必首次接入就增加选择。

来源：[Cloudflare OpenAI compatibility](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/)、[官方兼容说明源文件](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/docs/workers-ai/configuration/open-ai-compatibility.mdx)、[BGE-M3 模型目录](https://developers.cloudflare.com/workers-ai/models/bge-m3/)、[BGE-M3 官方模型 JSON](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/workers-ai-models/bge-m3.json)、[BAAI 官方模型卡](https://huggingface.co/BAAI/bge-m3)、[英语 base 模型 JSON](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/workers-ai-models/bge-base-en-v1.5.json)、[Qwen 模型 JSON](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/workers-ai-models/qwen3-embedding-0.6b.json)。

## OCR：Cloudflare 有可尝试能力，但现有页面不能直接填完就用

### Moondream 视觉模型

Cloudflare 当前目录有 `@cf/moondream/moondream3.1-9B-A2B`。官方描述列有 OCR、视觉推理及结构化输出。它是视觉语言模型，不能据此保证中文图片逐字转录质量。

- REST 路径：`POST https://api.cloudflare.com/client/v4/accounts/<ACCOUNT_ID>/ai/run/@cf/moondream/moondream3.1-9B-A2B`。
- 请求示意：`{"task":"query","image":"data:image/png;base64,...","question":"按阅读顺序逐字提取图片中的文字，保留换行，不解释、不补写。","reasoning":false}`。
- `image` 官方 schema 支持公开 HTTPS URL 或 base64 data URI；不需要把私人图片先公开上传。
- `query` 输出文字字段为 `answer`；`caption` 任务的字段是 `caption`。Cloudflare REST 外层还包含其标准响应结构。
- 价格：**0.300 美元/百万输入 tokens、1.000 美元/百万输出 tokens**，对应 **27,273 / 90,909 Neurons/百万 tokens**，消耗上述共享免费层；不能换算为固定每天多少张图片。
- 知笺当前 OCR `json` 只发送 `image` 与可选 `model`，期望 `text` / `result.text` / `data.text`，并不会添加 OCR 问题或读取 `answer`，所以需新增适配或小型桥接服务，不能直接填写后宣称可用。

此次扫描 Cloudflare 官方当前模型目录未找到 `deepseek-ocr` 条目；不推荐凭其它平台同名模型把它填入 Cloudflare。

来源：[模型页](https://developers.cloudflare.com/workers-ai/models/moondream3.1-9B-A2B/)、[完整输入输出官方 JSON](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/workers-ai-models/moondream3.1-9B-A2B.json)、[2026-07-08 官方上线记录](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/changelog/workers-ai/2026-07-08-moondream3.1-workers-ai.mdx)、[计费](https://developers.cloudflare.com/workers-ai/platform/pricing/)。

### toMarkdown 不宜当成逐字 OCR

Cloudflare `POST .../ai/tomarkdown` 接收 multipart `files`，返回 `result[].data`。多数格式转换免费，但图片会调用模型，超出 Workers AI 免费额度可能计费。官方描述的图片流程是目标检测与图像描述，还可能缩放图片；PDF 流程则描述已有文本抽取。它不是已经确认能准确逐字处理中文扫描件的 OCR 替代品，且和本项目当前 JSON OCR 协议也不兼容。

来源：[功能与价格说明](https://developers.cloudflare.com/workers-ai/features/markdown-conversion/)、[转换流程](https://developers.cloudflare.com/workers-ai/features/markdown-conversion/how-it-works/)、[REST 请求响应](https://developers.cloudflare.com/workers-ai/features/markdown-conversion/usage/rest-api/)。上述内容同样通过官方仓库对应 `.mdx` 文件核实。

## 免费本地替代

### OCR：PaddleOCR

PaddleOCR 是 Apache 2.0 开源项目，支持中文和英文、CPU 或 GPU 本地推理。官方目前提供 PP-OCR 系列，包括 PP-OCRv6；普通印刷体笔记可先用标准 OCR 管线，无需一开始部署更大的文档 VLM。免费指没有托管 API 按次费用，安装、模型下载、本机内存与计算成本仍存在。

Python API 的 `PaddleOCR(...).predict(image)` 返回识别结果，`rec_texts` 为文字列表；官方服务化接口 `POST /ocr` 使用 `file`（base64 等）及自己的输出结构。需做很薄的转换：将知笺传来的 `image` data URI 解码送入 OCR，把按阅读顺序组合的识别文字返回为 `{"text":"..."}`。当前页面中的 `json` 适配器即可消费该桥接接口，但尚未实施或跑过真实图片。

来源：[PaddleOCR 官方仓库与许可证说明](https://github.com/PaddlePaddle/PaddleOCR)、[官方 OCR 使用与服务化文档](https://www.paddleocr.ai/latest/en/version3.x/pipeline_usage/OCR.html)、[对应源文件](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/pipeline_usage/OCR.en.md)。

### Embedding：Ollama + BGE-M3

若也希望 Embedding 不依赖外部额度，可本机运行 Ollama 的 `bge-m3`。Ollama 提供 OpenAI 兼容 `POST /v1/embeddings`，支持 `model`、`input`、`dimensions`；页面可选 `openai_compatible`。API 默认端口为 11434，本机直连 base URL 为 `http://localhost:11434/v1`；**本项目 API 在 Docker 内运行时，应使用宿主机可达地址，例如 Docker Desktop 的 `http://host.docker.internal:11434/v1`，还需确保 Ollama 实际监听可达接口**。本地 Ollama 默认不需要真实供应商 Key，不要为它伪造外部服务 Key；项目界面对无 Key 的处理及实际网络可达性需接入时确认。

来源：[Ollama BGE-M3](https://ollama.com/library/bge-m3)、[Ollama Embeddings API](https://docs.ollama.com/api/embed)、[OpenAI 兼容 API](https://docs.ollama.com/api/openai-compatibility)。

## 下一步的最小接入顺序

1. 先用 Cloudflare Token 测通 `@cf/baai/bge-m3`、1024 维，保存配置，再检查 Worker 能完成已有笔记索引。
2. 给 OCR 补本机 PaddleOCR 桥接，使用几张已知文字的中英文印刷体图片验收。
3. 若不想部署本地 OCR，再补 Cloudflare Moondream 适配并对同一批图片比较结果与免费用量。

以上是可实施方案，不代表已经取得账户凭据、部署本地服务或完成真实 AI 效果验收。
