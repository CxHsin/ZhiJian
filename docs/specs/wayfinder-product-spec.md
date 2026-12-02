# Wayfinder 首版产品规格：基于 OCR 与语义检索的笔记管理系统

## Problem Statement

用户需要在本地管理自己的知识内容，但纸面资料通常以图片存在，直接录入成本高，OCR 结果又不能未经检查就当作可靠笔记。现有规划已经分别确定了账户隔离、笔记与 OCR 识别结果的生命周期、关键词与语义检索、基于笔记证据的智能问答、AI 服务配置和本地部署等规则，但这些决策尚未合并为一份可以直接指导实现、测试和演示的产品契约。

如果没有统一规格，实现容易产生以下问题：待校对内容被错误地纳入检索，重新 OCR 覆盖用户修订，索引更新期间返回旧正文，问答引用了其他用户或模型自身知识，AI 服务失败时基础笔记功能被一并阻断，管理员通过运维界面接触私人内容，以及测试只能依赖不可复现的外部服务。

本规格将 Wayfinder 的决策地图（Issue #1–#14）和项目领域上下文合并为首版可实现、可本地运行、可演示、可复现验收的产品要求。它描述用户可观察的行为、必须保持的安全边界、服务和部署契约，以及完成实现所需的测试边界。

## Solution

Wayfinder 是一个浏览器访问的本地 Web 应用。普通用户可以注册、登录、创建文字笔记，或上传印刷体中文/英文图片生成笔记草稿；用户校对并保存后，内容才成为正式笔记。正式笔记可以被关键词检索、语义检索和基于证据的智能问答使用。

主要入口是聊天式笔记检索会话。每次提问默认使用关键词和语义检索形成混合检索结果，并展示笔记标题、分类、标签、证据片段和匹配来源。智能问答只能使用当前用户正式笔记中的证据；证据不足时明确拒答，不调用 Web Search，也不把模型自身知识伪装成笔记结论。

OCR、Embedding 和大模型通过统一的内部能力接口接入真实 AI 服务。供应商和模型不固定，用户首次启动时分别配置服务。没有配置或服务不可用时，系统保留基础笔记管理和关键词检索；AI 能力必须显示不可用或降级原因，不得用离线模拟结果冒充正式演示结果。离线测试模式只用于自动化测试和开发验证。

首版技术基线是 Python 3.12 + FastAPI、React + TypeScript + Vite、PostgreSQL 16 + pgvector 和独立 Worker。推荐通过 Docker Compose 启动，也提供不使用 Docker 的本机启动路径。数据库和图片使用可挂载的本地数据目录持久化，数据库迁移和必要目录在首次启动时自动完成。

## User Stories

