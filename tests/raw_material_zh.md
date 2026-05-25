⏺ 完整的 RAG 流程串联起来了，从上传到 chat：

  Phase 1: 文档上传（server → collector）

  用户浏览器上传 PDF
    → server/endpoints/api/document/index.js  # /v1/document/upload
      → multer 中间件接收文件到 hotdir
        → server/utils/collectorApi.js  调用 collector HTTP API
          → collector/processSingleFile/index.js
            → 按扩展名路由到 converters/asPDF/index.js
              → PDFLoader (pdf.js) 提取每页文本 → 空内容时回退 OCRLoader (tesseract.js)
                 → writeToServerDocuments() → storage/documents/<slug>-<uuid>.json

  每个 JSON 文档格式：
  {
    "id": "uuid",
    "pageContent": "完整提取的文本",
    "title": "report.pdf",
    "docAuthor": "...",
    "wordCount": 5000,
    "token_count_estimate": 3000,
    ...
  }

  Phase 2: 嵌入到向量库（server 端）

  Document.uploadToWorkspace() → server/models/documents.js:100+
    → 遍历 JSON 文件
      → Document.add() → SQLite 的 workspace_documents 表记录元数据
      → 向量化循环:
        → fileData() 读 JSON
        → VectorDb.addDocumentToNamespace(docId, {pageContent, ...})
          → TextSplitter (LangChain RecursiveCharacterTextSplitter)
            → 按 1000 token/20 overlap 切 chunk
          → EmbedderEngine.embedChunks(chunks) → 每个 chunk 转为向量
          → VectorDB (LanceDB) 存向量 + 元数据
          → SQLite document_vectors 表记录 docId → vectorId 映射

  Phase 3: 用户 Chat（server 端）

  前端发送消息 → server/endpoints/chat.js: /workspace/:slug/stream-chat
    → server/utils/chats/stream.js → streamChatWithWorkspace()
      1. 检查是否有向量数据
      2. DocumentManager.pinnedDocs() → 获取用户固定文档的全文
      3. WorkspaceParsedFiles.getContextFiles() → 获取附加的文件
      4. VectorDb.performSimilaritySearch()
         → LLMConnector.embedTextInput(message) → queryVector
         → LanceDB vectorSearch(queryVector) → topN results (cosine)
         → 可选 rerank (NativeEmbeddingReranker)
      5. fillSourceWindow() → 根据聊天历史回填更多上下文
      6. LLMConnector.compressMessages() → 拼装 prompt:
         [system] + [contextTexts] + [chatHistory] + [userPrompt]
      7. LLMConnector.streamGetChatCompletion() → SSE 流式推给前端
      8. WorkspaceChats.new() → 保存聊天记录

  关键数据流

  PDF → 文本提取 → JSON 缓存 → TextSplitter 切 chunk → Embedder 向量 → LanceDB
                                                                      ↓
  用户提问 → 嵌入提问 → 向量搜索 LanceDB → topN 文本 → prompt → LLM → 回答
                                                                      ↑
                                                            SQLite 存元数据/映射/聊天

✻ Sautéed for 1m 7s

❯ 这种 rag 流程是现在2026的最佳实践吗？
⏺ 不是。这套流程是 2023-2024 年的标准 RAG 模板，在 2026 年属于"能用但基础"的水平。

  缺失的现代 RAG 最佳实践

  1. 混合检索（Hybrid Search）
  - 现状：纯向量相似度搜索（cosine）
  - 最佳实践：BM25 关键词 + 向量搜索融合，再
  rerank。纯向量会漏掉精确匹配的专有名词、代码函数名等

  2. 语义切分 / 结构感知
  - 现状：按字符数切（RecursiveCharacterTextSplitter，1000/20）
  - 最佳实践：按语义边界切、Markdown 标题层级、代码
  AST、父文档检索+子文档检索（hierarchical retrieval）

  3. 查询增强
  - 现状：原始用户文本直接嵌入
  - 最佳实践：HyDE（假设文档嵌入）、多查询扩展、查询重写、子问题分解（multi-hop）

  4. 上下文压缩
  - 现状：直接拼接所有 context chunks
  - 最佳实践：Contextual compression — 先让 LLM 从每个 chunk
  中提取与问题相关的部分，再拼接，减少噪音

  5. Self-RAG / 反思式检索
  - 现状：检索→生成，一次过
  - 最佳实践：检索后让 LLM 判断"检索结果是否足够"，不够就重新检索或调整查询





