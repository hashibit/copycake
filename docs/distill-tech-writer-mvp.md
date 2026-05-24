# 技术作者风格模仿方案（MVP）

## 目标

从零散素材生成模仿目标作者风格的英文 markdown 文章。

**人工边界**：
- per-article 零人工（每次生成不需要人审、人选、人改）
- ship 后读前 20 篇输出做人工标注，再根据真实失败分布决定是否扩功能

## 系统 I/O 契约

### 输入

**1. 单次生成（每次必填）**

文本 blob，任意组合：文章片段、想法、对话记录、引用的他人原文。建议 200-10000 字。URL 不在 MVP 范围——用户需自行抓取后把文本贴进来。

**2. 静态配置（一次性）**

| 配置 | 内容 |
|------|------|
| 作者语料 | JSONL 文件，50+ 篇 |
| 模型标识 | `MODEL_LEARN = claude-opus-4-6`（风格生成 + 不可逆决策）；`MODEL_WRITE = claude-sonnet-4-6`（结构化抽取 / 受约束改写） |
| 显性套话清单 | `surface_tells.txt`，初始版列 10-20 条常见 AI 套话即可（"in conclusion"、"let's dive in"、"I hope this helps" 等）。**Scope：只拦显性短语，不拦结构性 AI 味**（三段式过渡、总分总收尾、修辞反问、镜像段落等留给 ship 后人工标注阶段） |

### 输出

**成功**：

```json
{
  "status": "ok",
  "article_markdown": "...",
  "metadata": {
    "topic": "...",
    "word_count": 3200,
    "core_samples_used": ["id1", "id2", "id3", "id4", "id5"],
    "rewrite_triggered": false,
    "cost_usd": 0.15
  }
}
```

**机械检查 hard fail**：

```json
{
  "status": "mechanical_check_failed",
  "failures": [{"check": "ngram_overlap", "details": ["..."]}],
  "draft_for_inspection": "..."
}
```

机械检查是布尔判定，不是品味问题。重写仍 fail 一律 hard fail，不发表。`draft_for_inspection` 供事后排查，不作为可发表内容。

**输入侧 hard fail**：

```json
{"status": "input_too_thin", "effective_chars": 312}
```

raw_input 去空白后 < 500 字符。B0 拦截，不调用 LLM。

```json
{"status": "spec_ambiguous", "reason": "no_writeable_candidates", "raw_input_preview": "..."}
```

ingest 没有抽出任何可写候选——raw_input 完全是无立场的平铺描述。B1.5 拦截，反馈给用户：补一句明确的核心立场，或换一段更有判断的素材。

**多候选不 fail**：raw_input 含多个主题时，pipeline 列出最多 5 个候选，由 TUI 让用户选 1-N 个继续生成。系统不替用户单方面挑角度。

### 系统边界（不做的事）

| 不做 | 理由 |
|------|------|
| 多语言（仅英文）| 统计/分词逻辑按英文调；ngram 是 word-level |
| 多作者混合风格 | 一个 pipeline 实例对应一个作者，多作者各部署一份 |
| 自动联网搜集语料 | 作者语料必须用户准备好 JSONL |
| URL fetch / 联网抓取素材 | MVP 不做；raw_input 必须是纯文本，URL 由用户在外部抓取后贴入 |
| Web search 补全事实 | MVP 不做；输入素材不足直接 hard fail |
| 事实正确性保证 | 不验证事实。ingest 强制每个 fact 携带 `verbatim_quote` 作为 provenance metadata（输出可渲染为引用标签），但 pipeline 不校验该 quote 是否真来自 raw_input。draft 仍可能含 LLM 编造的事实，发表前需人工核对。ship 后 `factually_wrong_rate ≥ 3/20` 时把 metadata 升级为 verbatim gate + 加 B2 entailment check |
| 版权 / 抄袭法律责任 | 只做 8-gram 重叠机械检查，不替代法律判断 |
| 真实图片 / 截图生成 | 输出 markdown 里图片用占位符 `[image: description]` |
| 实时性 | 单次生成预计 30-60 秒，不适合交互式场景 |

