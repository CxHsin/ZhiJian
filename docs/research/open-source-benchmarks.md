# 开源测试 Benchmark 核验结果

研究日期：2026-09-01  
适用项目：基于 OCR 与语义检索的笔记管理系统

## 结论摘要

本次只保留少量与项目目标较匹配、且能从原始仓库、官方数据卡或数据集官方网站核验到关键信息的候选：

1. **OCR 首选补充：OmniDocBench v1.0**。同时覆盖简体中文、英文和中英混排的文档页面，有文本识别标注和官方评测代码，最接近本项目的“纸面/文档笔记 OCR”场景。但官方声明数据仅供研究、非商业使用，没有看到足以确认可将完整数据重新打包进本仓库的独立再分发许可，因此建议外部下载评测，不直接纳入仓库。
2. **英文 OCR 补充：FUNSD 原始数据集**。包含真实扫描表单、OCR 文字和位置标注，适合验证英文印刷体扫描文本；官方条款限定为非商业研究/教育用途，并要求使用者自行处理原始图片的版权与许可问题，因此不建议随项目再分发。
3. **中文 OCR 结构补充：XFUND v1.0 的中文子集**。有中文表单图像、词级 OCR 信息、布局和实体关系标注；但它是表单理解而不是普通笔记 OCR，且项目内容标注为 CC BY-NC-SA 4.0，适合外部研究对比，不应在未确认项目发布场景和上游图片权利前直接打包。
4. **语义检索首选补充：MIRACL v1.0 的中文/英文子集**。提供中文和英文语料、查询及 qrels，能够直接计算 Recall@k、Precision@k、MRR、nDCG 等排序指标；官方 Hugging Face 数据卡标注 Apache-2.0，但语料来自 Wikipedia，使用和再分发仍应保留上游归属并单独核验内容权利。
5. **RAG 忠实度补充：RAGTruth**。提供英文 RAG 场景的 QA、摘要和 Data-to-text 响应，含人工标注的词级幻觉片段，适合补充 Faithfulness/unsupported-claim 测试；仓库代码标注 MIT，但在已核验材料中没有看到单独、清晰的语料再分发条款，不能仅凭仓库 MIT 许可确认数据可随本项目再分发。

**保守结论：**开源 Benchmark 只能作为外部补充测试，不能代替本项目的黄金测试集。黄金测试集仍应由项目基于许可明确的公开文本生成，并保留人工标准文本、问题、证据和版本。任何候选只要数据许可、上游内容权利或再分发范围无法确认，就只允许“下载到本地后运行评测”，不建议把图片、语料或标注提交到本仓库。

## 候选总表