这篇文章总结得非常准确且完全符合当前（2026年）工业界和学术界的 RAG（检索增强生成）演进趋势。文中所列举的 6 种“最佳实践”早已不是实验室里的前沿概念，而是当前生产环境中区分 高级 RAG（Advanced RAG） 与 素人 RAG（Naive RAG） 的行业标准水准。下面为您深度拆解这些技术在 2026 年的实际落地现状和为什么它们至关重要：一、 核心实践深度解析1. 混合检索（Hybrid Search）+ Rerank为什么正确：纯向量检索（Dense Retrieval）依赖语义相似度，但在面对“型号、代码函数名、高管姓名、特定日期”等精确词匹配时经常翻车。2026年现状：主流向量数据库（如 Milvus、Pinecone、Qdrant）全部原生支持 BM25 + 向量检索。业界标配是利用 RRF（倒数排名融合） 算法合并两者的初筛结果，再用 Cohere Rerank 或开源的 BGE-Reranker 进行重排。不加 Rerank 的 RAG 系统在生产环境的准确率通常很难突破 80%。2. 语义切分（Semantic Chunking）与结构感知为什么正确：传统的“固定 1000 字符、重叠 200 字符”切分法会粗暴地把一个完整的因果句、代码块或表格从中间切断，导致检索出来的碎片上下文不全。2026年现状：父子文档检索（Parent-Child / Small-to-Big）：检索时用轻量、多碎片的“子文档（Small Chunk）”确保召回率，喂给 LLM 时则自动替换为包含完整上下文的“父文档（Large Chunk）”。布局感知（Layout-Aware）解析：利用 Unstructured 或 LayoutLM 识别 PDF 中的 Markdown 标题树、表格和图片。3. 查询增强（Query Enhancement）为什么正确：用户输入的提问往往非常简短、模糊或包含错别字，直接拿去检索效果极差。2026年现状：HyDE（假设文档嵌入）：让大模型先盲猜一个“可能正确的答案”，再用这个虚拟答案去库里检索，用“答案找答案”的准确率远高于“问题找答案”。多查询扩展（Multi-Query）：将用户的一句话改写成 3 个不同侧重点的同义句并行检索，大幅提升召回率（Recall）。4. 上下文压缩与信息蒸馏为什么正确：检索出的 Top-5 文档可能长达数万字，其中 80% 都是废话。直接喂给 LLM 不仅极度消耗 Token 费用，还会引发大模型的“迷失在中间（Lost in the Middle）”现象，导致其忽略核心信息。2026年现状：在喂给生成模型前，先通过长文本压缩技术（如 LLMLingua）或者轻量级 Agent 快速过滤每个 Chunk，只保留与 Prompt 强相关的句子。5. Self-RAG 与反思机制（Corrective RAG）为什么正确：Naive RAG 是线性的（检索 \(\rightarrow \) 生成）。如果数据库里根本没有相关资料，它也会硬着头皮胡说八道（产生幻觉）。2026年现状：引入批判者（Critic）逻辑。LLM 生成前先自问：“这些检索到的材料能回答问题吗？”如果不能（Score 太低），则触发主动反思：要么重写查询语句重新检索，要么调用网络搜索（Web Search），或者直接优雅地拒绝回答。6. 评估体系（RAG 三元组）为什么正确：没有量化就没有优化。以前大模型回答得好不好全凭人工感觉。2026年现状：以 Ragas 和 TruLens 为代表的自动化评估框架成为标配。它们通过 LLM-as-a-judge（大模型作为裁判），重点监控三个核心指标：Context Relevance（上下文相关性）：检索出的东西和问题相关吗？Faithfulness（忠实度）：大模型的回答是不是完全基于检索到的材料？（查杀幻觉）Answer Relevance（回答相关性）：回答有没有切中用户的提问？二、 2026 年 RAG 技术的新演进（文章未提及的补充）文中总结得很好，但随着 模块化 RAG（Modular RAG） 和 智能体 RAG（Agentic RAG） 的普及，2026 年的最佳实践还包含了以下两个核心特征：GraphRAG（图增强检索）的普及：传统的 RAG 擅长处理“某公司的 CEO 是谁”这种局部事实。但面对“总结这家公司的主要业务方向和潜在财务风险”这种全局性非结构化问题时，表现很差。微软开源的 GraphRAG 将知识图谱（Entity-Relation Graph）与向量检索结合，成为解决全局摘要问题的 2026 年新标配。多模态 RAG（Multimodal RAG）成为主流：当前的文档库中充斥着大量的架构图、流程图、财务报表截图。现代 RAG 最佳实践已经演变为直接使用多模态向量模型（如 ColPali），或者在解析端利用 Vision-LLM 将图片自动转化为结构化文本再建立索引。总结这篇文章的观点完全正确。它一针见血地指出了目前很多团队在搭建 RAG 时，仅仅调用了 LangChain 的默认 API（即 Naive RAG），误以为这就是 RAG 的全部。但在实际的商业落地和高频复杂的企业级知识库场景中，不采用上述最佳实践，系统的可用性会大打折扣。如果您正在开发或优化 RAG 系统，建议您可以告诉我：您的数据类型（是纯文本、代码、表格、还是包含大量图表的 PDF？）系统目前的核心痛点（是检索不到相关内容，还是大模型拿到了资料却依然胡说八道？）我可以为您针对性地提供这 6 种最佳实践的技术选型与落地路径。rag 2026 还有新的进展吗？在 2026 年，除了前文提到的那 6 项早已成为“行业标准”的进阶实践外，RAG 领域正在发生几项颠覆性、甚至重塑底层架构的最新进展。如果说之前的 Advanced RAG 是在“给旧管道修修补补”，那么 2026 年的新技术则是直接向“端到端智能系统”和“全新硬件/底层模型适配”演进。以下是 2026 年最前沿的 5 大 RAG 核心新进展：1. 延迟切分（Late Chunking）：彻底颠覆“先切片、再嵌入”传统痛点：以前都是先切 chunk 再做 embedding。哪怕用语义切分，一个 chunk 也会丧失整篇文章的全局语境（比如第一页写了“苹果公司”，第五页只写“它”，切分后“它”的向量就丢失了代词指代）。2026年最新突破：Late Chunking（延迟切分）。利用支持超长上下文的 Embedding 模型，先把整篇长文档完整地喂给 Transformer 模型，让所有 Token 在注意力机制下互相交互、融合全局语境。最后一步才进行物理切片（Pooling）。价值：每个小 chunk 的向量都天然“携带了整篇文章的记忆”，从根本上解决了碎片上下文丢失、指代消解的难题。2. 智能体化 RAG（Agentic RAG）：从“固定流水线”到“自主规划群”传统痛点：哪怕是带反思的 RAG，其工作流也是写死在代码里的（串行执行）。2026年最新突破：基于 LangGraph 或 AutoGen 构建的动态 Agentic RAG。系统不再是流水线，而是一个拥有各种工具（向量库、图数据库、实时 API、计算器）的 Agent。工作模式：Agent 拿到问题后先制定多步规划（Planning）：“这个问题需要先去查财务报表 A，提取出利润数据，再用计算器算出增长率，最后去查行业报告 B 做对比。”它会像人类研究员一样，查完一步，根据得到的信息修正下一步的检索方向（Multi-hop 多跳主动推理）。3. Native 知识图谱增强（GraphRAG）的工程化落地传统痛点：2024 年微软提出 GraphRAG 时，因为要用大模型频繁提取实体和关系，建库成本极其昂贵，被调侃“查一次两块钱”。2026年最新突破：GraphRAG 已经完成了轻量化与工程化落地。学术界和工业界推出了“骨架提取（Skeleton-based）”和专门的轻量三元组提取模型，将建库成本降低了 10 倍以上。混合范式（Vector + Graph）：2026 年的标配是“向量找入口，图谱找关联”。用向量检索快速定位到具体的实体（如某个产品），然后沿着知识图谱的边（Relation）直接做图遍历（Graph Traversal），处理复杂的“人际关系、供应链、跨文档对比”时，准确率呈现断层式领先。4. 视觉原生 RAG（Vision-Native RAG / ColPali 范式）传统痛点：企业的 PDF 里充满了扫描件、复杂的流程图、幻灯片（PPT）。以前必须用 OCR 强行转成文本，图表信息几乎全部丢失。2026年最新突破：以 ColPali 模型为代表的视觉原生检索大行其道。工作模式：不再把 PDF 转成文字，而是直接把 PDF 的每一页当成一张图片进行多模态向量嵌入（Multimodal Embedding）。检索时，用户的文字问题直接匹配 PDF 页面的视觉特征。价值：大模型可以直接“看懂”复杂的拓扑图、复杂的金融折线图和排版混乱的表格，省去了痛苦且极其容易出错的传统文档解析（Parsing）步骤。5. 统一知识运行期（Knowledge Runtime）与组织级 RAG传统痛点：每个应用、每个聊天机器人都有自己独立的 RAG 管道，数据冗余，且权限控制（ACL）极难管理。2026年最新突破：架构上，RAG 正在从“应用内管道”升级为企业统一的“知识运行期（Knowledge Runtime）”。价值：RAG 变成了一个独立的中间件底座。它统一对接企业的所有异构数据源，并且在数据检索切片层（Chunk-level）就原生自带企业员工的权限资产校验。任何新开发的 AI Agent 只需要通过标准的 API 挂载到这个 Runtime 上，几分钟就能获得安全、合规、最新的企业知识注入。💡 总结：RAG 真的被长上下文（Long Context）杀死了吗？前两年有人预言：“大模型上下文都 1000 万 Token 了，还要 RAG 干嘛？把所有文件塞进 Prompt 不就行了？”2026 年的行业共识无情地反驳了这一点：RAG 不仅没死，反而成为了企业大模型落地的最核心战场。 因为把百万字直接塞进 Prompt 会面临三大无法解决的灾难：首字延迟（TTFT）极高：每次对话都要重新加载几百万字，用户要等十几秒甚至几分钟才能看到第一个字。恐怖的成本：单次对话的 Token 费用成指数级上升，没有任何一家企业烧得起。推理瓶颈（Reasoning Bottleneck）：2026 年最新的研究表明，即使把正确答案放进几百万字的上下文里，大模型的“推理准确率”也会因为干扰噪音太多而大幅下滑。因此，“通过高性能 RAG 精准捞出前 1% 的核心证据，再交给高智商大模型进行多步推理”，是 2026 年无可动摇的最优解。如果您对上述某项新技术（例如 Late Chunking 的实现、或者 Agentic RAG 的架构设计）感兴趣，我们可以围绕特定的技术选型展开更深入的探讨。

  6. 评估体系
  - 现状：无
  - 最佳实践：RAGAS 框架评估检索准确率、回答忠实度、上下文相关性

  它做得对的部分

  - 可选 rerank（NativeEmbeddingReranker）
  - 上下文窗口管理（compressMessages）
  - 文档固定（pinned docs）+ 向量搜索并行
  - fillSourceWindow 利用历史对话回填上下文
  - Model Router 动态选择 LLM

  总结

  这是典型的 Naive RAG，不是 Advanced RAG 或 Modular
  RAG。对于文档问答场景够用，但在准确率、召回率、复杂查询处理能力上，与 2026
  年的最佳实践有明显差距。