## 前提

50 篇语料在一个 JSONL，每行：

```json
{"success": true, "data": {"markdown": "...", "metadata": {
  "ogTitle": "...", "ogUrl": "...", "publishedTime": "...", "language": "en"
}}}
```

## 架构

```
[初始化：一次性]
JSONL 语料
  └── A1. auto_clean (sonnet-4-6)──> cleaning_rules.json + cleaned_corpus.jsonl
        └── A2. pick_core_samples (opus-4-6)──> core_samples.json (5 篇 ID)

[每次生成：per-article pipeline]
raw_input (纯文本素材)
  │
  ├─ B0.   input_gate (代码)        → input_too_thin → hard fail
  ├─ B1.   ingest (sonnet-4-6)      → list[TopicCandidate]（最多 5 个）
  ├─ B1.5  candidate_gate (代码)    → 候选数 = 0 → hard fail (spec_ambiguous)
  ├─ B1.6  user_choice (TUI)        → 用户多选 → list[ArticleSpec]
  ├─ B2.   generate (opus-4-6, T=0.3, in-context 5 core samples) → draft（每选中候选各一篇）
  └─ B3.   mechanical_checks (代码)
            │
       ┌────┴─────┐
    全 pass    hard fail
       │          │
     输出   B4. mechanical_rewrite × ≤2 轮
                   │
              ┌────┴────┐
           全 pass   仍 fail
              │         │
            输出     hard fail
```

## Part A：初始化（一次性）

提供一个 `init.py` 脚本，对新作者跑一次产生所有静态产物。

### A1. auto_clean

`claude-sonnet-4-6` 读 5 篇随机文章的前 800 + 后 400 词，输出清洗规则 JSON：

```
Analyze these article excerpts and output cleaning rules to remove site-template
noise (image proxies, footer subscription CTAs, "Discuss on HN" links, navigation
fragments, repeated boilerplate). Output JSON:

{
  "regex_replace": [{"pattern": "...", "replacement": "[image]"}],
  "string_strip":  ["Discuss on Hacker News", "Subscribe to ..."],
  "section_strip": [{"start_marker": "...", "end_marker": "..."}]
}

Be conservative—only target patterns appearing in 3+ excerpts.
```

应用到全量 50 篇，输出 `cleaned_corpus.jsonl`。

### A2. pick_core_samples

`claude-opus-4-6` 读全部 50 篇的 title + 前 200 词，按以下准则挑 5 篇（用 opus 因为这是不可逆决策——core samples 永久固定，错了下游全错）：

```
Select 5 articles that, taken together, maximize coverage of:
- Topic diversity (avoid >2 from same topic cluster)
- Length variance (one short, one long, three medium)
- Structural diversity (with code, without code, list-heavy, prose-heavy)
- The author's most signature opening/closing styles

Output JSON: ["id1", ..., "id5"] with one-line justification each.
```

产物：`core_samples.json`。**永久固定**，不在 per-article pipeline 内动态更新。

语料显著扩充（追加 20+ 篇）时，重跑 `init.py` 重选 core_samples。

### A3 计算 corpus_stats

纯代码，无 LLM。对 cleaned_corpus 跑两类统计，存入 `corpus_stats.json`：

**(1) 8-gram LOO 命中分布**

对每篇文章 A：把 A 切 8-gram，剩下 49 篇的 8-gram 集合求交，记录命中数。50 个命中数取 p95（或 p99，按命中分布形状选）。

意义：作者真实文章之间的 8-gram 命中数有非零噪声底（签名比喻、技术术语短语、自我引用）。B3 `ngram_overlap` 阈值用这个 p95 当上限，不用"非空即 fail"——否则每篇 draft 必撞 corpus 噪声，pipeline 产出率为 0。

**(2) 字数分布**

