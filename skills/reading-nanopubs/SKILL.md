---
name: reading-nanopubs
description: "从论文材料抽取原子化声明、逐字证据偏移与可验证纳米出版物；内置标准库 PDF 文本层解析，可从输入字段、任务问题句或输入同目录 task.md 抽取问题并给出逐字抽取式答案与证据偏移；支持规则抽取与人机协同策展（candidates/curate）、多输入与输出契约兼容，离线运行、自检、基准评测与诚实降级。Use when the task asks to read a paper, extract atomic claims or nanopublications, answer questions from provided paper materials, or verify verbatim evidence offsets."
---

# reading-nanopubs（v3.8.0）

仅用 Python 3.8+ 标准库，离线确定性：把论文段落拆成可逐条核对的原子 claim，绑定逐字证据偏移（半开区间 `text[start:end]==snippet`），导出 assertion/provenance/publication_info 结构的 Nanopublication，并在 `change_log` 中逐步记录本次处理的输入解析、抽取/策展、去重、契约回填与导出决定；既可用启发式规则一键抽取（`run`），也支持 Agent 审阅候选、修订断言后由本技能确定性绑定原文（`candidates` → `curate`）。v3.7.0 起：标准库 PDF 文本层解析器（页树/Flate 与预测器/ObjStm/ToUnicode 与 Differences/Form XObject/多栏行段重建/断词合并/页眉页脚去除）、问题抽取与逐字抽取式问答（`questions`/`answers`，不生成不编造）、派生字段 `confidence_summary`/`identifiers`、深层嵌套文本兜底（`DEEP_TEXT_FALLBACK`）与 `config.json` 阈值配置。v3.8.0 新增：自动读取与输入同目录的 `task.md`/`task.txt`（case 未提供任务文本或显式问题时，用作 `task` 与问题行兜底，记 `ingestion.task_source` 与 `TASK_MD_FALLBACK`(info)，问题来源 `task_md`）；显式问题支持嵌套字段查找与 Markdown 编号/强调清洗（`gq_clean`）；被动因果句（be 助动词 + 可选副词 + `attributed/ascribed/credited to`、`due to`、`owing to`、`because of`、`caused by`）交换主语与宾语，使因果方向为“原因→结果”。失败也留诚实 `result.json`，禁止编造。

## 1. 沙箱约定（先读）
- `SKILL_DIR` 为加载目录（官方 `/skills/weekly-skill`）；`python3 -B "$SKILL_DIR/scripts/nanopubs.py" ...` 在任意目录可运行（容器内若只有 `python` 命令则替换为 `python`）。先读 `/input/case.json` 与 `/input/task.md`；脚本也会在 case 未提供任务文本或显式问题时自动读取输入同目录的 `task.md`/`task.txt`（`TASK_MD_FALLBACK`）；存在 `environment/resources.yaml` 时按相对路径查其声明目录（`/input/environment/` 等）；`/input` 只读。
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
1. **规则抽取（`run`，默认）**：分句 → 从句拆分 → 关系/主语/宾语/否定/qualifier/置信度启发式；适合快速得到完整结构。被动因果句（如 was attributed to、was mainly due to、was caused by）按“原因→结果”方向导出主语与宾语。
2. **人机协同策展（推荐追求质量时，`candidates` → `curate` → `verify`）**：
   - `candidates /input/case.json -o /app/work/candidates.json` 输出自动抽取的紧凑候选（`paragraph_id, char_start, char_end, quote, text, subject, relation, object, negation, evidence_type, qualifiers, split_kind, subject_inherited, confidence`）、段落原文与 `how_to_curate` 指导。候选 JSON 的 `claims` 列表**本身就是一个合法策展文件**：可直接复制为 `/app/work/curation.json`，删除/改写不可信项后再 `curate --include-auto` 补回未覆盖区间的自动候选。
   - Agent/人工在 `/app/work/curation.json` 写 claim 列表（或 `{claims: [...], include_auto: true}`）：保留/修正 subject、relation、object，拆分或合并，删除错误项，补入漏掉的原子断言。每项必须有 `quote`（原文逐字，或忽略大小写/弯引号/连字符/空白差异后由技能回填原文切片；可用 `...`/`…` 省略号跳过句中不连续片段，绑定后 `matched=ellipsis`、`snippet` 仍为连续逐字切片）；`text` 缺省等于 quote。
   - `curate /input/case.json /app/work/curation.json -o /app/output/result.json --include-auto`：确定性绑定 quote 到段落（精确/规范化/省略号匹配、按 quote 修复错误 paragraph_id）、校验 17 词表与别名、检测增减方向线索冲突、计算 qualifier 偏移、检查重述的数值支持与文字重叠、去重、生成完整结果（claims、nanopublications、evidence_index、checks、uncertainties、summary、questions、answers、confidence_summary、identifiers、change_log、run），可把未与已策展证据重叠的自动候选补回（`extraction_method=auto-fill 3.7.0`）。
   - 推荐顺序：`run` 先落一份结果 → `candidates` 审阅 → 编辑 `curation.json` → `curate --include-auto` → `verify` 确认 `ok=true`；时间不足时至少保证 `run` 的诚实结果已写入 `/app/output/result.json`。
   - 信任边界：Agent 只提供自然语言断言与 quote；偏移、原文切片、nanopub_id、去重与结构由本技能确定性生成，找不到 quote 的项会被拒绝并记 `CURATION_CLAIM_REJECTED`(warn)，策展文件不可用时回退自动抽取并记 `CURATION_INPUT_ERROR`(warn)。
   - 最小流程与示例（虚构）见 `references/example.md`，可复制的策展文件见 `assets/curation-example.json`；字段与代码见 `references/schema.md`，绑定规则见 `references/rules.md` §1.12。

