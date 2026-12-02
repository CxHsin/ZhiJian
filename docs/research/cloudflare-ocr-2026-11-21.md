# Cloudflare OCR 当前可用性复核

核对日期：2026-11-21。直接读取 Cloudflare 官方文档仓库 `production` 分支；未使用账户密钥、未调用推理接口。这里的“可用”指当前官方目录提供且未标记弃用，不代表已验证某个账户的实时服务或中文识别效果。

## 结论

**Cloudflare Workers AI 有能用于 OCR 的视觉模型，当前最明确的候选是 `@cf/moondream/moondream3.1-9B-A2B`。** 官方模型 JSON 描述直接列出 OCR，归类为 Image-to-Text，并明确写有 `"deprecated": false`，没有计划弃用日期。它是视觉语言模型，中文逐字转录、复杂排版和手写效果仍需用实际样本测试。[官方模型 JSON](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/workers-ai-models/moondream3.1-9B-A2B.json)

扫描当前官方模型目录，未发现名为 DeepSeek-OCR、PaddleOCR 或专门以 OCR 命名的独立模型条目；这不意味着 Cloudflare 没有 OCR 能力。[当前模型目录](https://github.com/cloudflare/cloudflare-docs/tree/production/src/content/workers-ai-models)

## 调用方式与项目适配

原生 REST 路径为 `POST https://api.cloudflare.com/client/v4/accounts/<ACCOUNT_ID>/ai/run/@cf/moondream/moondream3.1-9B-A2B`，模型输入可写为：

```json
{
  "task": "query",
  "image": "data:image/png;base64,...",
  "question": "按阅读顺序逐字提取图片文字，保留换行，不解释、不补写。",
  "reasoning": false
}
```

官方 schema 支持图片 HTTPS URL 或 base64 data URI；`query` 的文字输出字段是 `answer`。因此知笺现有只发送 `{image, model}`、只读取 `text` 等字段的 JSON OCR 适配器，仍需加一层请求与响应转换。上面的提示词是接入建议，不是官方对识别准确率的保证。[输入与输出 schema](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/workers-ai-models/moondream3.1-9B-A2B.json)

## 免费额度与价格

- Workers Free 和 Paid 都有每日合计 **10,000 Neurons** 免费额度，跨模型共享，OCR 与 Embedding 会消耗同一额度；每日 00:00 UTC，即北京时间 08:00 重置。
- Free 超额后请求失败；Paid 超额按 **0.011 美元 / 1,000 Neurons** 计费。
- Moondream 为 **0.300 美元 / 百万输入 tokens、1.000 美元 / 百万输出 tokens**，对应 **27,273 / 90,909 Neurons / 百万 tokens**。当前必须付费计费方式的模型名单不包含它。
- 免费额度不能直接换算为固定每天多少张图片，取决于输入与输出 token 用量。

来源：[官方价格文档](https://developers.cloudflare.com/workers-ai/platform/pricing/)、[本次直接核对的官方价格源文件](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/docs/workers-ai/platform/pricing.mdx)。

## 其它视觉候选与弃用提醒

- `@cf/meta/llama-3.2-11b-vision-instruct`：官方标记支持 vision、`deprecated: false`，可用于图像问答；本次没有验证其 OCR 效果。[官方 JSON](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/workers-ai-models/llama-3.2-11b-vision-instruct.json)
- `@cf/mistralai/mistral-small-3.1-24b-instruct`：官方描述支持视觉理解，`deprecated: false`；同样没有 OCR 效果保证。[官方 JSON](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/workers-ai-models/mistral-small-3.1-24b-instruct.json)
- **不建议新接入旧 LLaVA**：`llava-1.5-7b-hf` 虽仍写着 `deprecated: false`，但同时有 `planned_deprecation_date: 2026-11-20`，已早于本次核对日期，存在目录字段不同步的风险。[官方 JSON](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/workers-ai-models/llava-1.5-7b-hf.json)

实际建议：若要托管 OCR，可以优先评估 Moondream 并补协议适配；若只问 Cloudflare 是否提供 OCR 能力，答案是提供。此次仅核对可用性与协议，没有修改应用实现。


## 知笺接入验证（2026-11-21）

已新增 `cloudflare_ocr` 适配器：原生 `query` 请求、图片 data URI、关闭推理与流式输出；兼容 `result.answer` 和线上实测的 `result.result.answer` 响应。连接探针使用包含 `WAYFINDER OCR 123` 的图片，替代空白像素。

已使用现有账户配置验证部署后的连接测试、`POST /api/v1/note-drafts` 上传识别与正文回填，英文探针逐字一致。合成中文样例存在明显漏字和错字，不能以接口成功代替中文识别质量验收；用户需要校阅结果。未在本文保存密钥。
