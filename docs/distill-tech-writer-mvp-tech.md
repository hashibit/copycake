# Copycake — 技术方案

配套文档：[distill-tech-writer-mvp.md](./distill-tech-writer-mvp.md)（业务/算法层 MVP）

本文档定义 MVP 的工程实现：技术栈、数据结构、模块分层、业务流、数据流、可观测性。

## 1. 范围与原则

**范围**：实现 MVP 文档中描述的 pipeline（A1-A3 init + B0-B5 per-article），交付为本地 TUI 应用。

**设计原则**：

| 原则 | 在本项目里的体现 |
|------|----------------|
| SRP（单一职责）| domain 不感知 I/O；service 不感知 TUI；TUI 不直接调 LLM |
| OCP（开闭）| `surface_tells.txt` / `corpus_stats.json` 是数据驱动；mechanical_checks 是 `list[Check]` 可加可减 |
| LSP / DIP | 存储层 / LLM 层走 Protocol，便于测试桩替换；MVP 只实现 filesystem + litellm-backed client |
| ISP | LLM 接口拆 `TextGenerator` / `JSONExtractor`，下游只看到自己需要的方法 |
| 高内聚低耦合 | 5 层架构（domain / infra / services / app / tui），层间单向依赖，仅向下 |
| 不预制速度 | MVP 不引入向量库、不引入 SQLite、不引入 OpenTelemetry，等真实信号出现再加 |

## 2. 技术栈

| 类目 | 选型 | 理由 |
|------|------|------|
| 语言 | Python 3.14 | PEP 649 deferred annotations + 类型系统改进 + 更好的 async 调试 |
| 项目管理 | `uv` | 现代化包管理器，lockfile + workspace 一站式 |
| 数据建模 | `pydantic` v2 | 运行期校验 + JSON 序列化，与 LLM 结构化输出契合 |
| LLM SDK | `litellm` | 多供应商抽象，`acompletion()` 原生 async，`completion_cost()` 内置成本提取；模型 ID 直接传 `claude-opus-4-6`、`claude-sonnet-4-6` 透传到 Anthropic 后端，未来可零改动切换 OpenAI / Gemini |
| TUI 框架 | `textual` | async-first、组件化、reactive、屏幕导航成熟 |
| 异步 I/O | `asyncio` + `aiofiles`（仅大文件）| 标准库优先；小文件同步读即可 |
| 结构化日志 | `structlog` | 上下文绑定 + JSON renderer + dev-friendly console renderer |
| ID 生成 | `ulid-py` 或 `python-ulid` | 时间有序 + 唯一，目录名天然可排序 |
| 类型检查 | `pyright` strict | 比 mypy 快、对 Pydantic v2 推断更好 |
| 代码规范 | `ruff`（lint + format）| 单一工具替代 flake8 + isort + black |
| 测试 | `pytest` + `pytest-asyncio` + `hypothesis` | 异步测试 + property-based 测 ngram/字数边界 |
| 入口 | `typer` | 类型驱动的命令分发；TUI screen 由命令拉起 |

## 3. 数据模型

模型层与存储无关——无论后端是文件系统、SQLite 还是 Postgres，下面这些模型都不变。所有跨实体关系通过**强类型 ID 引用**表达，不依赖文件路径、目录结构、JSON 嵌套位置。

成本统计独立成域，不污染业务实体。

### 3.1 强类型 ID

```python
AuthorID                = NewType("AuthorID",                str)  # ULID
CorpusArticleID         = NewType("CorpusArticleID",         str)
CleaningRuleSetID       = NewType("CleaningRuleSetID",       str)
CoreSampleSelectionID   = NewType("CoreSampleSelectionID",   str)
CorpusStatisticsID      = NewType("CorpusStatisticsID",      str)
ArticleID               = NewType("ArticleID",               str)  # 生成产物
LLMCallID               = NewType("LLMCallID",               str)
CostEntryID             = NewType("CostEntryID",             str)
```

ID 即模型层身份。`slug` 等存在但**只用于展示**，不参与关系建模。

**强类型边界**：`NewType` 仅在静态类型检查（pyright strict）层生效——pyright 会拒绝跨 ID 混用（如把 `ArticleID` 传到 `AuthorID` 字段）。运行时它们都是 `str`，pydantic v2 不做区分；混用是 type error 不是 validation error。MVP 依赖 CI 中的 pyright strict 兜底。

### 3.2 作者聚合

```python
class Author(BaseModel):
    id: AuthorID
    name: str
    slug: str                      # 人类可读标识（URL / 列表显示 / fs 路径组件）；一经创建即 immutable
    created_at: datetime

class CorpusArticle(BaseModel):
    id: CorpusArticleID
    author_id: AuthorID            # 显式关联，不依赖存储位置
    markdown: str
    title: str | None
    source_url: str | None
    published_at: datetime | None
    language: str
    word_count: int                # 清洗后

class RegexReplace(BaseModel):
    pattern: str
    replacement: str

class SectionStrip(BaseModel):
    start_marker: str
    end_marker: str

class CleaningRules(BaseModel):    # 值对象：规则集合本身
    regex_replace: list[RegexReplace]
    string_strip: list[str]
    section_strip: list[SectionStrip]

class CleaningRuleSet(BaseModel):  # 实体：规则的一次具体派生
    id: CleaningRuleSetID
    author_id: AuthorID
    rules: CleaningRules
    derived_from: list[CorpusArticleID]   # 派生时抽样的文章 id
    derived_at: datetime
    model_used: str

class CoreSampleEntry(BaseModel):
    corpus_article_id: CorpusArticleID
    justification: str             # LLM 给的一句话理由

class CoreSampleSelection(BaseModel):
    # author_id 通过 samples[*].corpus_article_id → CorpusArticle.author_id 推导。
    # Trade-off：切到 SQLite 时「按 author 查 selection」需要 JOIN，但该查询是 0..1 命中且低频，
    # MVP 接受此代价以避免 author_id 在 selection + 5 个 entry 间重复声明。
    id: CoreSampleSelectionID
    samples: list[CoreSampleEntry] # len = 5
    selected_at: datetime
    model_used: str

class CorpusStatistics(BaseModel):
    id: CorpusStatisticsID
    author_id: AuthorID
    ngram_overlap_p95: int
    word_count_p5: int
    word_count_p95: int
    loo_hits_raw: list[int]
    computed_at: datetime
```