1. As a new user, I want to register an account, so that I can keep my notes separate from other users.
2. As a registered user, I want to log in and log out, so that access to my private notes is controlled by my authenticated session.
3. As a user with a disabled account, I want access to be refused clearly, so that an account state change cannot be bypassed through an existing product flow.
4. As a user, I want the system to preserve my account isolation across every note, image, OCR result, index, search session, and answer, so that no other user can access my private content indirectly.
5. As a first-time user, I want to see an AI 服务配置向导, so that I understand which optional capabilities are available before I try OCR, semantic retrieval, or question answering.
6. As a user without all three AI configurations, I want to skip the AI 服务配置向导 or finish only part of it, so that I can still use note management and keyword retrieval.
7. As a user, I want to configure OCR, Embedding, and large-language-model services independently, so that one missing or failing service does not unnecessarily disable unrelated capabilities.
8. As a user, I want to enter a service type, endpoint, API Key, model name when required, and embedding dimension when required, so that the system can connect to the service I actually use.
9. As a user, I want to use a preset service adapter or a compatible custom endpoint, so that the product does not force me to use one supplier or model.
10. As a user, I want to test each service independently with a minimal request, so that I can distinguish authentication, connectivity, response-format, model, and dimension problems before using the service.
11. As a user, I want a failed service test to be savable as an unavailable configuration, so that I can finish setup and repair the configuration later.
12. As a user, I want my API Key to be encrypted at rest and shown only in masked form, so that ordinary screens cannot reveal my secret.
13. As a user, I want to replace or delete an API Key without exporting or displaying the old value, so that secret rotation is possible without weakening protection.
14. As a user, I want a changed Embedding model or vector dimension to invalidate the semantic index and offer rebuilding, so that vectors are never silently mixed across incompatible configurations.
15. As a user, I want to create a text note with an editable title and body, so that I can record knowledge without an image or AI service.
16. As a user, I want to upload an image containing printed Chinese or English text, so that the system can help me start a note from paper material.
17. As a user, I want an uploaded image to first create a 笔记草稿, so that OCR output is visibly provisional and cannot become searchable before I review it.
18. As a user, I want OCR to return editable text and optional text-block positions, so that I can correct recognition errors while retaining useful layout information when the service supports it.
19. As a user, I want OCR failure to preserve the original image and draft, so that a temporary service problem does not lose my source material.
20. As a user, I want to manually enter or edit text after OCR failure, so that I can still turn an image into a formal note without a working OCR service.
21. As a user, I want to edit 待校对内容 before saving, so that OCR mistakes do not enter my formal note.
22. As a user, I want saving a reviewed draft to create a 正式笔记, so that only content I have confirmed can participate in retrieval and intelligent question answering.
23. As a user, I want the formal note to retain the original image, the latest OCR 原文, and my final正文, so that I can compare the source, machine result, and approved content.
24. As a user, I want a later OCR run to create new provisional content without overwriting my confirmed正文, so that re-recognition cannot destroy my corrections.
25. As a user, I want to edit and save a formal note, so that keyword retrieval immediately reflects the latest approved text.
26. As a user, I want to delete a formal note, so that its image, OCR content, formal content, semantic chunks, and retrieval indexes are removed together; I accept that the first version has no recycle bin.
27. As a user, I want to assign at most one flat 分类 or leave a note 未分类, so that every formal note has a simple primary organization.
28. As a user, I want to create and assign multiple user-defined 标签, so that I can describe a note across several dimensions.
29. As a user, I want tag names to be unique within my account and normalized for surrounding whitespace, so that duplicate labels do not arise from accidental spaces.
30. As a user, I want deleting a 分类 to move its notes to 未分类, so that deleting organization metadata never deletes notes.
31. As a user, I want deleting a 标签 to remove only its associations, so that the notes themselves remain intact.
32. As a user, I want keyword retrieval to search only my formal notes, so that drafts, OCR-only results, and other users' content cannot affect results.
33. As a user, I want to select one 分类 or all categories and require all selected 标签 to match, so that retrieval scope reflects my explicit filters.
34. As a user, I want 分类 and 标签 filters to combine with AND semantics, so that every returned note satisfies all selected constraints.
35. As a user, I want to list notes using only filters with no keyword, so that filters are useful as an independent browsing operation.
36. As a user, I want search results to show title, 分类, 标签, evidence snippets, and matching-source explanations, so that I can understand why a note was returned without seeing raw similarity scores.
37. As a user, I want the normal note list sorted by most recently updated with title as a stable tie-breaker, so that browsing is predictable.
38. As a user, I want a query with both retrieval capabilities available to combine keyword and semantic candidates with an initial 50%/50% weighting, so that exact terms and meaning both contribute to ranking.
39. As a user, I want a result to identify whether it came from keyword matching, semantic matching, or both, so that the ranking remains explainable.
40. As a user, I want semantic-index updating to stop old versions from being used, so that retrieval never cites stale content after I save an edit.
41. As a user, I want an index failure to leave the formal note and keyword retrieval usable, so that semantic indexing is a recoverable enhancement rather than a save prerequisite.
42. As a user, I want to see the semantic-index status and retry it, so that I can recover from a temporary Embedding or Worker failure.
43. As a user, I want semantic retrieval to degrade to keyword retrieval when Embedding is unavailable, with that degradation shown explicitly, so that I know the search result is incomplete.
44. As a user, I want to ask a question in a 笔记检索会话, so that I can retrieve and understand my notes conversationally.
45. As a user, I want to ask follow-up questions in the same session, so that the conversation can use prior session context while staying within my formal notes.
46. As a user, I want session messages to remain separate from notes, so that a conversation never silently changes my knowledge base.
47. As a user, I want a successful answer to include the titles and evidence片段 supporting it, so that I can verify the conclusion against my formal notes.
48. As a user, I want a question with insufficient evidence to receive an explicit “当前笔记不足以回答” response, so that the system does not invent an answer.
49. As a user, I want insufficient-evidence questions to skip the large model, so that the result cannot be filled with unsupported model knowledge.
50. As a user, I want the system never to trigger Web Search or mix external资料 into note Q&A in this version, so that the source boundary remains clear.
51. As a user, I want a large-model failure to produce a safe service-error feedback message instead of an answer, so that I know what failed and how to repair it.
52. As an administrator, I want to view non-sensitive account information and account status, so that I can operate the local system.
53. As an administrator, I want to enable, disable, or reset login status for an account, so that I can perform basic account management.
54. As an administrator, I want to see AI service availability, last test time, error category, and脱敏运行指标, so that I can diagnose operations without reading secrets or private content.
55. As an administrator, I want to see request counts, success/failure counts, latency, and index queue status in redacted form, so that service health is observable.
56. As an administrator, I want the system to prevent me from reading, searching, exporting, or changing any user's formal notes, images, OCR originals, drafts, or answer evidence, so that the operational role cannot bypass privacy boundaries.
57. As a user or administrator, I want security and operational actions recorded as 审计事件, so that important activity can be reviewed.
58. As a user or administrator, I want audit events to contain actor, time, action, object identifier, and outcome but never passwords, API Keys, complete notes, or complete answers, so that auditability does not become a data-leak channel.
59. As a maintainer, I want the application to run with the fixed local runtime baseline and automatic migrations, so that a new environment can be reproduced.
60. As a maintainer, I want PostgreSQL data and uploaded images to live in mountable persistent storage, so that recreating containers does not delete application data.
61. As a maintainer, I want real AI services used in the formal demonstration path and deterministic offline services used only by automated tests and development verification, so that demonstration results are honest and tests are repeatable.
62. As a maintainer, I want evaluation-model configuration isolated from user production configuration and UI, so that RAGAS evaluation cannot accidentally affect user answers.
63. As a maintainer, I want a fixed golden test set and versioned test report, so that functional correctness and AI quality can be compared across changes.
64. As a maintainer, I want external Benchmarks downloaded only for local supplementary evaluation when redistribution rights are unclear, so that test data licensing does not become an accidental distribution obligation.