50 篇 cleaned 后字数取 p5 / p95。B3 `word_count` 检查用这两个值当 floor / ceiling，不用"5 篇 core sample 均值 × 系数"——5 个样本均值方差大，且 core sample 的角色是给 LLM 看风格，不应耦合字数边界。

产物：

```json
{
  "ngram_overlap_p95": 12,
  "word_count_p5": 1400,
  "word_count_p95": 7800
}
```

**初始化总耗时**：5-10 分钟，调用预算 ~$2（A3 纯代码无 LLM 成本）。换新作者就重跑一次。

## Part B：每次生成 pipeline（全自动）

### B0. input_gate（纯代码）

raw_input 是纯文本素材（用户已自行处理过 URL），但仍要拦"输入太薄"的情况——MVP 不补全事实，输入薄 = 没东西可写：

```python
def input_gate(raw_input: str) -> Result | None:
    if len(raw_input.strip()) < 500:
        return Result.input_too_thin(effective_chars=len(raw_input.strip()))
    return None
```

理由：B2 generate 在 in-context 给了 5 篇完整 core samples 的情况下**会**写到字数下限——不管输入素材多薄，LLM 会注水。所以 `word_count_floor` 抓不到"输入太薄"，只抓"LLM 偷懒"。两种失败模式必须分开。

### B1. ingest

**编辑决策模式**：raw_input 可能含多个潜在主题。系统**提议候选**，用户**选择**。系统不替用户单方面挑，也不在多主题时硬拒——TUI 列候选让用户多选（1-N 篇文章），是这个产品的天然交互形态。

`claude-sonnet-4-6`（T=0.0）把素材抽成**候选数组**：

```
You are given raw material that may contain multiple potential articles.
Your job is to enumerate distinct, writeable article candidates so the user
can pick which one(s) to develop. Do NOT pick for the user.

Raw input:
{user_input}

Output JSON:
{
  "candidates": [
    {
      "topic": "<concise topic, 5-10 words>",
      "angle": "<the strongest opinionated stance or non-obvious claim this candidate would defend>",
      "target_audience": "<who would care, inferred from raw_input's vocabulary and reference assumptions>",
      "facts": [
        {"claim": "<a claim supporting this candidate's angle>",
         "verbatim_quote": "<exact substring from raw_input>"}
      ],
      "gaps": ["<what's missing for this specific candidate>"],
      "rationale": "<one sentence: why this is a distinct, writeable candidate>"
    }
  ]
}

Standards (what counts as a candidate):
- A candidate must have a non-trivial angle (opinionated, non-obvious, or
  contrarian preferred over purely descriptive). If raw_input is only flat
  description with no stance anywhere, return candidates = [].
- Candidates must be distinct: no two candidates share the same angle worded
  differently. Distinguish by what the article would actually argue.
- Order candidates by how much of raw_input substantively supports them
  (most-supported first).
- Cap candidates at 5. If more emerge, merge the weakest into adjacent ones
  or drop them.
- Every fact MUST include verbatim_quote (provenance metadata only; pipeline
  does not validate it).
- gaps: what an experienced editor would say is "missing" for this candidate.
  Be specific (not "needs more detail" but "needs a counter-example").

Do NOT invent technical claims. Do NOT output a self-confidence score.
```

**B1.5 candidate gate（纯代码）**：

```python
def candidate_gate(spec) -> Result | None:
    if not spec.candidates:
        return Result.spec_ambiguous(reason="no_writeable_candidates")
    return None
```

只有"零候选"才 hard fail——意味着 raw_input 完全是无立场的平铺描述，连一个值得写的角度都拎不出来。此时反馈给用户："你的素材没有任何明确观点，请补一句你想表达的立场，或换一段更有判断的素材。"

多候选不 fail。TUI 拿到 `list[TopicCandidate]` 后展示给用户多选；用户选定的候选转成 `ArticleSpec`，进 B2。