## 4. 输入兼容
- 支持 case/workorder 及 case/input/data/workorder/payload/request/case_data/record/submission 包装；支持深层嵌套的 `case_id/caseId/task_id`、任务描述、契约与元数据（在 `meta/metadata/context/task_info/source` 等包装内也能找到）；`paragraphs` 可为字符串、字符串数组或 `{id,page,section,text}` 对象数组（顶层字符串直接作为一段文本）。
- 文本键：paragraphs、passages、blocks、materials、pages、page_texts、sections、documents、corpus、chunks、article、article_text、body_text、main_text、text_blocks、abstracts、excerpts、raw_text、paper_text、texts、content_blocks、reading_material、full_text/text/body/abstract_text/abstract、content/manuscript/fulltext/material_text/body/paper_content/document_text/source_text_body 等；页码来自 page、form feed 或 `Page N`/`[page N]`/`--- page N ---`。若以上键都没有命中，会在不进入任务/契约/问题/元数据字段的前提下，兜底读取深层嵌套对象中的长文本值（≥40 字符，最多 40 段/深度 5）作为段落，并记 `DEEP_TEXT_FALLBACK`(info) 与 `ingestion.deep_text_fields`。
- 问题输入：`questions`/`question_list`/`question_items`/`question_set`/`queries`/`evaluation_questions`/`query_list`（字符串或 `{question, id}` 对象；顶层缺失时在不超过 4 层的嵌套对象中查找同名键，跳过 output_contract/rubric 等契约与评分键）、顶层单数 `question`；仍未提供时从 `task`/任务说明（以及输入同目录的 `task.md`/`task.txt`，来源记 `task_md`）中带疑问线索（`?`/`？`/什么/哪些/如何/是否/多少/为何/为什么…）且长度 6–300 的行提取，跳过 Markdown 表格行/标题/引用/代码围栏/URL 行并清洗编号、`Q1.` 前缀与强调符号，输出 `[{question_id: Q001..., question, source: explicit|task_lines|task_md}]`。任务文本缺失时同样回退到同目录 `task.md`/`task.txt`（`ingestion.task_source`、`TASK_MD_FALLBACK`(info)，上限 4000 字符）。
- 元数据别名：article_title/paper_name/document_title、author_list/author_names/byline（作者可为字符串、字符串数组或 `{name/full_name/given+family}` 对象数组）、year_published/issued/publication_date、journal_name/journal_title/publication_title/booktitle/proceedings、pmid/pmcid/arxiv_id/arxiv、嵌套 `identifiers/ids/external_ids` 等（详见 `references/contract.md`）。
- 外部材料 files/materials_files/corpus_files/attachments/resources 支持字符串、对象与 `{名: 内容/路径}` dict，`materials_dir/corpus_dir/input_dir` 可递归加载；相对路径查 case 目录、`environment/`、当前目录；支持 txt/md/rst/tex、html、json、csv/tsv、pdf。若输入未声明任何文本材料，会自动发现 case 目录、`materials/`、`input/`、`environment/`、`resources/`、`files/`、`data/`、`attachments/`（含子目录，最多 20 个）中的文本/PDF，并解析 `environment/resources.yaml`（或 `resources.yaml`）中声明的 `.pdf/.txt/.md/.json` 等文件（跳过 case.json、task.md、readme.md、resources.yaml 与隐藏文件）并记 `MATERIALS_AUTO_DISCOVERED`(info) 与 `ingestion.discovered_files`。
- PDF 文本层解析（v3.7.0 起内置 `scripts/nano_pdf.py`）：对象扫描（含 `/ObjStm` 压缩对象流）→ 流过滤器（Flate/ASCIIHex/ASCII85/RunLength 与 PNG/TIFF 预测器）→ 页树 Catalog→Pages→Kids→Page（继承 Resources）与 Form XObject 递归（深度 <3）→ 字体解码（ToUnicode 的 bfchar/bfrange/codespacerange、`/Encoding /Differences` 字形名、WinAnsi/MacRoman/Latin-1、Type0 双字节宽度）→ 内容流状态机（BT/ET/Tf/Tm/Td/TD/T*/TL/Tc/Tw/Tz/Tj/'/"/TJ/Do）→ 行段重建（按 x/y 间隙补空格、按 y 容差分行、按行距/缩进/标题字号分段、跨行断词合并且保留连字复合词与破折号）→ 去除跨页重复页眉页脚（≥3 页且出现 ≥60%）→ 页间以 `\f` 分隔；上限 300 页/3000 流/单流 8MB/总解码 64MB。解析失败或文本质量不足时回退旧版 500 流/2MB 流扫描，并保留可选 `pdftotext` 后备（若本机存在）；扫描件无文本层记 `NEEDS_TEXT_EXTRACTION` 并诚实降级，不伪造正文（沙箱若提供 OCR 工具，可先 OCR 成文本再作为 paragraphs 输入，偏移仍由本技能在规范化段落上计算）。
- 超长文本预算 60,000 字符、最多 400 条 claim、结果上限 1.2MB（超出二分截断并记 `MATERIAL_TRUNCATED`/`CLAIM_LIMIT_REACHED`）；超长段按句切分记 `LONG_PARAGRAPH_SPLIT`。

