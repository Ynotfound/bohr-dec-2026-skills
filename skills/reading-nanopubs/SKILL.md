---
name: reading-nanopubs
description: "从论文材料抽取原子化声明、逐字证据偏移与可验证纳米出版物；支持规则抽取与人机协同策展（candidates/curate）、多输入与输出契约兼容，离线运行、自检、基准评测与诚实降级。"
---

# reading-nanopubs（v3.6.0）

仅用 Python 3.8+ 标准库，离线确定性：把论文段落拆成可逐条核对的原子 claim，绑定逐字证据偏移（半开区间 `text[start:end]==snippet`），导出 assertion/provenance/publication_info 结构的 Nanopublication，并在 `change_log` 中逐步记录本次处理的输入解析、抽取/策展、去重、契约回填与导出决定；既可用启发式规则一键抽取（`run`），也支持 Agent 审阅候选、修订断言后由本技能确定性绑定原文（`candidates` → `curate`）。失败也留诚实 `result.json`，禁止编造。

## 1. 沙箱约定（先读）
- `SKILL_DIR` 为加载目录（官方 `/skills/weekly-skill`）；`python3 -B "$SKILL_DIR/scripts/nanopubs.py" ...` 在任意目录可运行（容器内若只有 `python` 命令则替换为 `python`）。先读 `/input/case.json` 与 `/input/task.md`；存在 `environment/resources.yaml` 时按相对路径查其声明目录（`/input/environment/` 等）；`/input` 只读。
- 零参数 `run` 默认读 `/input/case.json`；若该文件不存在，会依次尝试 `/input/input.json`、`/input/data/case.json`、`/input/case/case.json`、`/app/input/case.json`、`case.json` 以及 `/input/*.json` 中的其它 JSON（显式传入 `--input` 时绝不替换）。
- 草稿写 `/app/work`，最终结果写 `/app/output/result.json`（含全部 output_contract 字段与 case_id、类型不变）。时间有限时先落一份诚实 `partial`/`cannot_determine` 结果，再迭代质量；禁止预制答案或虚构内容。
- 每例预算 900 秒、64 次模型请求、16384 tokens；本技能零网络、零模型调用，单例耗时通常 < 5 秒。

## 2. 命令（零参数优先）
```bash
export SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
mkdir -p /app/work /app/output
python3 -B "$SKILL_DIR/scripts/nanopubs.py" run
```
- 子命令：`inspect`、`prepare`、`run`、`candidates`、`curate`、`verify`、`compare`、`demo`、`benchmark`。省略子命令或仅 `--input/--output` 即 `run`。
- 零参数 `run` 读 `/input/case.json` 写 `/app/output/result.json`（默认输入缺失时按 §1 备选顺序解析）；带参数且无 `-o` 打印 stdout；`prepare -o` 存工作单；`candidates [-o FILE]` 输出可编辑候选；`curate [case] [claims.json] [--include-auto] [-o FILE]` 绑定策展文件（默认 `/app/work/curation.json`）；`demo <dir>` 仅在空目录写虚构样例全套产物；`benchmark [-o report.json]` 跑 20 条断言题集。
- 所有子命令、未知参数与异常路径一律退出 0，stderr 只给简短 `error:`（无 traceback）；`verify` 结论看 stdout JSON 的 `ok`/`problems`（`ok=false` 仍退出 0）。
- stdout 结果超过 120KB 时先写完整结果到 `/app/work/result.json` 并只打印摘要 JSON（`truncated_stdout=true`、`status`、`claims`）；不写 `/app/work`、`/app/output` 之外的路径。

## 3. 两种抽取路径（按需选择）
1. **规则抽取（`run`，默认）**：分句 → 从句拆分 → 关系/主语/宾语/否定/qualifier/置信度启发式；适合快速得到完整结构。
2. **人机协同策展（推荐追求质量时，`candidates` → `curate` → `verify`）**：
   - `candidates /input/case.json -o /app/work/candidates.json` 输出自动抽取的紧凑候选（`paragraph_id, char_start, char_end, quote, text, subject, relation, object, negation, evidence_type, qualifiers, split_kind, subject_inherited, confidence`）、段落原文与 `how_to_curate` 指导。候选 JSON 的 `claims` 列表**本身就是一个合法策展文件**：可直接复制为 `/app/work/curation.json`，删除/改写不可信项后再 `curate --include-auto` 补回未覆盖区间的自动候选。
   - Agent/人工在 `/app/work/curation.json` 写 claim 列表（或 `{claims: [...], include_auto: true}`）：保留/修正 subject、relation、object，拆分或合并，删除错误项，补入漏掉的原子断言。每项必须有 `quote`（原文逐字，或忽略大小写/弯引号/连字符/空白差异后由技能回填原文切片；可用 `...`/`…` 省略号跳过句中不连续片段，绑定后 `matched=ellipsis`、`snippet` 仍为连续逐字切片）；`text` 缺省等于 quote。
   - `curate /input/case.json /app/work/curation.json -o /app/output/result.json --include-auto`：确定性绑定 quote 到段落（精确/规范化/省略号匹配、按 quote 修复错误 paragraph_id）、校验 17 词表与别名、检测增减方向线索冲突、计算 qualifier 偏移、检查重述的数值支持与文字重叠、去重、生成完整结果（claims、nanopublications、evidence_index、checks、uncertainties、summary、change_log、run），可把未与已策展证据重叠的自动候选补回（`extraction_method=auto-fill 3.6.0`）。
   - 推荐顺序：`run` 先落一份结果 → `candidates` 审阅 → 编辑 `curation.json` → `curate --include-auto` → `verify` 确认 `ok=true`；时间不足时至少保证 `run` 的诚实结果已写入 `/app/output/result.json`。
   - 信任边界：Agent 只提供自然语言断言与 quote；偏移、原文切片、nanopub_id、去重与结构由本技能确定性生成，找不到 quote 的项会被拒绝并记 `CURATION_CLAIM_REJECTED`(warn)，策展文件不可用时回退自动抽取并记 `CURATION_INPUT_ERROR`(warn)。
   - 最小流程与示例（虚构）见 `references/example.md`，可复制的策展文件见 `assets/curation-example.json`；字段与代码见 `references/schema.md`，绑定规则见 `references/rules.md` §1.12。