**verbatim_quote / facts / gaps 都是 provenance metadata，pipeline 不校验、不分支。**

- `verbatim_quote` 让 LLM 在 ingest 阶段被迫"指向原文"，自然抑制编造倾向；透传到 spec.json 和输出 metadata，可在最终文章中渲染为脚注/引用标签
- `gaps` 让用户在选候选时看到"系统觉得这个角度还缺什么"，作为决策辅助但不拦截
- 事实正确性靠人工核对。ship 后 20 篇标注若 `factually_wrong_rate ≥ 3/20`，再加 B1 后 verbatim 规范化 gate + B2 后 entailment check

### B2. generate

`claude-opus-4-6`，T=0.3。整个 pipeline 唯一调用 opus 的 per-article 步骤——风格模仿是产品的核心成败点，值得用强档。Prompt 组装：

- 5 篇 core sample **完整原文**（直接作为 in-context 风格参考）
- spec 的 `{topic, angle, target_audience, facts}`
- 生成约束：
  - 不复用比喻
  - 不照搬 core samples 中的句子
  - 字数在 `core_stats.word_count_floor` ~ `word_count_ceiling` 区间
  - 事实只能来自 `spec.facts`，不允许 LLM 自由发挥

不预设抽象的"风格描述文档"——5 篇真实样本完整原文是事实，LLM 抽出的自然语言风格描述是二手解读，且容易过度泛化（"作者总是用问句开头"——引用真实，规则虚假）。直接给原文。

### B3. mechanical_checks

代码层面的硬约束，无 LLM。任一 fail 进 B4：

| 检查项 | 实现 |
|--------|------|
| `ngram_overlap` | draft 切 8-gram，与全部 50 篇语料 8-gram 集合求交，**命中数 > `corpus_stats.ngram_overlap_p95`** 即 fail（避开 corpus 自身噪声底） |
| `surface_tells` | 子串匹配 `surface_tells.txt` 中任一条目（只拦显性 AI 套话） |
| `footer_leakage` | A1 输出的清洗规则 marker 是否出现在 draft |
| `word_count_floor` | draft 字数 < `corpus_stats.word_count_p5` |
| `word_count_ceiling` | draft 字数 > `corpus_stats.word_count_p95` |

签名：

```python
def mechanical_checks(draft, corpus, surface_tells, corpus_stats) -> list[FailDetail]:
    """
    Returns list of failures; empty list means all pass.
    Each FailDetail includes check name + actionable details for rewrite.
    """
```

任一 hard fail → 进 B4 rewrite，否则直接输出。

### B4. mechanical_rewrite

最多 2 轮，仍 fail 则 hard fail：

| 失败类型 | 第 1 轮策略 | 第 2 轮策略 |
|---------|-----------|------------|
| `surface_tells` | 纯代码 string replace（用同义片段替换）| `sonnet-4-6` 重写该段 |
| `footer_leakage` | 代码 regex 删除 | `sonnet-4-6` 重写 |
| `ngram_overlap` | `sonnet-4-6` 重写命中段落，prompt 注入禁用 8-gram 列表 | 再来一次 |
| `word_count_floor` / `ceiling` | `sonnet-4-6` 伸/缩 | 再来一次 |

```python
def mechanical_rewrite(draft, mech_fails, attempt, model_if_needed=MODEL_WRITE):
    """
    attempt=0 → 优先纯代码路径；纯代码无法处理的 fail 才用 LLM (sonnet-4-6)
    attempt=1 → 仍 fail 的全部走 LLM (sonnet-4-6)
    传 model_if_needed 而非 model：让"第一轮可能不花 LLM 钱"在调用点可见
    机械改写不需要 opus——sonnet 在受约束改写任务上已足够，且节省成本
    """
```

2 轮后再跑一次 B3：
- 全 pass → 输出
- 仍 fail → 返回 `mechanical_check_failed`，不发表

机械检查不接受 "1 轮无条件接受"——硬约束是布尔判定，要么通过要么不通过，不存在"噪声水平"。