## Implementation Decisions

### Product boundary and architecture

- The first release is a browser-based local Web application, not a native desktop client.
- The backend uses FastAPI, the frontend uses React with TypeScript and Vite, relational and vector data use PostgreSQL 16 with pgvector, and semantic-index updates run in an independent Worker. Redis is not required.
- Docker Compose is the recommended reproducible demonstration path. A non-Docker local path must also be documented for Python 3.12, Node.js 22 LTS, PostgreSQL 16, and pgvector.
- The built frontend may be served by the local Web service for demonstration. Development may run the backend, Worker, and Vite development server separately.
- The first startup performs database migrations and creates required storage directories. The default bind address is local-only; LAN exposure may be configured for headless local deployment. Public Internet deployment, HTTPS, and reverse-proxy guarantees are out of scope.
- Database records hold note, user, category, tag, session, service-status, index-job, and audit metadata. Uploaded image bytes live in a mountable application data directory, with database metadata linking them to the owning user and note.

### Identity, ownership, and authorization

- Every user-owned resource is scoped by the authenticated user identity. The scope includes formal notes, drafts, source images, OCR results, semantic chunks, indexes, note-retrieval sessions, session messages, and answer evidence.
- Authorization is enforced in the application boundary for every read, write, search, file access, background job, and answer-generation operation. A background job carries the owning user and note identity and must re-check that the target is still valid before writing.
- Administrators are operational actors, not content readers. They can manage account state, see non-sensitive service status, and see redacted metrics, but cannot access private note content or any API Key.
- Disabling an account prevents normal authenticated use. Re-enabling does not reveal or alter the account's private data.

### Note and OCR lifecycle

