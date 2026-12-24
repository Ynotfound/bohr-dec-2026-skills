---
name: reading-nanopubs
description: "从论文材料抽取原子化声明、逐字证据偏移与可验证纳米出版物；兼容多输入与输出契约，离线运行、自检、基准评测与诚实降级。"
---

# reading-nanopubs

仅用 Python 3.8+ 标准库，离线确定性：把论文段落拆成可逐条核对的原子 claim，绑定逐字证据偏移（半开区间 `text[start:end]==snippet`），导出 assertion/provenance/publication_info 结构的 Nanopublication；失败也留诚实 `result.json`，禁止编造。

## 1. 沙箱约定（先读）
- `SKILL_DIR` 为加载目录（官方 `/skills/weekly-skill`）；`python3 -B "$SKILL_DIR/scripts/nanopubs.py" ...` 在任意目录可运行。先读 `/input/case.json` 与 `/input/task.md`；存在 `environment/resources.yaml` 时按相对路径查 `/input/environment/`；`/input` 只读。
- 草稿写 `/app/work`，最终结果写 `/app/output/result.json`（含全部 output_contract 字段与 case_id、类型不变）。时间有限时先落一份诚实 `partial`/`cannot_determine` 结果，再迭代质量；禁止预制答案或虚构内容。
- 每例预算 900 秒、64 次模型请求、16384 tokens；本技能零网络、零模型调用，单例耗时通常 < 5 秒。

## 2. 命令（零参数优先）
```bash
export SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
mkdir -p /app/work /app/output
python3 -B "$SKILL_DIR/scripts/nanopubs.py" run
```
- 子命令：`inspect`、`prepare`、`run`、`verify`、`compare`、`demo`、`benchmark`。省略子命令或仅 `--input/--output` 即 `run`。
- 零参数 `run` 读 `/input/case.json` 写 `/app/output/result.json`；带参数且无 `-o` 打印 stdout；`prepare -o` 存工作单；`demo <dir>` 仅在空目录写虚构样例全套产物；`benchmark [-o report.json]` 跑 20 条断言题集。
- 所有子命令、未知参数与异常路径一律退出 0，stderr 只给简短 `error:`（无 traceback）；`verify` 结论看 stdout JSON 的 `ok`/`problems`（`ok=false` 仍退出 0）。
- stdout 结果超过 120KB 时先写完整结果到 `/app/work/result.json` 并只打印摘要 JSON（`truncated_stdout=true`、`status`、`claims`）；不写 `/app/work`、`/app/output` 之外的路径。

## 3. 输入兼容
- 支持 case/workorder 及 case/input/data/workorder 包装；`paragraphs` 可为字符串或 `{id,page,section,text}` 对象数组。
- 文本键：paragraphs、passages、blocks、materials、pages、page_texts、sections、documents、corpus、chunks、article、article_text、body_text、main_text、text_blocks、abstracts、full_text/text/body/abstract_text/abstract 等；页码来自 page、form feed 或 `Page N`/`[page N]`/`--- page N ---`。
- 元数据别名：article_title、author_list、published_year/publication_date/published、journal_name/publication_title/booktitle/proceedings、pmid/pmcid/arxiv 等（详见 `references/contract.md`）。
- 外部材料 files/materials_files/corpus_files/attachments/resources 及 path/file/filename，相对路径查 case 目录、`environment/`、当前目录；支持 txt/md/rst/tex、html、json、csv/tsv、pdf。PDF 用标准库 zlib 解析（500 流/2MB 上限），若本机有 `pdftotext` 则作为可选后备；扫描件无文本层记 `NEEDS_TEXT_EXTRACTION` 并诚实降级，不伪造正文（沙箱若提供 OCR 工具，可先 OCR 成文本再作为 paragraphs 输入，偏移仍由本技能在规范化段落上计算）。
- 超长文本预算 60,000 字符、最多 400 条 claim、结果上限 1.2MB（超出二分截断并记 `MATERIAL_TRUNCATED`/`CLAIM_LIMIT_REACHED`）；超长段按句切分记 `LONG_PARAGRAPH_SPLIT`。

## 4. 契约与输出
- `output_contract` 兼容 dict、字符串/对象数组、JSON Schema、标题/列表/`key: 说明`；别名映射到 canonical 并回填顶层（如 statement/statements/findings/results→claims、uncertainty/gaps→uncertainties、metadata→paper、source_metadata→sources），未识别为 null 且 `present=false`；`output_contract_fields` 记录 mapped_to/present/note。
- Canonical 顶层：case_id、status（success|partial|cannot_determine|failed）、task、output_contract、paper、paragraphs、claims、nanopublications、evidence_index、sources、duplicate_groups、uncertainties、checks、summary、output_contract_fields、ingestion、run；输入中未识别的自定义字段原样保留。
- claim 字段：claim_id、nanopub_id、text、subject、relation（17 受控词表）、relation_group、object、negation、qualifiers、evidence、evidence_type（direct|indirect）、hedges、split_kind、subject_inherited、context_span、confidence{level,basis}、checks、extraction_method。证据偏移满足 `paragraph.text[char_start:char_end]==snippet`。
- nanopublication 字段：id、assertion（claim 投影）、provenance（source+evidence+locator）、publication_info（created=null，确定性）、confidence、checks；重复 claim 记入 duplicate_groups 并标 DUPLICATE_CLAIM。完整字段字典与代码表见 `references/schema.md`。

## 5. 异常与降级
- `run` 遇输入缺失、非 UTF-8、非法 JSON、顶层类型错误或抽取异常：stderr 输出 `error:`，仍写完整诚实结果（status=cannot_determine、claims=[]、保留可用 case_id/paper/task/output_contract 并回填、uncertainties 含 INPUT_ERROR/INTERNAL_ERROR、ingestion.fallback=true），退出 0；极端情况由最小兜底 `gff` 保证同结构写出。
- 无文本记 `NO_TEXT_MATERIAL` 并 cannot_determine；来源缺失（title/authors/year 为 warn，其余为 info）记 `SOURCE_FIELD_MISSING` 并 partial。补充 claim 必须能在输入中逐字复核并给出精确偏移，否则保留诚实状态并说明限制。

## 6. 自检、对比与基准
- `verify /input/case.json /app/output/result.json` 重算核对 schema、case_id、计数、偏移、契约字段、summary、nanopub 结构（assertion/provenance/publication_info/source_id）、置信度依据、qualifier 偏移与 evidence_index 回读；发现问题输出 `ok=false` 与 `problems` 并仍退出 0。
- `compare <case> <result> [-o comparison.json]` 与本技能内置的朴素基线（一段一 claim、无拆分、无 qualifier）在同一输入上对比；`demo <dir>` 产出虚构样例全套报告；`benchmark` 运行 `assets/benchmark-case.json`（20 条断言）并核对 `assets/benchmark-expected.json` 的 11 题答案。
- 详见 `references/benchmark.md`（基准设计、指标定义与测试结果）、`references/rules.md`（抽取规则与关系词表）、`references/limits.md`（适用边界与维护）。

## 7. 资产与声明
- `assets/sample-case.json` + `sample-expected.json`（虚构 demo，14 条 claim）；`assets/benchmark-case.json` + `benchmark-expected.json`（虚构基准，20 条 claim + 11 题答案）；均为自造合成数据，不代表真实论文、官方用例或官方评分。
- 代码仓库：`GITHUB_URL.txt`（`https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-nanopubs`）。
