# CopyCake

从原始素材生成特定作者风格的文章。

给它一批语料，再给它笔记、访谈记录、草稿，随便什么都行。它会用那个作者的声音写出一篇完整的文章。

```
corpus.jsonl            原始素材
（作者历史文章）         （笔记、访谈、草稿等）
      │                      │
      └──────────┬───────────┘
                 │
             CopyCake
                 │
                 ▼
           draft.md
   （高度模仿原作者口吻的成篇）
```

## 工作原理

**每位作者的一次性初始化：**

1. **推导清洗规则**：随机抽取语料文章，识别模板噪音（页脚、订阅 CTA、导航片段），再将规则应用到全量语料。
2. **挑选核心样本**：从清洗后的语料中选出 5 篇，使主题多样性、长度分布和结构差异最大化。这 5 篇作为后续所有生成的永久风格参考。
3. **计算语料统计**：对全量语料计算 8-gram 重叠分布和字数范围，作为机械检查的阈值。

**每次生成：**

1. **输入门控**：原始输入不足 500 字符时直接拒绝。
2. **提议主题**：从原始输入中抽取最多 5 个不同的、有立场的文章候选。每个候选包含主题、角度、目标读者、支持事实（含原文引用）和编辑缺口。
3. **生成草稿**：以 5 篇核心样本作为 in-context 风格参考写文章，约束只能使用候选中的事实。
4. **机械检查**：验证与语料的 n-gram 重叠、AI 套话、页脚泄漏、字数是否在语料范围内。
5. **重写**（如有需要）：最多 2 轮。优先纯代码修复，其余交给 LLM 重写。2 轮后仍失败 → hard fail，不产出任何内容。
6. **保存**：草稿写入 `copycake-data/outputs/{作者}/{时间戳}-{文章标识}/draft.md`。

## 依赖

- Python 3.14+
- [uv](https://docs.astral.sh/uv/)
- Anthropic API Key

## 安装

```bash
git clone <repo>
cd copycake
uv sync
```

设置 API Key：

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

或在项目根目录创建 `.env` 文件：

```
ANTHROPIC_API_KEY=sk-ant-...
```

## 开发（TypeScript）

```bash
npm install
```

开发期间直接跑源码，无需编译：

```bash
npx tsx src/cli.ts oneshot corpus.jsonl --input material.txt
npx tsx src/cli.ts generate --input material.txt
npx tsx src/cli.ts list-authors
```

或通过 npm 脚本（注意 `--` 分隔符）：

```bash
npm run dev -- oneshot corpus.jsonl --input material.txt
```

类型检查：

```bash
npm run typecheck
```

生产构建：

```bash
npm run build
npx copycake oneshot corpus.jsonl --input material.txt
```

## 语料格式

`.jsonl` 文件（JSON Lines 格式）——每行一个 JSON 对象，每行代表一篇文章。唯一必填字段是 `markdown`：

```jsonl
{"markdown": "第一篇文章的完整 Markdown 内容..."}
{"markdown": "第二篇文章的完整 Markdown 内容..."}
{"markdown": "第三篇文章的完整 Markdown 内容..."}
```

建议最少 20 篇，pipeline 设计基准是 50 篇。

## 用法

### `oneshot` — 一条命令搞定所有事

主命令。接受语料和原始素材，如果该作者尚未初始化则自动初始化（如果之前用过同一份语料则直接复用缓存），然后生成文章。

```bash
uv run copycake oneshot corpus.jsonl --input material.txt
```

```bash
# 通过 stdin 管道传入素材
cat notes.txt | uv run copycake oneshot corpus.jsonl

# 手动指定作者名
uv run copycake oneshot corpus.jsonl --input material.txt --name "张三"
```

**缓存机制**：对语料文件计算 SHA-256 哈希。若已存在该语料对应的作者档案，则完全跳过初始化流程。

### `init` — 单独初始化作者

```bash
uv run copycake init "张三" corpus.jsonl
```

分析语料并将作者档案存储在 `copycake-data/authors/zhang-san/` 下。

### `generate` — 从已有作者生成文章

```bash
uv run copycake generate --input material.txt

# 存在多位作者时通过 slug 指定
uv run copycake generate --author zhang-san --input material.txt

# 交互式粘贴输入
uv run copycake generate
```

### `list-authors` — 列出已初始化的作者

```bash
uv run copycake list-authors
```

### `tui` — 交互式终端界面

```bash
uv run copycake tui
```

## 输出结构

文章保存在：

```
copycake-data/
└── outputs/
    └── {作者-slug}/
        └── {YYYYMMDDHHMMSS}-{文章-slug}/
            ├── draft.md          ← 生成的文章
            ├── raw_input.txt
            ├── spec.json         ← 主题、角度、事实、编辑缺口
            ├── candidates.json   ← 所有候选主题
            └── mech_history.json ← 机械检查和重写记录
```

## 模型选择

| 阶段 | 模型 |
|------|------|
| 清洗规则 | `claude-sonnet-4-6` |
| 核心样本选取 | `claude-opus-4-6` |
| 主题提议 | `claude-sonnet-4-6` |
| 草稿生成 | `claude-opus-4-6` |
| 机械重写 | `claude-sonnet-4-6` |

通过环境变量覆盖：

```
ANTHROPIC_LEARN_MODEL=claude-opus-4-6
ANTHROPIC_WRITE_MODEL=claude-sonnet-4-6
```

## 机械检查

pipeline 对每篇草稿强制执行五项硬约束：

| 检查项 | 拦截内容 |
|--------|---------|
| `ngram_overlap` | 草稿 8-gram 与语料的重叠超过基准线（抄袭检测） |
| `surface_tells` | AI 套话："in conclusion"、"let's dive in"、"I hope this helps" 等 |
| `footer_leakage` | 语料清洗后仍残留的站点模板文字 |
| `word_count_floor` | 草稿字数低于语料 p5 字数 |
| `word_count_ceiling` | 草稿字数高于语料 p95 字数 |

所有阈值均从作者自身语料中计算得出，非硬编码固定值。

## 局限性

- **输入素材需有明确立场。** 主题提议阶段要求原始输入中至少有一个可辩护的观点。纯描述性内容（产品介绍、平铺式总结、生活分享类帖子）会导致候选数为零，直接 hard fail。
- **仅支持纯文本输入，不抓取 URL。** 请在外部处理好 URL 内容后将文本直接粘贴进来。
- **不验证事实正确性。** pipeline 收集原文引用作为来源元数据，但不做校验。发布前请人工审核。
- **每个实例对应一位作者。** 多位作者共享同一个 `copycake-data/` 目录，通过 slug 区分。