| 候选 | 任务与语言匹配度 | 原始发布方/一手来源 | 许可证与再分发判断 | 版本与下载固定方式 | 与黄金测试集的关系 |
|---|---|---|---|---|---|
| OmniDocBench v1.0 | **高**：文档页面文本 OCR；含 simplified Chinese、English、English-Chinese mixed；也含表格、公式、版面和少量手写页面 | OpenDataLab；[v1.0 官方仓库 README](https://github.com/opendatalab/OmniDocBench/tree/v1_0)、[官方论文](https://arxiv.org/abs/2412.07626) | 官方版权声明为研究用途、非商业使用；没有确认完整数据的独立开放再分发许可。**不建议直接纳入仓库** | 评测代码固定到官方 `v1_0` 分支；该分支当前提交为 [`337cc26965893db3ef53ddc119a6d6bb5bde096f`](https://github.com/opendatalab/OmniDocBench/commit/337cc26965893db3ef53ddc119a6d6bb5bde096f)。数据从[官方 Hugging Face 页面](https://huggingface.co/datasets/opendatalab/OmniDocBench)或[OpenDataLab 页面](https://opendatalab.com/OpenDataLab/OmniDocBench)下载，并记录实际 revision、下载日期和 SHA-256 | 用于外部 OCR 对照和 CER/编辑距离测试；不替代项目自有短小笔记样例。应按语言和 `note`/文档属性筛选，避免把手写体混入首版印刷体指标 |
| FUNSD 原始数据集 | **中高**：英文真实扫描表单，含 OCR 文字和边界框；场景偏表单，不是普通笔记 | EPFL-LTS5/Guillaume Jaume；[官方主页](https://guillaumejaume.github.io/FUNSD/)、[官方描述](https://guillaumejaume.github.io/FUNSD/description)、[官方许可条款](https://guillaumejaume.github.io/FUNSD/work) | 官方条款限定非商业、研究和教育用途；图片版权/清权由使用者负责，未授予可无条件再分发的通用许可。**不建议直接纳入仓库** | 官方下载链接为 [`dataset.zip`](https://guillaumejaume.github.io/FUNSD/dataset.zip)。原始页面未提供稳定语义版本号；固定下载 URL、下载日期、文件 SHA-256 和页面条款快照 | 作为英文印刷体扫描 OCR 的外部 sanity check；不能代表本项目中文/英文笔记照片，也不能代替人工校对的黄金图片 |
| XFUND v1.0 中文子集 | **中**：中文表单图像、词级 OCR/布局/实体关系；不是普通段落笔记 | Microsoft/文档分析研究社区；[官方仓库 README](https://github.com/doc-analysis/XFUND)、[v1.0 Release](https://github.com/doc-analysis/XFUND/releases/tag/v1.0)、[官方论文页面](https://aclanthology.org/2022.findings-acl.253) | README 将项目内容标为 CC BY-NC-SA 4.0；代码仓库与数据/原始图片的权利边界仍需分开看。该许可包含非商业和相同方式共享条件。**只建议外部研究使用，不直接打包** | 使用官方 [`v1.0` release](https://github.com/doc-analysis/XFUND/releases/tag/v1.0) 中的中文 `zh.train/val/test` 文件；保存 release、文件名、下载日期和 SHA-256 | 补充中文表单 OCR 和版面结构能力；不得把表单实体抽取分数当作笔记全文 CER，也不替代中英混合笔记黄金集 |
| MIRACL v1.0 中文/英文 | **高（检索）**：中文和英文 Wikipedia passage、native-speaker queries、relevance qrels；支持排序评测 | MIRACL 项目；[官方仓库](https://github.com/project-miracl/miracl)、[topics/qrels 数据卡](https://huggingface.co/datasets/miracl/miracl)、[corpus 数据卡](https://huggingface.co/datasets/miracl/miracl-corpus)、[官方论文](https://direct.mit.edu/tacl/article/doi/10.1162/tacl_a_00595/117438) | 两个官方 Hugging Face 数据卡均标注 Apache-2.0；语料由 Wikipedia dump 制备，需保留 MIRACL 和上游 Wikipedia 归属并核验实际发布用途。**可以作为外部补充；是否随仓库再分发需保留上游审查记录** | 官方数据卡以 `miracl-v1.0-{lang}` 命名，使用 Hugging Face 数据集页面/`datasets` 下载；固定 `v1.0` 子集、HF revision、文件清单和 SHA-256。项目仓库 license 为 Apache-2.0，但不能用代码许可替代内容许可 | 用于验证中英文语义检索排序、Recall@3/Precision@3/MRR/nDCG；语料规模和主题与个人笔记不同，不能替代项目黄金问题和“只在用户正式笔记中回答”的约束 |
| RAGTruth | **中高（RAG 忠实度）**：英文 RAG QA、摘要和 Data-to-text；近 18,000 个生成响应，人工标注幻觉片段 | RAGTruth 作者团队的 [ParticleMedia 官方仓库 README](https://github.com/ParticleMedia/RAGTruth)、[官方论文/预印本](https://arxiv.org/abs/2401.00396) | 仓库元数据为 MIT，但已核验 README 主要说明数据结构和研究用途，没有清晰的独立语料再分发许可。**不能据此确认可直接纳入仓库** | README 提供 `response.jsonl`、`source_info.jsonl` 结构；未确认稳定 release tag。固定具体 Git commit、文件 SHA-256 和 README/论文版本 | 用于补充 Faithfulness、unsupported claim、错误拒答等 RAG 安全评测；不能替代项目自有“笔记中无依据时必须拒答”问题 |

## 逐项核验

### 1. OmniDocBench v1.0：OCR 首选补充

官方 v1.0 README 说明数据包含 981 个 PDF 页面、9 类文档、3 种语言，提供文本识别、版面、表格、公式和阅读顺序标注，并提供文本 OCR 的评测流程。语言属性明确包含 `simplified_chinese`、`en` 和 `en_ch_mixed`；页面来源属性还区分 `note`、书籍、报纸、试卷和研究报告等类型。这使它比场景文字数据更接近本项目的图片笔记 OCR，但它覆盖的文档版式明显比本项目首版更复杂。

官方版权声明写明 PDF 来自公开网络和社区贡献，不能分发的内容已移除，但数据“仅用于研究目的，不用于商业用途”。这不是一个足以确认可自由再分发完整数据包的许可声明，因此本项目只能把它作为下载后外部评测来源。来源：[v1.0 README 的数据说明与评测说明](https://github.com/opendatalab/OmniDocBench/tree/v1_0)、[版权声明](https://github.com/opendatalab/OmniDocBench/blob/v1_0/README.md#copyright-statement)、[官方数据页面](https://huggingface.co/datasets/opendatalab/OmniDocBench)。

固定建议：评测代码固定到 `v1_0` 分支提交 SHA；数据下载时同时记录 HF/OpenDataLab 的 revision、压缩包或文件 SHA-256、下载日期和筛选条件。不要只记录“OmniDocBench”名称，因为官方页面会继续更新数据版本。

### 2. FUNSD：英文印刷体扫描 OCR 补充

官方主页将 FUNSD 定义为用于文本检测、OCR、空间布局分析和表单理解的数据集；官方许可页面进一步说明数据包含真实扫描表单，使用限于非商业研究和教育用途，原始图像属于 RVL-CDIP 相关内容，使用者自行负责额外版权、许可、同意或授权。这个条款比 GitHub 镜像仓库中的 MIT 文件更重要：仓库代码许可不能推导出原始图片可自由再分发。

它有 199 张图像、明确的训练/测试划分和词级 OCR 标签，适合英文印刷体识别回归，但由于是低质量扫描表单，不能直接推断对手机拍摄笔记的性能。来源：[官方描述](https://guillaumejaume.github.io/FUNSD/description)、[官方许可条款](https://guillaumejaume.github.io/FUNSD/work)、[官方数据下载页](https://guillaumejaume.github.io/FUNSD/download)。

### 3. XFUND v1.0 中文子集：中文结构化 OCR 补充

官方 README 说明 XFUND 是 7 语言表单理解 Benchmark，其中包含中文，但不包含英文；数据带有词、边界框、实体类别和关系标注。中文子集可以帮助检查中文印刷体表单 OCR 和版面解析，但任务重点是 key-value/form understanding，不是笔记正文转写。官方 release 明确提供 v1.0 的语言分片。

README 将项目内容标为 CC BY-NC-SA 4.0。由于数据图像和标注可能涉及不同的上游权利，不能只看到 CC BY-NC-SA 就把所有文件无条件纳入本项目；若未来要在仓库中分发，必须重新核对 release 中每类文件和项目整体发布用途。来源：[官方 README](https://github.com/doc-analysis/XFUND/blob/master/README.md)、[v1.0 release](https://github.com/doc-analysis/XFUND/releases/tag/v1.0)、[论文页面](https://aclanthology.org/2022.findings-acl.253)。

### 4. MIRACL v1.0：中文/英文语义检索补充

官方数据卡说明 MIRACL 提供 16 个已发布语言的语料、topics 和 qrels；其中包含中文 `zh` 和英文 `en`。语料由 Wikipedia dump 清洗为段落检索单元，topics 由各语言母语者生成并标注相关性，qrels 使用标准 TREC 格式。官方 BEIR/MTEB 风格的排序指标并不是 MIRACL 本身的唯一要求，但这些 qrels 可以直接用于本项目已经确定的 Recall@3、Precision@3、MRR 和 nDCG 记录。

topics/qrels 卡和 corpus 卡均显示 Apache-2.0；同时，数据卡明确说明 corpus 来源于 Wikipedia。因此建议把 Apache-2.0 视为 MIRACL 发布内容的许可线索，而不是自动覆盖 Wikipedia 上游内容的万能许可。若仅在本地下载评测，风险较低；若将其随项目重新分发，需同时保留许可、归属和上游来源说明。来源：[topics/qrels 数据卡](https://huggingface.co/datasets/miracl/miracl)、[corpus 数据卡](https://huggingface.co/datasets/miracl/miracl-corpus)、[官方仓库](https://github.com/project-miracl/miracl)。

### 5. RAGTruth：英文 RAG 忠实度补充

官方 README 说明 RAGTruth 含近 18,000 个由多种语言模型生成的 RAG 响应，并对案例和词级幻觉片段进行人工标注。数据包括 `source_info.jsonl` 和 `response.jsonl`，任务类型包括 QA、摘要和 Data-to-text，字段保留了上下文、响应以及幻觉区间。这使它适合用于验证“回答是否引入证据中没有的内容”，与本项目的 Faithfulness 和拒答要求相关。

但仓库元数据中的 MIT 许可不能自动等同于数据文件许可；在本次核验的官方 README 和仓库信息中，没有找到足以确认完整语料可随本项目再分发的独立条款。因此只建议固定 commit 后本地下载、运行外部补充评测，并在报告中引用原始论文，不把语料复制进仓库。来源：[官方 README](https://github.com/ParticleMedia/RAGTruth)、[官方论文/预印本](https://arxiv.org/abs/2401.00396)。

## 明确不建议作为本项目主测试集的候选

### ICDAR MLT 2019 / ReCTS 等场景文字竞赛数据

ICDAR Robust Reading 官方页面把 MLT 2019 定义为自然环境中的多语言场景文字检测、识别和脚本识别，语言包括中文和英文；ReCTS 也属于场景文字竞赛。它们适合街景、招牌和自然拍摄文字，不适合本项目首版的纸面印刷笔记。官方竞赛页面要求注册后从竞赛门户下载，已核验页面没有给出一个可直接确认的通用数据再分发许可证。因此不纳入本项目黄金集，也不建议复制到仓库。来源：[ICDAR RRC MLT 2019 官方页面](https://rrc.cvc.uab.es/?ch=15&com=introduction)、[RRC 官方挑战列表](https://rrc.cvc.uab.es/)。

### OCRBench / OCRBench v2

官方仓库将 OCRBench 描述为包含文本识别、场景文字 VQA、文档 VQA、关键信息抽取和手写数学表达式识别的多模态问答 Benchmark；OCRBench v2 也以视觉定位和推理问答为主。它可以作为多模态能力参考，但不是直接计算“图片转文字”的纯 OCR CER 测试集；本次核验材料也没有确认数据包的独立再分发许可。因此不作为本项目首版 OCR 主候选。来源：[官方仓库 README](https://github.com/Yuliang-Liu/MultimodalOCR)、[OCRBench v2 论文链接](https://arxiv.org/abs/2501.00321)。

### BEIR 整体打包、未逐数据集核验的 RAGBench

BEIR 框架适合计算 nDCG、MAP、Recall、Precision 和 MRR，并提供多个英文检索数据集和固定下载 URL；但其官方 README 明确提醒：框架只是准备和分发若干公开数据集，不保证这些数据的质量、公平性或使用许可，使用者必须自行按每个数据集的许可证确认权利。因此不能把“BEIR Apache-2.0”理解为所有数据集都可再分发。

RAGBench 的官方 Hugging Face 卡标注 CC BY-4.0，并包含 12 个子数据集、约 100k 个 RAG 示例；但它是由多个行业/上游语料组成的组合数据，当前材料不足以为每个子集完成上游许可证兼容性核验。它可作为外部实验候选，不作为本项目仓库内置数据。来源：[BEIR 官方 README](https://github.com/beir-cellar/beir)、[RAGBench 官方数据卡](https://huggingface.co/datasets/rungalileo/ragbench)。

## 建议的使用边界

1. **黄金测试集继续自建。** 从许可证明确的公开文本生成少量中英文笔记，渲染出印刷体图片，同时保存人工标准文本、检索问题、证据片段、多笔记问题和无依据问题。它负责本项目的端到端验收。
2. **Benchmark 只做补充报告。** OCR 报告记录 CER/编辑距离；检索报告记录 Recall@3、Precision@3、MRR、nDCG；RAG 报告记录 Faithfulness、Answer Relevancy、Context Recall、Context Precision，以及无依据问题拒答率。
3. **不把 Benchmark 的公开语料混入正式笔记问答。** Benchmark 只用于离线评测，不能成为用户检索库，也不能改变“回答只使用当前用户正式笔记”的产品契约。
4. **数据不默认提交仓库。** 每个外部数据源至少记录名称、原始发布方、官方 URL、版本或 commit、下载日期、文件 SHA-256、许可证页面和再分发判断。许可证未确认时只保存下载说明和评测报告，不保存数据副本。
5. **许可证结论不是法律意见。** 尤其是包含 Wikipedia、真实扫描表单或网络图片的数据，应在公开发布或商业使用前由项目维护者进一步核验上游权利。

## 来源索引

- [OmniDocBench v1.0 官方仓库](https://github.com/opendatalab/OmniDocBench/tree/v1_0)
- [OmniDocBench 官方 Hugging Face 数据页](https://huggingface.co/datasets/opendatalab/OmniDocBench)
- [OmniDocBench 官方论文](https://arxiv.org/abs/2412.07626)
- [FUNSD 官方主页](https://guillaumejaume.github.io/FUNSD/)
- [FUNSD 官方许可条款](https://guillaumejaume.github.io/FUNSD/work)
- [XFUND 官方仓库与 v1.0 release](https://github.com/doc-analysis/XFUND/releases/tag/v1.0)
- [XFUND 官方论文页面](https://aclanthology.org/2022.findings-acl.253)
- [MIRACL 官方仓库](https://github.com/project-miracl/miracl)
- [MIRACL topics/qrels 数据卡](https://huggingface.co/datasets/miracl/miracl)
- [MIRACL corpus 数据卡](https://huggingface.co/datasets/miracl/miracl-corpus)
- [MIRACL 官方论文](https://direct.mit.edu/tacl/article/doi/10.1162/tacl_a_00595/117438)
- [RAGTruth 官方仓库](https://github.com/ParticleMedia/RAGTruth)
- [RAGTruth 官方论文/预印本](https://arxiv.org/abs/2401.00396)
- [BEIR 官方 README](https://github.com/beir-cellar/beir)
- [RAGBench 官方数据卡](https://huggingface.co/datasets/rungalileo/ragbench)
- [ICDAR RRC MLT 2019 官方页面](https://rrc.cvc.uab.es/?ch=15&com=introduction)
- [OCRBench 官方仓库](https://github.com/Yuliang-Liu/MultimodalOCR)