## 5. 契约与输出
- `output_contract` 兼容 dict、字符串/对象数组、JSON Schema（properties/required/$schema/oneOf/anyOf）、Markdown 表格、围栏 JSON 文本、`key: 说明` 文本、仅 `required` 列表或无 `properties` 的字段表；契约值若是文件名/路径（如 `contract.json` 或 `{path: ...}`），会在 case 目录、`environment/` 等位置读取该文件；`output_contract` 键也可用 output_spec/required_fields/contract/output_contract_file/output_fields 等别名。字段名映射到 canonical 并回填顶层（如 statement/statements/findings/results/assertions/triples/声明→claims、evidence/evidences/quotes/证据→evidence_index、source/references/citations→sources、run_status→status、caveats/limitations→uncertainties、stats/statistics→summary、changelog/change_records/变更记录→change_log、questions/问题→questions、answers/qa/答案→answers、confidence_summary/置信度汇总→confidence_summary、identifiers/标识符→identifiers），未识别为 null 且 `present=false`（此时 `note` 提示：保留在 output_contract 中，主要结果在 claims/nanopublications；可用证据定位后在自定义字段中诚实补充，但不得编造）；`output_contract_fields` 记录 mapped_to/present/note。带 `_id`/`_ids`/`_count`/`_counts`/`_note`/`_label`/`_hint`/`_example`/`_comment`/`_description` 等后缀的字段名不参与子串别名回填（如 `confidence_note`、`answer_ids`、`question_count` 保持 null/`present=false`）。
- Canonical 顶层：case_id、status（success|partial|cannot_determine|failed）、task、output_contract、paper、paragraphs、claims、nanopublications、evidence_index、sources、duplicate_groups、uncertainties、checks、summary、questions、answers、confidence_summary、identifiers、output_contract_fields、change_log、ingestion、run；输入中未识别的自定义字段原样保留。
- `change_log`：确定性步骤记录数组，`{change_id: CH001..., stage, action, detail}`，覆盖 input（解析/跳过材料/自动发现）、split、extract 或 curate（绑定/拒绝/补入/回退）、dedup、cap、check、contract（字段回填）、answer（问答统计）与 export（最终状态）；相同输入逐字节一致，`verify` 会校验其形状。
- claim 字段：claim_id、nanopub_id、text、subject、relation（17 受控词表）、relation_group、object、negation、qualifiers、evidence、evidence_type（direct|indirect）、hedges、split_kind、subject_inherited、context_span、confidence{level,basis}、checks、extraction_method；策展 claim 另有 `curation{quote, matched, paragraph_repaired, relation_source, text_mode, rationale}`。证据偏移满足 `paragraph.text[char_start:char_end]==snippet`。
- nanopublication 字段：id、assertion（claim 投影）、provenance（source+evidence+locator）、publication_info（created=null，确定性）、confidence、checks；重复 claim 记入 duplicate_groups 并标 DUPLICATE_CLAIM。完整字段字典与代码表见 `references/schema.md`。