- A text entry can be saved directly as a formal note.
- An image upload first creates a draft with the original image and OCR result or OCR failure state. OCR result is editable 待校对内容 and is not a formal note.
- Only an explicit user save after review promotes the draft to a formal note. The formal note stores the final user-approved正文, the original image when present, and the latest OCR 原文. Full version history is not required in the first release.
- Re-running OCR creates a new provisional result associated with the draft or note-editing flow. It never automatically replaces confirmed正文. The user decides whether to copy or edit the new result before saving.
- OCR adapters may return text-block coordinates. Coordinates are optional; lack of coordinates must not make otherwise valid OCR text unusable.
- OCR failure preserves the original image and allows manual entry. The UI and API expose a safe service-error category and recovery direction.
- Formal-note deletion removes the note's image, OCR content, semantic chunks, and retrieval indexes together. There is no recycle bin in the first release.

### Formal-note searchability and indexing

- Only the final正文 of formal notes is eligible for keyword retrieval, semantic retrieval, evidence extraction, and intelligent question answering. Drafts and 待校对内容 are excluded.
- Saving a formal note makes the latest正文 available to keyword retrieval immediately. Semantic indexing is asynchronous and is represented by a visible status.
- A save or edit invalidates the previous semantic representation for that note before a new representation is accepted. While the new index is pending or failed, the system must not use a stale previous-version index.
- The Worker chunks formal正文 into evidence片段 and submits only those片段 to the Embedding adapter. Each stored chunk preserves note ownership, note title association, and enough source position/context to display a stable evidence片段.
- A successful Embedding result must report its actual vector dimension. A dimension mismatch fails the indexing job and writes no incompatible vector.
- Index failures do not roll back note saving and do not disable keyword retrieval. The product exposes pending, ready, failed, and invalid/unavailable states sufficiently for the user to understand whether semantic results are complete and to retry a failed job.
- Deleting or replacing an Embedding configuration does not delete notes or existing indexes automatically. A model or dimension change marks semantic indexes invalid and requires rebuilding before they can be used with the new configuration.

### Retrieval and answer contract

- The primary user interaction is a 笔记检索会话 with conversational follow-up. Session messages are not notes and are not automatically persisted as formal knowledge.
- Each question is evaluated only against the current user's formal notes and active 分类/标签 filters. When a question is submitted, keyword and semantic retrieval are both attempted when their capabilities are available.
- Keyword and semantic candidates are normalized and fused using the initial 50%/50% weighting. The implementation must retain the source contribution needed to label each result as keyword matching, semantic matching, or mixed matching. Raw similarity scores are not shown to ordinary users.
- If one retrieval capability is unavailable, the available capability may produce a degraded result. The response must mark the degraded state and must not imply that both retrieval modes were used.
- 分类 selection supports one category or all categories. Multiple 标签 selections require all selected tags. 分类 and 标签 conditions combine with AND. Filters may be used without a keyword and apply consistently to note listing, keyword retrieval, semantic retrieval, and conversational question answering.
- Normal note listing sorts by updated time descending and then title ascending as a stable tie-breaker. A query sorts by fused relevance; updated time must not override relevance. The first release does not expose complex ranking controls.
- Search results include note title, 分类, 标签, evidence片段, and matching-source explanation. A user can open a result to view the full formal note.
- The answer-generation input contains the user question, allowed session context, and retrieved evidence片段 only. The LLM adapter returns answer text through a unified result model; it may not add Web Search or other external資料.
- A response that has enough evidence shows the supporting note titles and evidence片段. A response with insufficient evidence explicitly states that the current notes are insufficient and does not call the LLM.
- A failed LLM request returns no answer. The service-error feedback identifies OCR, Embedding, or large-model failure as applicable, classifies the cause broadly (for example, not configured, authentication, quota, timeout, invalid parameters, or incompatible response), and gives a repair direction without returning provider raw errors.

### AI service abstraction and configuration