### 3.3 文章聚合（per-article 生成产物）

```python
class Fact(BaseModel):
    claim: str
    verbatim_quote: str            # provenance metadata，不校验

class TopicCandidate(BaseModel):   # 值对象
    topic: str
    angle: str
    target_audience: str
    facts: list[Fact]
    gaps: list[str]
    rationale: str

class ArticleSpec(BaseModel):      # 值对象：用户从候选里选定的
    topic: str
    angle: str
    target_audience: str
    facts: list[Fact]
    gaps: list[str]
    selected_from_candidate_idx: int

class CheckName(StrEnum):
    NGRAM_OVERLAP      = "ngram_overlap"
    SURFACE_TELLS      = "surface_tells"
    FOOTER_LEAKAGE     = "footer_leakage"
    WORD_COUNT_FLOOR   = "word_count_floor"
    WORD_COUNT_CEILING = "word_count_ceiling"

class CheckFailure(BaseModel):
    check: CheckName
    details: dict[str, Any]

class RewriteStrategy(StrEnum):
    PURE_CODE   = "pure_code"
    LLM_REWRITE = "llm_rewrite"

class RewriteAttempt(BaseModel):
    attempt: int                   # 0 or 1
    failures_before: list[CheckFailure]
    strategy_per_failure: dict[CheckName, RewriteStrategy]
    failures_after: list[CheckFailure]

class MechanicalCheckHistory(BaseModel):
    # 只记录 rewrite 尝试历史；最终 draft 由 Article.draft_markdown 持有（single source of truth）
    attempts: list[RewriteAttempt]

class ArticleStatus(StrEnum):
    OK                  = "ok"
    INPUT_TOO_THIN      = "input_too_thin"
    SPEC_AMBIGUOUS      = "spec_ambiguous"
    MECHANICAL_FAILED   = "mechanical_failed"
    CANCELLED           = "cancelled"

class Article(BaseModel):
    id: ArticleID
    author_id: AuthorID            # 显式关联，不依赖目录路径
    raw_input: str
    status: ArticleStatus
    candidates: list[TopicCandidate]
    chosen_spec: ArticleSpec | None
    core_samples_used: list[CorpusArticleID]
    mech_history: MechanicalCheckHistory | None
    # status == OK            → 成品 draft
    # status == MECHANICAL_FAILED → 最后一次 rewrite 后仍 fail 的版本，供人工检查
    # 其他 status              → None
    draft_markdown: str | None
    draft_word_count: int | None
    created_at: datetime
    finished_at: datetime | None
```

### 3.4 可观测域（独立）

LLM 调用与成本是横切关注，不嵌入业务实体。

```python
class LLMCallStage(StrEnum):
    DERIVE_CLEANING_RULES = "derive_cleaning_rules"
    PICK_CORE_SAMPLES     = "pick_core_samples"
    PROPOSE_TOPICS        = "propose_topics"
    GENERATE_DRAFT        = "generate_draft"
    REWRITE_DRAFT         = "rewrite_draft"

class AttributionKind(StrEnum):
    AUTHOR_INIT          = "author_init"
    ARTICLE_GENERATION   = "article_generation"

class Attribution(BaseModel):
    """谁产生了这次调用 / 这笔成本"""
    kind: AttributionKind
    author_id: AuthorID
    article_id: ArticleID | None = None   # 仅 ARTICLE_GENERATION
    stage: LLMCallStage

class LLMCallMetadata(BaseModel):
    """infra 层一次 LLM 调用返回的元数据（in-flight DTO）。
    LiteLLMClient 在内部完成 float → Decimal 转换（`Decimal(str(litellm.completion_cost(...)))`），
    所有上层模型与服务只见 Decimal。"""
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    cost: Decimal
    started_at: datetime
    finished_at: datetime

class LLMCall(BaseModel):
    """持久化实体 = LLMCallMetadata + Attribution + trace_id + id。"""
    id: LLMCallID
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    started_at: datetime
    finished_at: datetime
    attribution: Attribution
    trace_id: str                  # 关联 structlog context

class CostEntry(BaseModel):
    """单笔成本流水。聚合查询走 CostRepository，不在业务实体里挂 cost_usd 字段。"""
    id: CostEntryID
    amount_usd: Decimal            # 用 Decimal 不用 float
    currency: str = "USD"
    incurred_at: datetime
    llm_call_id: LLMCallID | None  # 可空：未来若有非 LLM 成本（API/fetch/算力）也能记
    attribution: Attribution
```

成本查询统一通过 `CostRepository`：

```python
class CostRepository(Protocol):
    async def record(self, entry: CostEntry) -> None: ...
    async def list_entries(
        self, *,
        author_id: AuthorID | None = None,
        article_id: ArticleID | None = None,
        kind: AttributionKind | None = None,
    ) -> list[CostEntry]: ...
```