## 5.1 问答（questions / answers，v3.7.0）
- 问题来自输入字段（显式 `questions` 等，含嵌套显式字段）、任务说明中的疑问句行，或输入同目录 `task.md`/`task.txt` 的疑问句行（仅当 case 未提供任务文本或显式问题时，来源 `task_md`）；每条回答（`A001...`）只做**抽取式**回答：从规范化段落中挑选与问题词项重合度最高的一句话，`answer` 逐字等于该句，`evidence[0].char_start/char_end` 为相对该段落的半开偏移且满足 `paragraph.text[start:end]==snippet==answer`，绝不改写或编造。
- 词项归一化：英文小写、去停用词并做轻量词干（复数/`-ing`/`-ed`/`-ly`/词尾 `e`），中文按单字去虚词；`term_coverage = 命中词项数 / 问题词项数`。当最佳句覆盖度 ≥ `answer_min_coverage`（默认 0.5，可在包根 `config.json` 的 `defaults` 中调整）时 `status=answered`，否则 `status=not_reported`、`answer=null`、`evidence=[]` 并追加 `QUESTION_NOT_REPORTED`(info) 不确定项。
- 回答字段：answer_id、question_id、question、status（answered|not_reported）、answer、answer_type（number|cause|method|comparison|extract，由问句线索判定）、evidence[{paragraph_id,page,section,char_start,char_end,snippet,sentence_index,claim_id,linked_claim_ids}]（同句内有证据偏移的 claim 自动关联）、matched_terms、term_coverage、confidence{level,basis}（high：全覆盖且有 claim 关联；medium：覆盖 ≥0.75；low：其余或未回答）、note。
- 派生字段：`confidence_summary`（claims/answers 的 high/medium/low 计数、basis 前缀计数、`note` 注明启发式非校准概率、`method_version`）；`identifiers`（source_id、title、doi、url、paper_identifier、claim_ids、nanopub_ids、answer_ids）。未提供问题时 `questions=[]`、`answers=[]`、计数为 0，字段始终存在。
- 配置：包根 `config.json` 的 `defaults.max_questions`（默认 40）限制回答问题数，`defaults.answer_min_coverage`（默认 0.5）为回答阈值；缺失/非法配置时回退默认值。`fixed_caps` 仅作常量说明。