- OCR, Embedding, and large-model integrations are service adapters behind unified internal capability contracts. Business logic receives a common success/failure result model and does not parse provider-specific responses.
- OCR input is an image explicitly uploaded by the user. OCR success returns editable text and optional positions.
- Embedding input is a formal-note evidence片段. Embedding success returns a vector and actual dimension. A mismatch with the active configuration is a failure and must not write an index.
- Large-model input is the question, permitted conversation context, and retrieved evidence. The adapter must not perform hidden external retrieval.
- The application supports preset adapters and user-supplied compatible endpoints. No supplier, model, default model, or fixed OCR protocol is mandatory. LLM and Embedding may support OpenAI-compatible custom endpoints; OCR requires an adapter appropriate to its service type.
- OCR configuration includes service type, endpoint, API Key, and adapter-required model name. Embedding configuration includes service type, endpoint, API Key, model name, and vector dimension. Large-model configuration includes service type, endpoint, API Key, and model name.
- Each user has at most one current configuration for each of the three capability types in the first release. Configurations are independently editable and deletable.
- Connection testing performs a minimal real request and validates authentication, HTTP outcome, response structure, and capability-specific model or dimension requirements. A failed test may be saved with an unavailable status.
- Requests have finite timeouts. Only connection failures, network timeouts, and explicitly retryable failures receive a limited number of retries. Authentication, quota, invalid-parameter, and incompatible-response failures are not retried.
- Production demonstration mode calls configured real services. No configured API Key means the corresponding AI capability is unavailable; the system must not fabricate OCR, vectors, or answers. Offline testing mode is deterministic and clearly separated from formal demonstration.
- External calls follow data minimization: OCR receives only the uploaded image for the current operation, Embedding receives only formal正文 chunks, and the LLM receives only the question and retrieved evidence needed for the current answer.

### API Key protection and migration

- API Keys are encrypted at rest and stored separately per user and capability. They are never put in frontend local storage, source code, ordinary exports, logs, or audit events.
- The ordinary interface displays only a masked value and permits replacement or deletion, never retrieval of the plaintext value.
- Desktop/local execution obtains the configuration protection key from the operating-system secure store. Headless service or container execution obtains it from an environment variable or external Secret. A plaintext configuration file is not a fallback.
- If the protection key is lost, configuration is corrupted, or decryption fails, the affected configuration is marked unavailable and the user must enter a new API Key. Notes and keyword retrieval remain available. Administrators cannot bypass decryption or restore plaintext secrets.
- Application backup and migration contain no recoverable API Keys. After restoring to a new local deployment, the user re-enters their own keys.
- Deleting a configuration immediately deletes its encrypted secret and is irreversible. It does not delete notes or their existing indexes; the affected AI capability stays unavailable until reconfigured.

### Administration, observability, and audit

- The administrator view exposes only non-sensitive account information, account state, AI capability status, last test time, broad error category, redacted request counts, redacted success/failure counts, latency, and semantic-index queue information.
- The administrator view never exposes passwords, API Keys, sensitive endpoint parameters, full provider requests/responses, complete notes, original images, OCR originals, drafts, full session messages, or answer evidence.
- Audit events cover login, account-state changes, configuration changes, service tests, index retries, and administrator operations. Each event records actor, time, action, object identifier, and outcome, with only safe metadata.
- Logs, metrics, error responses, and audit events must exclude passwords, API Keys, complete private notes, complete question-answer content, and provider raw errors. Diagnostic messages are redacted and actionable.

### Deployment and data handling

- The standard demonstration path prepares non-secret configuration, starts the Compose services, opens the local Web address, registers or logs in, and configures needed AI capabilities through the wizard.
- PostgreSQL data and uploaded images use externally mountable persistent storage. Recreating or deleting containers must not delete the mounted application data.
- The example environment configuration documents ports, database address, storage location, and configuration-protection-key delivery without containing real secrets. Actual secret-bearing environment files are not committed.
- The application must support automatic migration on a new environment and must fail clearly when PostgreSQL or pgvector is unavailable rather than silently falling back to an incompatible store.

### Test data and quality gates

- The project golden test set contains six text notes, six printed Chinese/English images with human-corrected reference text, twenty questions, and five follow-up-question groups. It is fixed, desensitized, versioned, and reproducible.
- Functional and authorization tests use deterministic offline OCR, Embedding, and large-model services. The test doubles must make success, timeout, authentication failure, quota failure, malformed response, dimension mismatch, and index failure reproducible.
- Real services are used for OCR, semantic retrieval, and RAG quality evaluation and their actual results are recorded separately from network instability. The evaluation model is independent, test-only, and never part of the user configuration wizard or production answer path.
- OCR quality is measured with CER: overall target at most 10%, and each image at most 20%.
- Retrieval quality records Recall@3, Precision@3, and MRR. Recall@3 and Precision@3 targets are at least 80%. Unsupported questions are tracked separately for erroneous hits.
- RAGAS records Faithfulness, Answer Relevancy, Context Recall, and Context Precision. The average target is at least 0.80. Unsupported questions must be explicitly refused 100% of the time and must not invoke Web Search or unsupported model knowledge.
- Evaluation reports record test-set version, dataset provenance, service model and version, evaluation model and version, prompts, run time, metrics, and error categories. Reports contain no API Keys, complete private notes, or provider raw errors.
- Functional and authorization tests must pass 100%, and three consecutive runs must produce the same result. Local CRUD and keyword retrieval should normally complete within two seconds; external service latency is reported separately.
- External supplementary Benchmarks are not part of the product note corpus. OmniDocBench v1.0 is the preferred OCR supplement, MIRACL Chinese/English subsets are the preferred retrieval supplement, and RAGTruth is a supplementary RAG-faithfulness source. When redistribution rights are not confirmed, download only for local evaluation and record the upstream version/revision, download date, file hash, license page, and redistribution decision.