聚合（sum）由调用方一行 `sum(e.amount_usd for e in entries)` 完成。TUI 显示"init 总成本 / per-article 成本"都走这两个方法。未来真出现成本看板再加聚合方法，不预制。

### 3.5 实体关系（UML）

```
                       ┌─────────────────┐
                       │     Author      │
                       │  id (PK)        │
                       │  name, slug     │
                       └────────┬────────┘
                                │ 1
            ┌───────────────────┼─────────────────────┬───────────────┐
            │                   │                     │               │
            │ * (composition)   │ 0..1                │ 0..1          │ *
            ▼                   ▼                     ▼               ▼
    ┌──────────────┐    ┌─────────────────┐  ┌────────────────┐  ┌──────────┐
    │CorpusArticle │    │ CleaningRuleSet │  │CoreSampleSelec.│  │ Article  │
    │ id (PK)      │    │  id (PK)        │  │  id (PK)       │  │ id (PK)  │
    │ author_id FK │    │  author_id FK   │  │  samples[5]    │  │author_id │
    │ markdown     │    │  rules          │  │  (author via   │  │ raw_input│
    │ ...          │    │  derived_from[] │  │   sample FK)   │  │candidates│
    └──────┬───────┘    └─────────────────┘  └───────┬────────┘  │ status   │
           │                                         │           │ ...      │
           │ referenced by                           │ refs      └────┬─────┘
           │                                         ▼                │
           │                                  CorpusArticleID         │ 0..1
           │                                                          │
           │                                                          ▼
           │                                                 ┌────────────────┐
           │                                                 │MechCheckHistory│
           │                                                 │  attempts[]    │
           │                                                 │  (历史，不含   │
           │                                                 │   最终 draft)  │
           │                                                 └────────────────┘
           │
           │ (CorpusStatistics 也是 Author 1:1 组合，省略图中以保持清晰)


    可观测域（独立，与业务实体通过 Attribution 弱关联）：

    ┌──────────────┐         ┌──────────────┐
    │   LLMCall    │◄────────│  CostEntry   │
    │  id (PK)     │ 0..1    │  id (PK)     │
    │  attribution │         │  llm_call_id │
    │  ...         │         │  attribution │
    └──────┬───────┘         │  amount_usd  │
           │                 └──────────────┘
           │ embedded
           ▼
    ┌──────────────┐
    │ Attribution  │
    │  author_id   │ ──► 弱引用 Author（无 FK 约束，但通过 ID 关联）
    │  article_id? │ ──► 弱引用 Article
    │  stage       │
    │  kind        │
    └──────────────┘
```

**关系契约**：

| 从 | 到 | 重数 | 类型 |
|----|----|------|------|
| Author | CorpusArticle | 1 → N | composition（删 Author 则删 corpus） |
| Author | CleaningRuleSet | 1 → 0..1 | composition |
| Author | CoreSampleSelection | 1 → 0..1 | composition（author 通过 samples[*] → CorpusArticle 推导，无直接 FK） |
| Author | CorpusStatistics | 1 → 0..1 | composition |
| Author | Article | 1 → N | composition |
| CoreSampleSelection | CorpusArticle | N → 5 | reference（外键，不拥有） |
| Article | CorpusArticle | N → N | reference（`core_samples_used`） |
| Article | MechanicalCheckHistory | 1 → 0..1 | composition |
| LLMCall | Author/Article | N → 1/0..1 | weak reference via Attribution |
| CostEntry | LLMCall | N → 0..1 | weak reference |
| CostEntry | Author/Article | N → 1/0..1 | weak reference via Attribution |

### 3.6 不变量

- ID 全部 ULID，时间有序 + 全局唯一；模型层不约束存储如何使用（FS 用作目录名 / DB 用作 PK 都可）
- `Author.slug` 一经创建即 **immutable**：MVP 不支持改 author 名导致的 slug 重命名；它兼任 fs 路径组件 / URL 标识符 / 物理唯一性约束。重复时由应用层加 `-2` 后缀，唯一性由存储层守护
- Attribution 内的 `author_id` / `article_id` 是**弱引用**：跨聚合，不保证存储层 FK 约束。Cost 记录可在 Article 删除后仍存在（财务审计需要）
- `Decimal` 用于所有金额字段，禁止 float（IEEE 754 累加误差）；float 边界仅出现在 `LiteLLMClient` 内部

## 4. 存储设计

存储是 §3 模型层的持久化适配器，对上以 Repository Protocol 暴露（见 §5.2 `AuthorRepository` / `ArticleRepository` / `CostRepository`）。模型层不感知后端形态——同一组 Pydantic 模型既可由文件系统承载，也可未来切换 SQLite / Postgres。

**MVP 后端选型：本地文件系统**。理由：

- 单用户、单进程；并发与事务诉求弱
- 语料 / 输出本身就是用户想用 git 管的产物，文件系统天然契合
- 零运维依赖，开箱即用

切换到 SQLite / Postgres 时仅替换 `infra/storage.py` 内的 Repository 实现，§3 模型与 services 层不改。具体何时切换由实际信号驱动，不预设触发条件。

### 4.1 文件系统布局（MVP 实现）

全部相对当前工作目录（CWD）。运行 `copycake` 命令所在目录即"项目目录"。

