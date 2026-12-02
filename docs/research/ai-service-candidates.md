# AI Service Candidates

Research date: 2026-09-01

This note records first-party API facts for the service-selection decision. It does not choose a provider and contains no credentials.

## LLM: DeepSeek

- The official API documentation exposes an OpenAI-format base URL at `https://api.deepseek.com` and a chat completions endpoint at `/chat/completions`.
- The official documentation shows bearer-token authentication and model selection through the request body.
- Source: [DeepSeek API quick start](https://api-docs.deepseek.com/)
- Source: [DeepSeek models and pricing](https://api-docs.deepseek.com/quick_start/pricing)

## Embedding: Qwen via Alibaba Cloud Model Studio

- The official documentation provides an OpenAI-compatible Embedding interface.
- The documented base URL uses a Model Studio workspace endpoint, and the request uses an API key plus a model name.
- `text-embedding-v4` is documented with configurable output dimensions, including 1024 as the default shown in the table; the page lists Chinese, English, and other major languages.
- Source: [OpenAI-compatible Embedding](https://help.aliyun.com/zh/model-studio/embedding-interfaces-compatible-with-openai)

## OCR candidate: Tencent Cloud

- The official GeneralBasicOCR API uses `ocr.tencentcloudapi.com`.
- It accepts either an image URL or Base64 image data. The documented Base64 limit is 10 MB, and PNG, JPG, JPEG, BMP, and PDF are listed formats.
- The page documents automatic language detection, text box coordinates, tilt correction, and Chinese/English plus multiple other languages. It recommends the high-accuracy general OCR API for better recognition quality.
- Source: [Tencent Cloud GeneralBasicOCR](https://cloud.tencent.com/document/product/866/33526)

## OCR candidate: Baidu AI Cloud

- The official high-precision general OCR documentation accepts image data as Base64 or URL input.
- The documented encoded image limit is 10 MB; the page lists JPG, JPEG, PNG, and BMP formats and image dimension constraints.
- Baidu's OCR product documentation also describes multi-language and private-deployment offerings, but the exact API product and commercial terms should be confirmed before implementation.
- Source: [Baidu high-precision general OCR](https://cloud.baidu.com/doc/OCR/s/1k3h7y3db)

## Selection questions

- Confirm whether DeepSeek remains the LLM candidate and Qwen `text-embedding-v4` remains the Embedding candidate.
- Choose the OCR provider after checking account availability, regional access, quota, and expected recognition quality on the project's Chinese/English printed-note samples.

## Decision status

The project will not fix a provider or model in the product. The first-run configuration wizard will let the user enter the service type, endpoint, API key, and model name as applicable. The candidates above remain examples for later configuration and testing, not mandatory dependencies.