## Testing Decisions

- The primary test seam is the running application's HTTP/API external-behavior boundary. Tests authenticate as real user roles, call the public application contract, and assert observable responses and state transitions.
- Offline AI behavior is injected through the test runtime configuration behind the application contract. Tests can deterministically select successful, unavailable, timeout, malformed-response, quota, authentication, dimension-mismatch, and stale-index scenarios without contacting a supplier.
- Tests assert user-visible behavior rather than implementation details. They must not depend on database table layout, ORM methods, private functions, exact Worker internals, provider-specific response shapes, or raw similarity scores.
- API-level tests cover registration and login, account state, user isolation, text-note creation, image draft creation, OCR review and re-OCR, formal-note save/edit/delete, category and tag semantics, filter-only listing, keyword retrieval, hybrid retrieval, degraded retrieval, index state and retry, chat sessions and follow-ups, evidence citations, insufficient-evidence refusal, safe AI-service errors, configuration protection behavior, administrator boundaries, audit redaction, and backup/migration secret exclusion.
- The Worker is verified indirectly through the application contract: after a note save or retry request, tests observe index status, search availability, version freshness, and final evidence. A small number of process-level smoke checks may verify that the documented local deployment starts, but they are not a second product seam.
- Browser tests are limited to the core demonstration smoke path: register/login, create a text note, upload an image, review OCR, save, search, and ask a cited question. Detailed acceptance remains at the API boundary so failures remain diagnosable and deterministic.
- There is no existing test prior art in the repository. The API-level contract suite becomes the first testing foundation, with shared fixtures for users, notes, deterministic AI outcomes, and the golden test set.
- Effect evaluation is separate from functional acceptance. Real-service CER, retrieval metrics, and RAGAS results are reports, not a substitute for 100% functional and authorization tests.

## Out of Scope

- Writing, editing, typesetting, or defending a graduation thesis.
- Handwritten OCR; the first OCR scope is printed Chinese and English images.
- Automatic Web Search, external資料补充, or mixing external content into note retrieval or answers.
- Public Internet production deployment, commercial operations, multi-region operation, HTTPS guarantees, reverse-proxy setup, high availability, and production-grade high concurrency.
- A native desktop client.
- Full note version history, a recycle bin, multiple current configurations of the same AI capability, or ordinary-user complex ranking controls.
- Administrator access to private note content, API Keys, complete prompts/responses, or a privileged content-export path.
- Treating offline deterministic AI results as formal demonstration quality.
- Bundling or redistributing external Benchmark data whose license or upstream rights have not been confirmed.

## Further Notes

- The initial destination is a local, demonstrable, reproducible system-development delivery by 2027-02-28. This specification is derived from the completed Wayfinder decision issues #1–#14 and the root domain context.
- The initial 50%/50% hybrid ranking is a baseline, not an immutable quality claim. After implementation, tuning may use the golden-set Recall@3, Precision@3, MRR, and actual user experience, with before/after results recorded. Tuning must not change user isolation, formal-note-only retrieval, evidence citation, or no-external-material rules.
- “服务错误反馈” should remain specific enough to guide repair but broad enough to avoid exposing supplier internals. The UI may show a safe category and next action while retaining fuller diagnostics only in redacted operational records.
- The real-service demonstration requires user-supplied configuration. A local run without keys is still a valid basic-notes and keyword-retrieval demonstration, but it is not an AI-effect demonstration.