```
./
├── copycake.toml                   # 项目级配置：默认作者、模型、log level
├── authors/
│   └── {author_slug}/
│       ├── profile.json
│       ├── corpus.jsonl            # init 时从用户提供的 corpus_path 拷贝至此；copycake 拥有此副本
│       ├── cleaned_corpus.jsonl    # A1 清洗后
│       ├── cleaning_rules.json     # A1 产物
│       ├── core_samples.json       # A2 产物
│       ├── corpus_stats.json       # A3 产物
│       ├── surface_tells.txt       # 用户可编辑
│       └── cost_entries.jsonl      # 该 author 全部成本流水（AUTHOR_INIT + ARTICLE_GENERATION 汇总）
└── outputs/
    └── {author_slug}/
        ├── index.jsonl
        └── {article_id}/           # ULID
            ├── raw_input.txt
            ├── candidates.json     # topic_proposer 全量输出
            ├── spec.json           # 用户选定的 candidate
            ├── draft.md            # Article.draft_markdown；语义由 status 决定（成品 / 待检）
            ├── mech_history.json
            └── llm_calls.jsonl
```

### 4.2 布局设计原因

- **CWD-scoped**：不在 `~/.config/copycake/` 之类全局位置，方便用户 `git init` 自己的项目目录托管语料 + 输出
- **author/output 分离**：corpus 与 outputs 独立目录树，方便分别 .gitignore（多数用户不会想 commit outputs）
- **JSON over YAML**：与 Pydantic 互转零成本，工具链原生
- **JSONL for streams**：corpus / llm_calls / index 都是只追加日志，JSONL 自然契合

### 4.3 模型 ↔ 文件映射

`infra/storage.py` 内 Repository 实现负责双向转换。模型层 ID（ULID）即文件/目录名，但**模型不假设**——切到 DB 后 ID 仍是 PK，文件名映射只是当前实现细节。

| 模型 | 落盘位置 |
|------|---------|
| `Author` | `authors/{slug}/profile.json` |
| `CorpusArticle` (list) | `authors/{slug}/corpus.jsonl` + `cleaned_corpus.jsonl` |
| `CleaningRuleSet` | `authors/{slug}/cleaning_rules.json` |
| `CoreSampleSelection` | `authors/{slug}/core_samples.json` |
| `CorpusStatistics` | `authors/{slug}/corpus_stats.json` |
| `Article` | `outputs/{slug}/{article_id}/{raw_input,candidates,spec,draft,mech_history}.{...}` |
| `LLMCall` (stream) | `outputs/{slug}/{article_id}/llm_calls.jsonl` + `logs/copycake.log` |
| `CostEntry` (stream) | `authors/{slug}/cost_entries.jsonl`（按 author 单流汇总，AUTHOR_INIT 与 ARTICLE_GENERATION 同源；查询时按 `attribution.article_id` / `kind` 过滤） |
| `Article` 索引 | `outputs/{slug}/index.jsonl` |

`{slug}` 仅是文件系统的人类可读路径；模型关系仍以 `AuthorID` 为准。删 `authors/{slug}/` 与 `outputs/{slug}/` 即等价于删除该 Author 聚合（§3.5 composition 契约）；`CostEntry` 流意图保留以供财务审计（§3.6 弱引用不变量）。

## 5. 分层架构

依赖方向严格自上而下，禁止反向：

```
┌─────────────────────────────────────────────────┐
│  TUI 层  (textual screens, widgets, reactives)   │
└───────────────────────┬─────────────────────────┘
                        │ commands
┌───────────────────────▼─────────────────────────┐
│  Application 层  (use cases / command handlers)  │
└───────────────────────┬─────────────────────────┘
                        │ services
┌───────────────────────▼─────────────────────────┐
│  Service 层  (business orchestration)            │
└───────────────────────┬─────────────────────────┘
                        │ infra protocols
┌───────────────────────▼─────────────────────────┐
│  Infrastructure 层  (LLM client, storage, log)   │
└───────────────────────┬─────────────────────────┘
                        │ depends only on stdlib
┌───────────────────────▼─────────────────────────┐
│  Domain 层  (pydantic models, pure functions)    │
└─────────────────────────────────────────────────┘
```

### 5.1 Domain 层 (`copycake.domain`)

**纯 Python，无 I/O，无 async，可单元测试到极致**。

| 模块 | 职责 |
|------|------|
| `domain/models.py` | 3.x 节定义的 Pydantic 模型 |
| `domain/ngram.py` | `eight_grams(text) -> set[tuple[str, ...]]`、`ngram_overlap_hits(a, b) -> int` |
| `domain/text_utils.py` | `word_count`、`normalize_whitespace`、`tokenize_words` |
| `domain/checks.py` | `mechanical_checks(draft, corpus_grams, surface_tells, stats) -> CheckResult` 纯函数 |
| `domain/loo.py` | `compute_loo_stats(articles) -> CorpusStats` 纯函数 |
| `domain/exceptions.py` | 业务异常：`InputTooThin`、`SpecAmbiguous`、`MechanicalFailed` |

依赖：仅 `pydantic`、stdlib。

### 5.2 Infrastructure 层 (`copycake.infra`)

**异步、有副作用、走 Protocol 暴露给上层**。

```python
# infra/llm.py
# LLMCallMetadata 见 §3.4 — 含 model / tokens / latency / cost(Decimal) / 时间戳
class TextGenerator(Protocol):
    async def generate(
        self, prompt: str, *, model: str, temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> tuple[str, LLMCallMetadata]: ...

class JSONExtractor(Protocol):
    async def extract[T: BaseModel](
        self, prompt: str, *, model: str, schema: type[T],
        temperature: float = 0.0,
    ) -> tuple[T, LLMCallMetadata]: ...

class LiteLLMClient(TextGenerator, JSONExtractor):
    """实现：调 litellm.acompletion()，用 completion_cost() 取 cost。
    cost 在此层完成 float → Decimal 转换（`Decimal(str(...))`），向上仅暴露 Decimal。
    模型 ID 直传（e.g. "claude-opus-4-6"），litellm 路由到对应供应商。"""
```