### B5. 输出

返回 markdown + metadata。同时持久化到文件系统（用于事后审计和读 20 篇时复盘）：

```
outputs/
├── index.jsonl                    # 每行一条 article meta（id, ts, status, costs）
└── {article_id}/
    ├── raw_input.txt
    ├── spec.json                  # ingest 后 spec：topic / angle / facts (含 verbatim_quote 作为 provenance) / gaps
    ├── draft.md                   # 最终 draft（或 hard fail 时的 draft_for_inspection）
    ├── mech_history.json          # B3/B4 触发的 fails + 每轮 rewrite
    └── llm_calls.jsonl            # 每个 LLM 调用一条：input/output/model/cost
```

- `article_id`：ULID 或 `{date}-{hash6}`，时间有序 + 唯一
- `index.jsonl` 提供快速抽样和聚合统计入口
- per-article 一个目录，避免单 JSONL 行膨胀
- 不用 SQLite（MVP 不引入）

## 核心 pipeline 代码

```python
def generate_article(raw_input: str, config: Config) -> Result:
    # B0: 输入硬门（纯代码）
    gate_fail = input_gate(raw_input)
    if gate_fail:
        return gate_fail  # input_too_thin

    # B1: ingest（输出多候选）
    candidates = ingest_candidates(raw_input, model=MODEL_WRITE)  # sonnet-4-6

    # B1.5: 候选数门
    if not candidates:
        return Result.spec_ambiguous(reason="no_writeable_candidates")

    # B1.6: 用户多选（TUI 反向回调；非交互场景由调用方策略决定，例如默认取第一个）
    chosen: list[TopicCandidate] = await ui.ask_user_choice(candidates)

    # B2-B5: 每个选中的候选独立跑一遍
    results: list[Result] = []
    for cand in chosen:
        spec = cand.to_article_spec()

        # B2: 生成（唯一使用 opus 的 per-article 步骤）
        prompt = build_prompt(spec, core_samples)
        draft  = llm_call(prompt, model=MODEL_LEARN, temperature=0.3)  # opus-4-6

        # B3 + B4: mechanical checks 最多 2 轮，仍 fail 则 hard fail
        for attempt in range(2):
            mech_fails = mechanical_checks(draft, corpus, surface_tells, corpus_stats)
            if not mech_fails:
                break
            draft = mechanical_rewrite(draft, mech_fails, attempt,
                                       model_if_needed=MODEL_WRITE)  # sonnet-4-6
        else:
            mech_fails = mechanical_checks(draft, corpus, surface_tells, corpus_stats)
            if mech_fails:
                results.append(Result.mechanical_fail(mech_fails, draft_for_inspection=draft))
                continue

        log_for_review(draft, spec, mech_fails_history=...)
        results.append(Result.ok(draft))

    return results
```

## 实施 Checklist

约 1 天工作量：

- [ ] `corpus.py`：JSONL loader + 清洗规则应用器
- [ ] `init.py`：跑 A1-A3，产出 `cleaning_rules.json`、`cleaned_corpus.jsonl`、`core_samples.json`、`corpus_stats.json`
- [ ] `prompts/`：ingest、generate、mechanical_rewrite 三个 prompt 模板
- [ ] `config.py`：模型选择、温度、`surface_tells` 加载
- [ ] `gates.py`：B0 input_gate（input_too_thin）+ B1.5 candidate_gate（spec_ambiguous）
- [ ] `ingest.py`：B1（输出 `list[TopicCandidate]`，最多 5）
- [ ] `generate.py`：B2
- [ ] `checks.py`：B3（5 个 hard check）
- [ ] `rewrite.py`：B4（含纯代码 / LLM dispatch）
- [ ] `pipeline.py`：`generate_article`
- [ ] `persist.py`：B5 `outputs/{article_id}/` 写入 + `index.jsonl` 追加
- [ ] `cli.py`：`writer generate`

