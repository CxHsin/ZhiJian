# Cloudflare Workers AI：中文对话、工具调用与免费额度

核查日期：2026-11-22。来源仅为 Cloudflare 官方文档，使用 Ego Lite 读取实时页面。本文记录文档能力与计价，未执行账户内推理请求，也未对中文质量做实测排名。

## 结论

在“不绑定付费方式、使用每天免费额度、中文对话、原生 function calling、流式输出”的约束下，优先评估 **`@cf/zai-org/glm-4.7-flash`**。官方明确定位为多语言对话、指令遵循及多轮工具调用模型，支持超过 100 种语言；页面同时标注 Function calling = Yes 并给出 `stream: true` 示例。中文实际效果仍需项目用例测试。[1]

**不要新选 `@cf/qwen/qwen3-30b-a3b-fp8`**：虽然目录仍可找到它，且定价表仍列出价格，但模型详情页明确标注 **Deprecated 11/20/2026**。这不证明服务已立即停用，却足以排除它作为新集成的稳定默认模型。[2]

当前 Qwen 替代是 **`@cf/qwen/qwen3.8-27b`**，具备原生工具调用、推理、视觉与流式输出，但单位输出费用显著高于 GLM-4.7-Flash。它不在当前“需要付费 billing method”的清单内，因而依据官方计费规则可纳入免费计划候选。[3][4]

## 候选比较

所有下表标记支持的模型，模型页面均有 Function calling = Yes 和 `stream: true` / SSE 示例。免费可用表示未出现在官方当前“需付费方式”名单，并受通用每日额度约束；不代表无限免费或无需 Cloudflare 账户及 API 授权。

| 完整模型 ID | 上下文 tokens | 原生工具 / 流式 | 每百万输入 / 输出 Neurons | 每百万输入 / 输出美元 | 判断 |
| --- | ---: | --- | ---: | ---: | --- |
| `@cf/zai-org/glm-4.7-flash` | 131,072 | 是 / 是 | 5,500 / 36,400 | 0.0605 / 0.40 | 中文对话及多轮工具首选评估，成本低 [1][4] |
| `@cf/qwen/qwen3.8-27b` | 262,144 | 是 / 是 | 40,909 / 290,909 | 0.45 / 3.20 | 活跃 Qwen 候选，输出消耗较高 [3][4] |
| `@cf/openai/gpt-oss-20b` | 128,000 | 是 / 是 | 18,182 / 27,273 | 0.20 / 0.30 | 官方定位较低延迟，适合对照测试 [5][4] |
| `@cf/openai/gpt-oss-120b` | 128,000 | 是 / 是 | 31,818 / 68,182 | 0.35 / 0.75 | 官方定位通用生产及高推理任务 [6][4] |
| `@cf/google/gemma-4-26b-a4b-it` | 256,000 | 是 / 是 | 9,091 / 27,273 | 0.10 / 0.30 | 便宜且支持视觉，需实测中文与工具可靠性 [7][4] |
| `@cf/meta/llama-3.3-70b-instruct-fp8-fast` | 24,000 | 是 / 是 | 26,668 / 204,805 | 0.293 / 2.253 | 可用备选，当前部署上下文较短、输出更贵 [8][4] |

价格说明：GLM 模型卡输入价格为 $0.0605，定价表四舍五入显示 $0.060；计算额度优先使用官方 Neurons 数。Qwen 模型卡另外给出 $0.05 / M cached input tokens，但当前定价表没有对应 cached-input Neurons 行，本文未据此估算免费容量。

`@cf/meta/llama-3.2-3b-instruct` 同样在 11/20/2026 标注弃用，而且其详情页未标示 Function calling，因此不满足当前选型要求。[9]

## 免费额度和限制

官方定价页最后更新于 2026-11-18：[4]