| 模块 | 职责 |
|------|------|
| `infra/llm.py` | `LiteLLMClient`：`litellm.acompletion` 调用 + 自动重试（指数退避 3 次）+ `completion_cost` 抽 cost |
| `infra/storage.py` | `AuthorRepository` / `ArticleRepository` Protocol + 文件系统实现 |
| `infra/log.py` | `configure_logging()` + structlog 上下文绑定 helper |
| `infra/clock.py` | `now() -> datetime`、`monotonic_ms()` — 可注入便于测试 |
| `infra/ids.py` | `new_article_id() -> str`（ULID） |

依赖：domain + `litellm` + `aiofiles` + `structlog`。

### 5.3 Service 层 (`copycake.services`)

**业务逻辑编排，依赖 infra Protocol（依赖倒置）**。

| 模块 | 职责 | 主要协作 |
|------|------|---------|
| `services/init_author.py` | A1 + 清洗应用 + A2 + A3 + 写 profile | LLM、AuthorRepository |
| `services/topic_proposer.py` | raw_input → `list[TopicCandidate]` | LLM (sonnet) |
| `services/article_generator.py` | spec → draft → mechanical check → rewrite → record | LLM (opus + sonnet)、ArticleRepository |
| `services/corpus_loader.py` | 把 cleaned_corpus 转成 `set[8-gram]`，缓存到内存 | AuthorRepository |
| `services/cost_tracker.py` | 聚合 LLMCall → run-level cost；写入 record + index | — |

**反向通信 Protocol**：service 不感知 TUI，但需要两类反向通道，故拆成两个 Protocol（避免把 observer 与 request/response 糅合到一个接口）。

```python
class ProgressSink(Protocol):
    """单向通知：service → TUI。所有方法 fire-and-forget，TUI 端实现进度条等 UI。"""
    async def on_stage_start(self, stage: LLMCallStage) -> None: ...
    async def on_stage_finish(self, stage: LLMCallStage, *, cost: Decimal) -> None: ...
    async def on_llm_call(self, metadata: LLMCallMetadata) -> None: ...

class UserPrompter(Protocol):
    """请求-响应：service → TUI → user。返回值阻塞 service。"""
    async def ask_candidate_choice(
        self, candidates: list[TopicCandidate],
    ) -> list[TopicCandidate]: ...
```

**关键 service 接口示例**：

```python
class ArticleGenerator:
    def __init__(
        self,
        llm: TextGenerator,
        author_repo: AuthorRepository,
        article_repo: ArticleRepository,
        clock: Clock,
    ): ...

    async def generate(
        self, *, author_id: AuthorID, raw_input: str,
        chosen_candidate: TopicCandidate,
        progress: ProgressSink,
    ) -> Article:
        """generate_draft → mechanical_checks → rewrite_draft (≤2) → persist。
        progress 回调，让 TUI 实时显示阶段；不要直接打印。"""
```

TUI 通过实现 `ProgressSink` 注入进度条 widget；用户选择候选这类需要返回值的交互由 `UserPrompter` 承载。Service 同时持有两者，但调用语义清晰（前者无返回，后者 await 阻塞）。

### 5.4 Application 层 (`copycake.app`)

**use case handler，把 TUI 输入翻译成 service 调用**。

| 模块 | 职责 |
|------|------|
| `app/commands/init_author.py` | `InitAuthorCommand.execute(name, corpus_path, progress) -> Author` |
| `app/commands/generate.py` | `GenerateCommand.execute(author_id, raw_input, progress, prompter) -> list[Article]` + `propose_topics()` |
| `app/wiring.py` | DI 容器：组装 LLM + Repo + Services；TUI 拿到一个 `AppContext` 就够 |

`wiring.py` 用极简手动 DI（不引 `dependency-injector` 这类库——MVP 不值得）。

### 5.5 TUI 层 (`copycake.tui`)

**Textual 应用，screens 之间通过事件传值**。

| 模块 | 职责 |
|------|------|
| `tui/app.py` | `class CopycakeApp(App)`：导航根 |
| `tui/screens/init_author.py` | 多步 wizard：name → corpus → 预览 → 进度 → 完成 |
| `tui/screens/select_author.py` | 列已有 author，回 slug |
| `tui/screens/generate.py` | 多步：素材输入 → 候选展示 → 多选 → 进度 → 输出路径 |
| `tui/widgets/material_input.py` | 多行 TextArea，支持 `@path` 自动展开 |
| `tui/widgets/candidate_list.py` | 显示 N 个 TopicCandidate，多选 checkbox；TUI 端实现 `UserPrompter.ask_candidate_choice` 通过 future 把用户选择回传给 service |
| `tui/widgets/progress_panel.py` | 实现 `ProgressSink`，订阅 service 事件、显示阶段 + 实时 cost |
| `tui/cli.py` | `typer` 入口：`copycake init` / `copycake generate` / `copycake list` |

依赖：app + textual。TUI 永远不直接 import `infra` / `services`，只通过 `app` 调度。

## 6. 业务流

### 6.1 init-author 命令流程