## 6. 异常与降级
- `run`/`curate` 遇输入缺失、非 UTF-8、非法 JSON、顶层类型错误或抽取异常：stderr 输出 `error:`，仍写完整诚实结果（status=cannot_determine、claims=[]、保留可用 case_id/paper/task/output_contract 并回填、uncertainties 含 INPUT_ERROR/INTERNAL_ERROR、ingestion.fallback=true、change_log 记录 fallback 与 honest_empty_result），退出 0；极端情况由最小兜底 `gff` 保证同结构写出。`curate` 仅策展文件不可用时回退自动抽取（`CURATION_INPUT_ERROR`、`run.mode=curation-fallback-auto`、`change_log` 记 curation_fallback）。
- 无文本记 `NO_TEXT_MATERIAL` 并 cannot_determine；来源缺失（title/authors/year 为 warn，其余为 info）记 `SOURCE_FIELD_MISSING` 并 partial。策展项被拒绝（`CURATION_CLAIM_REJECTED`）、关系方向冲突（`RELATION_CUE_CONFLICT`）或策展回退同样记 warn 并降为 partial；补充 claim 必须能在输入中逐字复核并给出精确偏移，否则保留诚实状态并说明限制。
- 断言找不到支撑片段：策展项被拒或规则抽取记 `CLAIM_NOT_VERBATIM`/`EMPTY_EVIDENCE`/`EVIDENCE_NOT_AT_OFFSETS`；断言与证据冲突（数值不在证据内）记 `NUMBER_UNSUPPORTED`(warn)；声明方向与文本线索相反记 `RELATION_CUE_CONFLICT`(warn)；字段缺失保留 null 并列出 `missing_fields`；扫描 PDF 记 `NEEDS_TEXT_EXTRACTION`；跨图表的证据只能引用可定位的正文/图表文字片段，无法定位时不生成 claim。

## 7. 自检、对比与基准
- `verify /input/case.json /app/output/result.json` 重算核对 schema（含 output_contract 与 change_log 必需键）、case_id、计数、偏移、契约字段、summary、`change_log` 形状（`CHANGE_LOG_INVALID`）、`sources[0].source_id` 与 `paper.source_id` 一致（`SOURCE_ID_MISMATCH`）、nanopub 结构（assertion/provenance/publication_info/source_id）、置信度依据、qualifier 偏移与 evidence_index 回读；v3.7.0 另核对 questions/answers/confidence_summary/identifiers：`ANSWERS_MISSING`、`ANSWERS_INVALID`（非数组/条目非对象/answer_id 缺失或重复/status 非法）、`ANSWER_EVIDENCE_MISSING`、`ANSWER_EVIDENCE_ROUNDTRIP_FAILED`（回读不符）、`ANSWER_TEXT_UNSUPPORTED`（answer 不在证据/段落中逐字出现）、`QUESTIONS_INVALID`、`CONFIDENCE_SUMMARY_MISSING/INVALID/MISMATCH`、`IDENTIFIERS_MISSING/INVALID/MISMATCH`；对 `run.mode` 以 `curated` 开头的结果改做策展一致性检查（`CURATION_QUOTE_MISMATCH`、`CURATION_FLAG_MISSING`、`NANOPUB_ID_MISMATCH`，其中 quote 允许 exact/normalized/ellipsis）而不要求与规则重算一致；发现问题输出 `ok=false` 与 `problems` 并仍退出 0。
- `compare <case> <result> [-o comparison.json]` 与本技能内置的朴素基线（一段一 claim、无拆分、无 qualifier）在同一输入上对比；`demo <dir>` 产出虚构样例全套报告；`benchmark` 运行 `assets/benchmark-case.json`（20 条断言）并核对 `assets/benchmark-expected.json` 的 11 题答案。
- 详见 `references/example.md`（最小调用示例与策展流程）、`references/benchmark.md`（基准设计、指标定义与测试结果）、`references/rules.md`（抽取与策展规则、关系词表）、`references/limits.md`（适用边界与维护）。

## 8. 资产与声明
- 脚本：`scripts/nanopubs.py`（CLI/verify/compare/demo/benchmark）、`scripts/nano_io.py`（输入/材料/PDF 接入、契约、配置）、`scripts/nano_pdf.py`（标准库 PDF 文本层解析）、`scripts/nano_core.py`（抽取/策展/问答/导出）；包根 `config.json`（QA 阈值与常量说明）。
- `assets/sample-case.json` + `sample-expected.json`（虚构 demo，14 条 claim）；`assets/curation-example.json`（虚构策展示例，5 条 claim 全绑定成功）；`assets/benchmark-case.json` + `benchmark-expected.json`（虚构基准，20 条 claim + 11 题答案）；均为自造合成数据，不代表真实论文、官方用例或官方评分。
- 代码仓库：`GITHUB_URL.txt`（`https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-nanopubs`）。