## 4. 输入兼容
- 支持 case/workorder 及 case/input/data/workorder/payload/request/case_data/record/submission 包装；支持深层嵌套的 `case_id/caseId/task_id`、任务描述、契约与元数据（在 `meta/metadata/context/task_info/source` 等包装内也能找到）；`paragraphs` 可为字符串、字符串数组或 `{id,page,section,text}` 对象数组（顶层字符串直接作为一段文本）。
- 文本键：paragraphs、passages、blocks、materials、pages、page_texts、sections、documents、corpus、chunks、article、article_text、body_text、main_text、text_blocks、abstracts、excerpts、raw_text、paper_text、texts、content_blocks、reading_material、full_text/text/body/abstract_text/abstract 等；页码来自 page、form feed 或 `Page N`/`[page N]`/`--- page N ---`。
- 元数据别名：article_title/paper_name/document_title、author_list/author_names/byline（作者可为字符串、字符串数组或 `{name/full_name/given+family}` 对象数组）、year_published/issued/publication_date、journal_name/journal_title/publication_title/booktitle/proceedings、pmid/pmcid/arxiv_id/arxiv、嵌套 `identifiers/ids/external_ids` 等（详见 `references/contract.md`）。
- 外部材料 files/materials_files/corpus_files/attachments/resources 支持字符串、对象与 `{名: 内容/路径}` dict，`materials_dir/corpus_dir/input_dir` 可递归加载；相对路径查 case 目录、`environment/`、当前目录；支持 txt/md/rst/tex、html、json、csv/tsv、pdf。若输入未声明任何文本材料，会自动发现 case 目录、`materials/`、`input/`、`environment/`、`resources/`、`files/`、`data/`、`attachments/`（含子目录，最多 20 个）中的文本/PDF，并解析 `environment/resources.yaml`（或 `resources.yaml`）中声明的 `.pdf/.txt/.md/.json` 等文件（跳过 case.json、task.md、readme.md、resources.yaml 与隐藏文件）并记 `MATERIALS_AUTO_DISCOVERED`(info) 与 `ingestion.discovered_files`。
- PDF 用标准库 zlib 解析（500 流/2MB 上限），若本机有 `pdftotext` 则作为可选后备；扫描件无文本层记 `NEEDS_TEXT_EXTRACTION` 并诚实降级，不伪造正文（沙箱若提供 OCR 工具，可先 OCR 成文本再作为 paragraphs 输入，偏移仍由本技能在规范化段落上计算）。
- 超长文本预算 60,000 字符、最多 400 条 claim、结果上限 1.2MB（超出二分截断并记 `MATERIAL_TRUNCATED`/`CLAIM_LIMIT_REACHED`）；超长段按句切分记 `LONG_PARAGRAPH_SPLIT`。