```
[TUI step 1] Author name              ──► slug 派生 + 已存在校验
[TUI step 2] Corpus JSONL path        ──► 文件存在校验 + 计行数 + 抽 1 行 schema 校验
                                          (用户原路径仅在 step 4 拷贝一次；之后不再读)
[TUI step 3] Preview & confirm        ──► "found 47 articles, lang=en,
                                          will spend ~$2 on init. Corpus will be
                                          copied to authors/{slug}/. Continue?"
[TUI step 4] Init progress (live)     ──► 实时阶段：
                                          [✓] derive cleaning rules (sonnet, $0.08)
                                          [✓] apply rules → 47 cleaned articles
                                          [✓] pick core samples (opus, $0.31)
                                          [⠹] compute LOO stats... 23/47
                                          [ ] write profile
[TUI step 5] Done                     ──► 显示 authors/{slug}/ 路径 + 总 cost
```

底层（Service 层）函数签名：

```python
async def init_author(
    *,
    name: str,
    corpus_path: Path,             # 用户提供的外部路径；init 时拷贝进 authors/{slug}/corpus.jsonl
    progress: ProgressSink,
    llm: TextGenerator,
    repo: AuthorRepository,
) -> Author:
    raw = await repo.import_corpus(corpus_path)               # copy → owned by copycake
    rules = await derive_cleaning_rules(raw.sample(5), llm)   # LLM (sonnet)
    cleaned = apply_cleaning_rules(raw, rules)                # pure
    core = await pick_core_samples(cleaned, llm)              # LLM (opus)
    stats = compute_loo_stats(cleaned)                        # pure
    author = build_author(name, ...)
    await repo.persist_init(author, rules, cleaned, core, stats)
    return author
```

`corpus_path` 内容在 `import_corpus` 时一次性拷贝至 `authors/{slug}/corpus.jsonl`；后续 copycake 拥有此副本，用户修改外部原文件不会反映。要追加新文章需重新 init（或未来加 `copycake update-corpus` 命令，MVP 不做）。

### 6.2 generate 命令流程

```
[TUI step 1] Pick author (if >1)               ──► author_slug
[TUI step 2] Material input
             多行 textarea OR @path             ──► raw_input: str (纯文本)
[TUI step 3] Analyze (live progress)
             B0 input_gate (pure)
             topic_proposer (sonnet)            ──► list[TopicCandidate]
[TUI step 4] Show candidates
             每条显示 topic / angle / rationale
             用户多选（1-3 个）                  ──► chosen: list[TopicCandidate]
[TUI step 5] Generate each chosen (sequential)
             每个 candidate 跑：
                B2 generate (opus, T=0.3)
                B3 mechanical_checks
                B4 rewrite ≤ 2 轮
                B5 persist
             progress panel 实时显示当前 stage
[TUI step 6] Done
             显示 outputs/{slug}/{id}/draft.md 路径列表
             显示总 cost
             hard fail 单独标红，但其他成功不阻塞
```

底层 service 编排：

```python
async def generate_articles(
    *,
    author_id: AuthorID,
    raw_input: str,
    progress: ProgressSink,
    prompter: UserPrompter,
    ctx: AppContext,
) -> list[Article]:
    check_input_gate(raw_input)                          # raises InputTooThin

    candidates = await ctx.topic_proposer.propose(raw_input)
    if not candidates:
        raise SpecAmbiguous(reason="no_candidates")

    chosen = await prompter.ask_candidate_choice(candidates)

    records: list[Article] = []
    for cand in chosen:                                  # 顺序：避免 LLM rate limit
        rec = await ctx.article_generator.generate(
            author_id=author_id,
            raw_input=raw_input,
            chosen_candidate=cand,
            progress=progress,
        )
        records.append(rec)
    return records
```

`ask_candidate_choice` 由 TUI 端 `CandidateListScreen` 实现：service await 一个 future，TUI 在 `on_submit` 事件中 set 该 future 的结果。Service 完全不感知 TUI。

`CancelledError` 在用户 ctrl-C 时由 asyncio 沿 await 链传播，无需 TaskGroup——当前 article 触发 §9 的 cancelled 持久化路径，已完成的 article 保留。

## 7. 数据流

### 7.1 init 数据流

```
corpus.jsonl ──► [load_raw_corpus] ──► list[CorpusArticle]
                                          │
              ┌───────────────────────────┤
              │                           │
              ▼                           ▼
      [sample 5 random]             [apply_cleaning_rules]
              │                           │
              ▼                           ▼
        (sonnet) ──► CleaningRules    cleaned_corpus.jsonl
                            │               │
                            └──► saved      │
                                            ▼
                                     [compute_loo_stats] ──► corpus_stats.json
                                            │
                                            ▼
                                     [title + 200词]
                                            │
                                            ▼
                                       (opus) ──► CoreSamples ──► core_samples.json
                                                       │
                                                       ▼
                                                  [build_author]
                                                       │
                                                       ▼
                                                  profile.json (Author)
```

### 7.2 per-article 数据流

```
raw_input: str
   │
   ▼
[input_gate (pure)] ──fail──► InputTooThin
   │ pass
   ▼
[topic_proposer (sonnet)]   ◄── core_samples (作为风格上下文摘要)
   │
   ▼
list[TopicCandidate] ──► candidates.json
   │
   ▼
[user choice via TUI]
   │
   ▼
TopicCandidate (chosen)
   │
   ▼
[build_prompt] ◄── core_samples_text (5 篇完整原文)
   │            ◄── corpus_stats (字数下/上限作为 prompt 提示)
   ▼
(opus, T=0.3) ──► draft: str
   │
   ▼
[mechanical_checks (pure)] ◄── corpus_8grams (内存缓存) ◄── cleaned_corpus.jsonl
   │                       ◄── surface_tells
   │                       ◄── corpus_stats
   │
   ├── pass ──► finalize
   │
   └── fail ──► [mechanical_rewrite (sonnet 或 pure code)]
                  │
                  └──► re-check (循环最多 2 轮)
                         │
                         ├── pass ──► finalize
                         └── fail ──► MechanicalFailed (持久化 draft_for_inspection)

finalize:
   Article ──► outputs/{slug}/{id}/{raw_input,candidates,spec,draft,mech_history,llm_calls}
                 ──► index.jsonl append
```