- Workers Free 和 Workers Paid 都包含 **10,000 Neurons / day**。
- 每天 **00:00 UTC（北京时间 08:00）**重置。
- Free 超过额度后操作失败；超过每日额度需要 Workers Paid，超额价格为 **$0.011 / 1,000 Neurons**。
- 这相当于每日 $0.11 的名义推理计价额度，额度由同一使用范围下的不同模型共同消耗，不是每模型各送 10,000。
- 当前以下模型需要 Workers Paid 或预付 AI Gateway credits，因此不能作为“不提供付费方式”的默认：`@cf/moonshotai/kimi-k2.6`、`@cf/moonshotai/kimi-k2.7-code`、`@cf/zai-org/glm-5.2`、`@cf/zai-org/glm-5.3`、`@cf/zai-org/glm-5.3-flash`、`@cf/deepseek-ai/deepseek-v4-flash-0731`、`@cf/deepseek-ai/deepseek-v4.1-flash-1017`、`@cf/deepseek-ai/deepseek-v4-pro-0813`、`@cf/thinkingmachines/inkling-2-small`。

以每次 2,000 输入 tokens、500 输出 tokens 估算（工具定义、对话历史、推理及重复工具轮次都可能增加实际消耗）：

| 模型 | 每次 Neurons | 10,000 Neurons 大致支持次数 |
| --- | ---: | ---: |
| GLM-4.7-Flash | 29.2 | 342 |
| GPT-OSS-20B | 50.0 | 200 |
| Gemma-4-26B-A4B-IT | 31.8 | 314 |
| Qwen3.8-27B | 227.3 | 44 |

以上是单位价格计算，不是延迟、速率或中文质量保证。

## 原生工具调用和 streaming 的接口要点

Cloudflare 通过模型目录中的 Function calling 属性标记支持模型。Traditional function calling 接收工具名、说明和 JSON Schema，返回结构化 `tool_calls`，应用负责执行工具并继续下一轮；这与在提示词中要求模型打印 JSON 不同。[10][11]

标准 OpenAI SDK 可设置 baseURL 为：

```text
https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1
```

使用 `/chat/completions`，传完整 `@cf/...` 模型 ID、`messages`、`tools` 和 `stream: true`。GLM 模型页面的参数直接列出 `tools`、`tool_choice`、`parallel_tool_calls`、`stream` 以及 `stream_options`。[1][12]

**GPT-OSS 的 `/responses` 是例外**：Cloudflare 明确规定仅 GPT-OSS 支持 Responses API，且该接口仅支持 `stream: false`。GPT-OSS 模型本身仍可通过文档给出的 Workers binding / Chat Completions 路径流式输出，不能把 Responses API 的限制误读为模型完全不支持 streaming。[5][6][12]

文档确认模型同时提供工具调用与 streaming 能力，但本次未通过真实 API 请求验证“流式工具参数分片”的具体事件形状。接入时应验证 `delta.tool_calls` 的拼接、finish_reason、tool_call_id 和工具结果后的第二轮回复；不能将工具参数分片作为普通对话文本直接展示。

## 官方来源

1. GLM-4.7-Flash：<https://developers.cloudflare.com/workers-ai/models/glm-4.7-flash/>
2. Qwen3-30B-A3B-FP8（11/20/2026 弃用）：<https://developers.cloudflare.com/workers-ai/models/qwen3-30b-a3b-fp8/>
3. Qwen3.8-27B：<https://developers.cloudflare.com/workers-ai/models/qwen3.8-27b/>
4. Pricing（页面更新 2026-11-18）：<https://developers.cloudflare.com/workers-ai/platform/pricing/>
5. GPT-OSS-20B：<https://developers.cloudflare.com/workers-ai/models/gpt-oss-20b/>
6. GPT-OSS-120B：<https://developers.cloudflare.com/workers-ai/models/gpt-oss-120b/>
7. Gemma-4-26B-A4B-IT：<https://developers.cloudflare.com/workers-ai/models/gemma-4-26b-a4b-it/>
8. Llama-3.3-70B-Instruct-FP8-Fast：<https://developers.cloudflare.com/workers-ai/models/llama-3.3-70b-instruct-fp8-fast/>
9. Llama-3.2-3B-Instruct：<https://developers.cloudflare.com/workers-ai/models/llama-3.2-3b-instruct/>
10. Function calling：<https://developers.cloudflare.com/workers-ai/features/function-calling/>
11. Traditional function calling：<https://developers.cloudflare.com/workers-ai/features/function-calling/traditional/>
12. OpenAI compatible API endpoints：<https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/>