## 5. 契约与输出
- `output_contract` 兼容 dict、字符串/对象数组、JSON Schema（properties/required/$schema/oneOf/anyOf）、Markdown 表格、围栏 JSON 文本、`key: 说明` 文本、仅 `required` 列表或无 `properties` 的字段表；契约值若是文件名/路径（如 `contract.json` 或 `{path: ...}`），会在 case 目录、`environment/` 等位置读取该文件；`output_contract` 键也可用 output_spec/required_fields/contract/output_contract_file/output_fields 等别名。字段名映射到 canonical 并回填顶层（如 statement/statements/findings/results/assertions/triples/声明→claims、evidence/evidences/quotes/证据→evidence_index、source/references/citations→sources、run_status→status、caveats/limitations→uncertainties、stats/statistics→summary、changelog/change_records/变更记录→change_log），未识别为 null 且 `present=false`（此时 `note` 提示：保留在 output_contract 中，主要结果在 claims/nanopublications；可用证据定位后在自定义字段中诚实补充，但不得编造）；`output_contract_fields` 记录 mapped_to/present/note。
- Canonical 顶层：case_id、status（success|partial|cannot_determine|failed）、task、output_contract、paper、paragraphs、claims、nanopublications、evidence_index、sources、duplicate_groups、uncertainties、checks、summary、output_contract_fields、change_log、ingestion、run；输入中未识别的自定义字段原样保留。
- `change_log`：确定性步骤记录数组，`{change_id: CH001..., stage, action, detail}`，覆盖 input（解析/跳过材料/自动发现）、split、extract 或 curate（绑定/拒绝/补入/回退）、dedup、cap、check、contract（字段回填）与 export（最终状态）；相同输入逐字节一致，`verify` 会校验其形状。
- claim 字段：claim_id、nanopub_id、text、subject、relation（17 受控词表）、relation_group、object、negation、qualifiers、evidence、evidence_type（direct|indirect）、hedges、split_kind、subject_inherited、context_span、confidence{level,basis}、checks、extraction_method；策展 claim 另有 `curation{quote, matched, paragraph_repaired, relation_source, text_mode, rationale}`。证据偏移满足 `paragraph.text[char_start:char_end]==snippet`。
- nanopublication 字段：id、assertion（claim 投影）、provenance（source+evidence+locator）、publication_info（created=null，确定性）、confidence、checks；重复 claim 记入 duplicate_groups 并标 DUPLICATE_CLAIM。完整字段字典与代码表见 `references/schema.md`。

## 6. 异常与降级
- `run`/`curate` 遇输入缺失、非 UTF-8、非法 JSON、顶层类型错误或抽取异常：stderr 输出 `error:`，仍写完整诚实结果（status=cannot_determine、claims=[]、保留可用 case_id/paper/task/output_contract 并回填、uncertainties 含 INPUT_ERROR/INTERNAL_ERROR、ingestion.fallback=true、change_log 记录 fallback 与 honest_empty_result），退出 0；极端情况由最小兜底 `gff` 保证同结构写出。`curate` 仅策展文件不可用时回退自动抽取（`CURATION_INPUT_ERROR`、`run.mode=curation-fallback-auto`、`change_log` 记 curation_fallback）。
- 无文本记 `NO_TEXT_MATERIAL` 并 cannot_determine；来源缺失（title/authors/year 为 warn，其余为 info）记 `SOURCE_FIELD_MISSING` 并 partial。策展项被拒绝（`CURATION_CLAIM_REJECTED`）、关系方向冲突（`RELATION_CUE_CONFLICT`）或策展回退同样记 warn 并降为 partial；补充 claim 必须能在输入中逐字复核并给出精确偏移，否则保留诚实状态并说明限制。
- 断言找不到支撑片段：策展项被拒或规则抽取记 `CLAIM_NOT_VERBATIM`/`EMPTY_EVIDENCE`/`EVIDENCE_NOT_AT_OFFSETS`；断言与证据冲突（数值不在证据内）记 `NUMBER_UNSUPPORTED`(warn)；声明方向与文本线索相反记 `RELATION_CUE_CONFLICT`(warn)；字段缺失保留 null 并列出 `missing_fields`；扫描 PDF 记 `NEEDS_TEXT_EXTRACTION`；跨图表的证据只能引用可定位的正文/图表文字片段，无法定位时不生成 claim。

## 7. 自检、对比与基准
- `verify /input/case.json /app/output/result.json` 重算核对 schema（含 output_contract 与 change_log 必需键）、case_id、计数、偏移、契约字段、summary、`change_log` 形状（`CHANGE_LOG_INVALID`）、`sources[0].source_id` 与 `paper.source_id` 一致（`SOURCE_ID_MISMATCH`）、nanopub 结构（assertion/provenance/publication_info/source_id）、置信度依据、qualifier 偏移与 evidence_index 回读；对 `run.mode` 以 `curated` 开头的结果改做策展一致性检查（`CURATION_QUOTE_MISMATCH`、`CURATION_FLAG_MISSING`、`NANOPUB_ID_MISMATCH`，其中 quote 允许 exact/normalized/ellipsis）而不要求与规则重算一致；发现问题输出 `ok=false` 与 `problems` 并仍退出 0。
- `compare <case> <result> [-o comparison.json]` 与本技能内置的朴素基线（一段一 claim、无拆分、无 qualifier）在同一输入上对比；`demo <dir>` 产出虚构样例全套报告；`benchmark` 运行 `assets/benchmark-case.json`（20 条断言）并核对 `assets/benchmark-expected.json` 的 11 题答案。
- 详见 `references/example.md`（最小调用示例与策展流程）、`references/benchmark.md`（基准设计、指标定义与测试结果）、`references/rules.md`（抽取与策展规则、关系词表）、`references/limits.md`（适用边界与维护）。

## 8. 资产与声明
- `assets/sample-case.json` + `sample-expected.json`（虚构 demo，14 条 claim）；`assets/curation-example.json`（虚构策展示例，5 条 claim 全绑定成功）；`assets/benchmark-case.json` + `benchmark-expected.json`（虚构基准，20 条 claim + 11 题答案）；均为自造合成数据，不代表真实论文、官方用例或官方评分。
- 代码仓库：`GITHUB_URL.txt`（`https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-nanopubs`）。