### 7.3 数据生命周期

| 数据 | 写入时机 | 读取者 | 失效条件 |
|------|---------|-------|---------|
| `corpus.jsonl` | init step 2 | service 启动 | 用户重 init |
| `cleaned_corpus.jsonl` | init A1 后 | per-article 启动加载 8-gram | 重跑 init |
| `core_samples.json` | init A2 后 | per-article B2 | 重跑 init |
| `corpus_stats.json` | init A3 后 | per-article B3 | 重跑 init |
| `corpus_8grams` 内存集合 | 首次 generate 调用 | mechanical_checks | 进程退出 |
| `outputs/.../*` | per-article 结束 | review_outputs.py | 永久（用户管理） |
| `authors/{slug}/cost_entries.jsonl` | 每次 LLM 调用 | TUI 实时聚合 + 财务审计 | 永久；删 Author 时一并删 |

## 8. 可观测性

### 8.1 日志

`structlog` JSON 渲染（生产）+ Console 渲染（dev mode）。

**强制字段**：

| 字段 | 来源 |
|------|------|
| `timestamp` | ISO 8601 UTC |
| `level` | DEBUG/INFO/WARN/ERROR |
| `event` | 事件名（snake_case） |
| `trace_id` | 一次命令的全局 ID（ULID）|
| `author_slug` | 当前 context |
| `article_id` | per-article context（如适用）|
| `stage` | `derive_cleaning_rules` / `propose_topics` / `generate_draft` 等 |

**关键事件**：

| event | 触发位置 | 关键 payload |
|-------|---------|------------|
| `init.start` | InitAuthorCommand 入口 | name, corpus_path |
| `init.cleaning_rules_derived` | A1 完成 | rules_count, cost_usd |
| `init.corpus_cleaned` | apply 完成 | n_articles, dropped |
| `init.core_samples_picked` | A2 完成 | sample_ids, cost_usd |
| `init.loo_computed` | A3 完成 | p95, p5, p95_wc |
| `init.done` | 全部成功 | total_cost_usd, elapsed_ms |
| `generate.start` | GenerateCommand 入口 | raw_input_chars |
| `generate.input_gate_failed` | B0 fail | reason, effective_chars |
| `generate.topics_proposed` | topic_proposer 完成 | n_candidates, cost_usd |
| `generate.user_chose` | TUI 反馈 | chosen_indices |
| `generate.draft_generated` | B2 完成 | word_count, cost_usd |
| `generate.check_failed` | B3 fail | check_name, hits/excess |
| `generate.rewrite_attempt` | B4 每轮 | attempt, strategy |
| `generate.mechanical_failed` | 2 轮 still fail | failures |
| `generate.persisted` | B5 完成 | article_id, status, cost_usd |
| `llm.call` | infra/llm.py 内每次调用 | stage, model, in_tok, out_tok, cost, latency |

### 8.2 日志去向

```
logs/copycake.log           # JSON Lines，按日 rotate（structlog + RotatingFileHandler）
stderr (dev mode only)     # Console renderer，TUI 模式抑制
outputs/.../llm_calls.jsonl # 与日志冗余写一份，便于 review_outputs.py 离线分析
```

冗余意图：`llm_calls.jsonl` 是产品契约的一部分（事后审计），`logs/copycake.log` 是开发可观测性。两者解耦。

### 8.3 不做（MVP 外）

- **不引 OpenTelemetry**：单进程、无远程服务，OTel collector 是过度工程。等多进程 / 多用户再加。
- **不引 Prometheus**：没有需要时序聚合的指标。`index.jsonl` 是事后批量分析入口。
- **不引 Sentry**：异常通过 structlog ERROR + TUI 弹窗呈现。Sentry 是 ship 后用户量起来再考虑。

## 9. 错误处理与失败模式

| 失败模式 | 检测层 | 处理 |
|---------|-------|------|
| LLM API rate limit / 503 | infra/llm.py | 指数退避 3 次，全 fail → 抛 `LLMUnavailable`，TUI 弹窗"网络问题，已保存进度，可重试" |
| LLM JSON 输出不合 schema | infra/llm.py (Pydantic 校验) | 重试 1 次 with stricter prompt，仍失败 → `LLMSchemaError`，记录 raw output |
| corpus.jsonl 格式错 | service/init_author 加载阶段 | `InvalidCorpusFormat`，TUI 显示首行错样本 |
| input_too_thin | domain check | 业务异常，TUI 提示用户补素材 |
| spec_ambiguous (no_candidates) | service/topic_proposer | 业务异常，TUI 提示用户聚焦 |
| mechanical_failed | service/article_generator | 业务异常，但**持久化 draft_for_inspection**，不让用户白等 |
| 磁盘满 / 权限问题 | infra/storage | `StorageError`，TUI 弹窗 |
| TUI 中途 ctrl-C | asyncio CancelledError | 关闭中的 generate：当前 article 写入 status=cancelled；已完成的保留 |

**原子性保证**：

- Article 写入用 `write to {id}.tmp/ → fsync → rename to {id}/` 模式
- index.jsonl 追加在所有文件落盘后
- 启动时 `repair_orphans()`：扫 `outputs/{slug}/` 找有目录但不在 index 的 id，补一行 status=`cancelled`

## 10. 项目结构