8 个核心模块 + 1 个 cli。

## 工程约定

- **温度**：generate 用 0.3；ingest 用 0.0
- **不搭 Coze / Dify / LangGraph**；纯 Python pipeline
- **不建向量数据库**；50 篇用 LLM 直接选样
- **raw_input 是纯文本**：MVP 不抓 URL，用户外部处理后贴入
- **mechanical_check 是硬约束**：要么 pass 要么不发表，无"1 轮无条件接受"
- **所有 LLM 调用打日志**：input、output、model、cost；用于事后审计和成本控制
- **不预设风格描述文档**：5 篇 core sample 完整原文是事实，LLM 抽出的风格描述是二手解读
- **MVP 不验证事实**：ingest 收集 `verbatim_quote` 作为 provenance metadata（可渲染进输出），但 pipeline 不校验。事实正确性靠人工核对，验证链延后到真实信号出现再加
- **core_samples 永久固定**：per-article pipeline 内禁止动态更新；语料显著扩充时重跑 `init.py`

## ship 之后：读 20 篇做人工标注

ship 完之后第一件事不是加功能，是写一个轻脚本：

```python
# review_outputs.py
# 1. 读 outputs/index.jsonl，分层抽样 20 篇已生成的 draft
# 2. 并列读 spec / core_samples / draft
# 3. 每篇下面写人工标注：[pass | style_off | factually_wrong | other]
# 4. 输出标签分布统计 + 两项系统级聚合指标：
#    - hard_fail_rate          : 2 轮 rewrite 仍 fail 的占比（mechanical pipeline 健康度）
#    - factually_wrong_rate    : 标注里 factually_wrong / 20（B2 是否需要 claim grounding）
```

每个聚合指标对应延后决策表里的一条扩展触发器，避免拍脑袋判断。

这个分布告诉你**真实失败模式是什么**。然后按下表决定下一步加什么：

| 出现的真实信号 | 下一步加 |
|--------------|---------|
| 10/20 篇被挑出"风格似是而非"，但 mechanical_check 没抓到 | LLM judge（用 core_samples 作 in-context reference，给 draft 打 1-10 分，<7 触发 style rewrite） |
| `factually_wrong_rate` ≥ 3/20 | 一次性加事实验证链：B1 后 verbatim_quote 规范化检查（ingest 防编造）+ B2 后 claim/entailment check（draft 防编造） |
| `hard_fail_rate` ≥ 30% | mechanical_rewrite 第 2 轮换策略（重写整篇 vs 命中段；或调高 T 加方差），而非重跑同一 prompt |
| 用户经常要求"我贴 URL 让你抓" | 加 B0' url_fetch 阶段（firecrawl/jina/readability provider），及 fetch 降级硬门 |
| `spec_ambiguous` 拦截率高（用户素材常缺立场）| TUI 在 hard fail 时主动追问"你想表达什么观点？"作为补丁素材，再跑一遍 ingest |
| 用户每次几乎都选第一个候选 | 候选排序成为单点瓶颈，加 LLM-judge 打分（用 core_samples 作风格参考）重排，或减少候选数到 3 |
| 5 篇 core sample 在某些主题下明显不合适 | 加 corpus tagging + topic 相关性 ranker，per-article 多挑 3 篇 topic exemplar 进 prompt |
| 出现"明明是好文章却被某 mechanical check 误判" | 给被误判的那一个阈值加 holdout 校准；不要整套校准 |
| 累积 100+ 篇产出后想监控长期质量 | 加统计漂移检测（KS test / JS divergence），状态用 SQLite 持久化 |
| 输入素材经常不够、用户希望系统补 | 在 B1 后加 web search + fact_lookup（强制 verbatim quote） |
| 语料扩到 200+ 篇 | embedding 检索代替 LLM 选样 |

**每条扩展都要等到真实信号出现**。不要因为"听起来工程上更完整"就提前加——大概率你想象的失败模式和真实失败模式不重合。