```
copycake/
├── pyproject.toml
├── uv.lock
├── README.md
├── copycake.toml.example
├── src/copycake/
│   ├── __init__.py
│   ├── domain/
│   │   ├── __init__.py
│   │   ├── models.py
│   │   ├── ngram.py
│   │   ├── text_utils.py
│   │   ├── checks.py
│   │   ├── loo.py
│   │   └── exceptions.py
│   ├── infra/
│   │   ├── __init__.py
│   │   ├── llm.py
│   │   ├── storage.py
│   │   ├── log.py
│   │   ├── clock.py
│   │   └── ids.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── init_author.py
│   │   ├── topic_proposer.py
│   │   ├── article_generator.py
│   │   ├── corpus_loader.py
│   │   └── cost_tracker.py
│   ├── app/
│   │   ├── __init__.py
│   │   ├── wiring.py
│   │   └── commands/
│   │       ├── __init__.py
│   │       ├── init_author.py
│   │       └── generate.py
│   ├── tui/
│   │   ├── __init__.py
│   │   ├── app.py
│   │   ├── cli.py
│   │   ├── screens/
│   │   │   ├── __init__.py
│   │   │   ├── init_author.py
│   │   │   ├── select_author.py
│   │   │   └── generate.py
│   │   └── widgets/
│   │       ├── __init__.py
│   │       ├── material_input.py
│   │       ├── candidate_list.py
│   │       └── progress_panel.py
│   └── prompts/
│       ├── derive_cleaning_rules.md
│       ├── pick_core_samples.md
│       ├── propose_topics.md
│       ├── generate_draft.md
│       └── rewrite_draft.md
└── tests/
    ├── domain/                 # 全部纯函数，pytest 同步
    ├── services/               # 用 fake LLM + 内存 repo，pytest-asyncio
    ├── infra/                  # 真实 LLM 调用打 mark，CI 默认跳过
    └── e2e/                    # 端到端：fake 语料 + recorded LLM responses
```

## 11. 测试策略

| 层 | 测试类型 | 工具 |
|----|---------|------|
| Domain | 单元测试（纯函数）、属性测试 | pytest + hypothesis（重点测 ngram、字数、LOO 数学） |
| Infra | 集成测试用 litellm 的 mock_response / patch；少量真实 API 测试打 `@pytest.mark.live` | pytest-asyncio + respx (httpx mocking) |
| Services | 用 FakeLLM + 内存 repo 跑端到端业务流 | pytest-asyncio |
| App | 同 services（command handler 只是薄包装） | pytest-asyncio |
| TUI | Textual 自带 `Pilot` 做交互快照测试 | textual.pilot |
| E2E | 录制一组 LLM response 走完 init + generate | vcrpy 录制，git LFS 存 fixtures |

**覆盖率目标**：domain 95%+，service 85%+，infra/TUI 60%+（重交互轻覆盖）。

## 12. 实施步骤（建议合并顺序）

1. **scaffold**：pyproject + uv + ruff + pyright + 目录骨架。空 import 跑通。
2. **domain**：models + ngram + checks + loo + text_utils。配 hypothesis 测试，先写测试再实现。
3. **infra storage**：AuthorRepository / ArticleRepository 文件系统实现 + 端到端 IO 测试。
4. **infra llm**：LiteLLMClient 封装，先用 litellm 的 mock_response 跑通；接真实 API 后跑一遍确认 `completion_cost()` 返回值合理。
5. **services init_author**：跑通 A1+A2+A3 完整 init，CLI 临时直跑（不接 TUI）。
6. **services topic_proposer + article_generator**：跑通 B 全流程，CLI 接 stdin 临时跑。
7. **app commands**：包薄一层 DI + 异常映射。
8. **TUI**：最后接 textual screens。先做 init wizard，再做 generate flow。
9. **observability**：structlog 配置 + llm_calls.jsonl 持久化。
10. **e2e + 文档**：录 fixtures、写 README、对照 MVP 文档校验"实施 Checklist"逐条对得上。

每一步独立可 demo，避免大爆炸式集成。

## 附录：与 MVP 文档的映射

| MVP 阶段 | 实现模块 | 模型 |
|---------|---------|------|
| A1 auto_clean | `services/init_author.derive_cleaning_rules` | sonnet-4-6 |
| 清洗应用 | `services/init_author.apply_cleaning_rules` | (pure) |
| A2 pick_core_samples | `services/init_author.pick_core_samples` | opus-4-6 |
| A3 compute corpus_stats | `domain/loo.compute_loo_stats` | (pure) |
| B0 input_gate | `domain/checks.check_input_gate` | (pure) |
| B1 ingest（多候选）| `services/topic_proposer.propose` | sonnet-4-6 |
| B1.5 candidate_gate | `domain/checks.check_candidates` | (pure) |
| B1.6 user_choice | `tui/screens/generate.CandidateListScreen` 实现 `UserPrompter.ask_candidate_choice` | (UI) |
| B2 generate | `services/article_generator.generate_draft` | opus-4-6 |
| B3 mechanical_checks | `domain/checks.mechanical_checks` | (pure) |
| B4 mechanical_rewrite | `services/article_generator.rewrite` | sonnet-4-6 |
| B5 persist | `infra/storage.ArticleRepository.save` | (pure I/O) |

**与 MVP 文档对齐**：MVP 文档现已采用 (C) 编辑决策模式——系统提议多候选，用户在 TUI 选择 1-N 个继续生成。`topic_proposer` 输出 `list[TopicCandidate]`（最多 5），`B1.5` 仅在候选数 = 0 时 hard fail。多候选情况由 TUI 实现 `UserPrompter.ask_candidate_choice` 让用户多选。
