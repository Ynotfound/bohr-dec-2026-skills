---
name: search-quality
description: "文献研究质量评价：对给定科研问题与候选文献做可追溯检索、筛选、排序和量表驱动质量评价，逐条输出维度-判断-证据-等级、偏倚领域判定与遗漏说明，证据不足时弃权。Use for traceable literature screening, rubric-based quality appraisal, sentence-level evidence anchoring, risk-of-bias domains, abstention when evidence is missing, and structured result.json delivery."
---

# Search Quality · 可追溯文献检索与质量评价

把一次文献调研做成可复核的账本：候选如何排序与取舍、每个维度判断对应哪一句原文、哪些内容因证据不足而弃权、哪些文献或字段缺失。优先遵守本次 `/input/case.json`、`/input/task.md` 与 `output_contract` 的实际要求；材料是唯一事实依据，不补造文献、元数据、全文或引用。以下脚本只依赖 Python 3.10+ 标准库，离线、确定性、UTF-8。

## 1. 先读真实输入

1. 打开 `/input/task.md`、`/input/case.json`，列出其中每个键：`case_id`、研究问题/检索范围、候选文献或文档列表、纳入/排除标准、`output_contract` 要求的字段、资源目录（如 `/input/` 下的文本或 PDF）。
2. 读 `environment/resources.yaml`（若存在）确认可用工具。脚本对文本/JSON 直接解析；候选 `file` / `pdf_path` 指向的 `.pdf` 或输入目录（根目录及两级子目录）里的 `.pdf` 优先用标准库做结构化最佳努力抽取：按 `/Catalog`→`/Pages`→`/Kids` 页树输出 `[[page N]]` 页标记并按常见章节标题插入 `# Section`，解析对象与 ObjStm、FlateDecode 流、`/Font` 资源与 `/ToUnicode` CMap（bfchar/bfrange），只在 `Tj`/`TJ`/`'`/`"` 等文本操作符处取字符串并做乱码/可打印质量门控；内置解析不足时再尝试本地 `pdftotext`（若环境可用）和同名 `.txt`/`.md` 等伴随文本（记 `pdf_text_extracted_from_sibling`）；失败、过短或扫描件时保留原可得性并写入 `notes`，需要更高质量时先用环境工具转换（目录扫描时单个 PDF 上限 25MB，其它文本/JSON 上限 400KB，超限记 `skipped_large_file`）。全文不可得时保留 `abstract_only` / `metadata_only` / `restricted` 事实，不猜测正文。
3. 识别候选结构：`candidates`、`records`、`documents`、`papers`、`works` 等列表（可位于 `input`/`task`/`materials` 等嵌套容器内），或嵌套在来源响应里的记录（如 Crossref `message.items`、EuropePMC `resultList.result`、以键为 ID 的 ESummary 映射，自动归并为 `candidate_source:nested_record_scan`）；PubMed `articleids`（doi/pmc/pubmed）会回填 DOI/PMCID/PMID；Crossref/EuropePMC/通用字段别名与 JATS/HTML 标记清洗在 `sq_io` 统一处理；`is_fixture`/`synthetic*` 等输入夹具标记原样保留在 `identifiers`，不当作答案。目录输入时扫描文本、`.json` 记录（Crossref/EuropePMC/通用列表）与 `.pdf`，跳过 `reference_graph.json`、`import_state.json`、`*workflow*`、`*queries*`、`*rubric*`、`*iteration*` 等索引/状态文件并写明 `notes`。
4. 输入若含检查点清单（`rubric`、`quality_rubric`、`rubric_items`、`quality_checklist`、`own16rubric` 等，可嵌套在 `input`/`task` 内，或来自输入目录/两级子目录的 `own16rubric.json`、`*rubric*.json`、`*checklist*.json` 或编号列表 `.md`，也支持“维度→条目列表”的字典写法并自动展开），脚本按输入条目的 id/维度/问题/关键词评；未给 `keywords` 的条目从问题文本派生词面线索（英文词附词干变体，中文问题经内置双语词表扩展到英文线索并结合筛选后的中文二元组；显式中文关键词同样扩展英文线索）并标 `cue_source: derived`，需人工确认。输入若含 `queries`、`query_log`、`search_log`、`iterations`、`import_state`、`reference_graph`、`*workflow*`、`*quality_workflow*` 等查询/引用图/导入状态（顶层、嵌套容器或伴随文件），脚本原样回显到 `query_log` / `tracking`，不伪造额外迭代；输入引用图会被解析为 `references` 条目与 `reference_graph` 边（`origin: input_reference_graph`，`applied=false`），只在输入语料内匹配，不新增外部引用。
5. 先跑 `inspect` 看脚本实际读到了什么，再跑 `run`。尽早把如实结果写到 `/app/output/result.json`，再逐步补充。

## 2. 映射到工具

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/sq_cli.py" inspect /input/case.json
python3 -B "$S/scripts/sq_cli.py" run /input/case.json /app/work/sq-out --input-dir /input
python3 -B "$S/scripts/sq_cli.py" verify /input/case.json /app/work/sq-out/result.json
python3 -B "$S/scripts/sq_cli.py" baseline /input/case.json /app/work/sq-baseline --input-dir /input
python3 -B "$S/scripts/sq_cli.py" demo /app/work/sq-demo
```

普通环境把 `S` 指向本 Skill 目录。`run` 产出：`result.json`（主交付，含全部契约字段与 `case_id`）、`screening.json`、`evaluations.json`、`verify.json`。把 `result.json` 复制或适配为 `/app/output/result.json`。

- `sq_io.py`：容错读取 JSON/文本（BOM、换行）、Crossref/EuropePMC/PubMed/通用字段别名（含 `document_id`/`item_id`/`source_id`、`extracted_text`/`plain_text`/`text_content` 等）与 JATS/HTML 标记清洗、结构化 PDF 抽取（按页树输出 `[[page N]]` 并识别常见章节标题、ObjStm、Flate、ToUnicode CMap、文本操作符门控与乱码过滤；解析不足时回退本地 `pdftotext` 与同名伴随文本）、目录扫描（根目录及两级子目录：文本/记录 JSON/PDF，跳过已有可解析 PDF 的同名文本，单个 PDF 上限 25MB）、伴随文件加载（workflow/rubric/contract，两级子目录，含维度→条目列表 rubric、`result.json`/`result` 单键与 JSON Schema `properties` 契约包装）、候选归一化（`passages`/`pages`/`sections` 等正文结构）与嵌套键 ID 注入、按 `# Section`、`[[page N]]`、`[p.N]` 等标记切块。
- `sq_rules.py`：文献类型识别，通用检查点加 RCT/队列/病例对照/横断面/系统评价/质性/诊断试验特有检查点，阈值与弃权规则；总体等级附 `dimension_counts`，偏倚领域优先采用检查点声明的 `bias_domain`（否则用内置映射），附最差检查点、finding 与证据引句/逐检查点明细。
- `sq_locate.py`：句子级证据定位（句末标点后跟空格/换行均可切句），返回原文引句、block/page/section、句号与哈希；命中先做否定语境检查，前置/后置否定（`not randomized`、`was not reported`、`未设盲` 等）不计命中，`no conflict of interest` 等披露句保留，含否定的严重风险线索整体命中。
- `sq_search.py`：查询词抽取（中文查询另用内置双语词表扩展英文检索词，扩展后仍零重叠时转 `borderline_review` 并记 `cross_language_low_overlap`）、字段加权排序、去重（保留者可从重复记录补齐缺失元数据并重算分数）、年限与排除标准过滤、遗漏与冲突说明、引用图链接（候选参考文献 + 输入引用图，只用输入记录内的 ID/DOI/标题匹配，不联网抓取）、朴素基线。
- `sq_eval.py`：逐检查点判定（内置量表或输入检查点清单）、偏倚领域汇总、总体等级聚合、四类评价维度（研究设计与样本/测量分析与报告/偏倚风险/证据充分性）、人工复核队列 `review_queue`、弃权与不确定性。
- `sq_verify.py`：独立复算并核对引句是否真在来源位置、等级是否与阈值一致、契约字段与计数是否齐全。
- `sq_cli.py`：命令入口、契约字段回填（原生字段优先；支持包装对象与元数据键过滤；`review_queue`/`scope_limits`/`rubric`/`appraisal_dimensions` 映射）、`ranking` / `query_log` / `references` / `tracking` / `rubric` / `scope_limits` 派生字段，以及失败时写出如实的最小 `result.json`。

## 3. 评价流程

1. **检索与筛选**：脚本从研究问题抽取英文词与中文二元组（中文查询另用内置双语词表扩展英文检索词；扩展后仍零重叠的中文查询转 `borderline_review` 并记 `cross_language_low_overlap`，不静默排除），对标题(4)、关键词(3)、摘要(2)、正文(1)加权匹配；按 DOI/标题去重并保留信息更全的记录，保留者缺失的摘要/期刊/作者/关键词等可由重复记录补齐并标注 `metadata_enriched_from_duplicate_record`；超年限、命中排除词、无重叠、缺元数据分别给出原因码，全部进入 `omissions`，不悄悄丢弃。
2. **类型与适用量表**：优先采用输入声明的设计类型，否则按标题/摘要/正文线索判定，仍不确定记为 `unclear` 并只跑通用量表。
3. **逐检查点判断**（[量表](references/rubric.md)；输入给了检查点清单时改用输入条目，按其维度/偏倚领域归并）：在全文块中按证据优先顺序匹配，并做否定语境检查（前置/后置否定不计命中，`no conflict of interest` 等披露句保留，`no control group`/`not randomized` 等含否定风险线索整体命中）。有正向证据且无风险线索为 `reported / low_concern`；有风险线索为 `reported_with_concern`，若线索标记 `high:` 则 `high_concern`；全文可读但完全没有报告为 `not_reported / unclear`；只有摘要或元数据时一律 `insufficient_evidence / insufficient` 并弃权，不推定为合格或不合格。
4. **偏倚领域**：按选择、实施与检测、失访、报告、资助、其他归并各领域最差等级，区分 `明确存在` / `可能存在` / `未见迹象` / `证据不足`，并给出 `worst_checkpoint_id`、`finding`、`evidence_quotes` 与 `checkpoint_details`；每篇另汇总 4 个评价维度（`research_design`、`measurement_and_analysis`、`bias_risk`、`evidence_sufficiency`）。
5. **总体等级**：按 [规则表与阈值](references/rubric.md) 由各检查点计数加权得出，并在 `overall.rule_trace` 写出每一步理由；无全文或无可用检查点时直接 `insufficient_evidence`。
6. **遗漏、冲突与异常**：重复记录、同一标识对应不同标题/年份、缺摘要/年份/来源、受限全文、二进制源未解析、空候选集，都写入对应字段并影响 `status`，绝不伪造。
7. **人工复核队列**：`review_queue`（`H0001` 起）按优先级列出 `borderline_review`、冲突、高/中担忧、弃权与未报告检查点等需人工复核的条目及建议动作，不替代人工判断。

## 4. 输出契约

以 `/input/case.json` 的 `output_contract` 为准（[字段映射与示例](references/contract.md)）。`result.json` 固定包含：`case_id`、`status` 与 `status_detail`、`query`、`candidates`（含元数据、来源、排序、纳入/排除与理由）、`ranking`（与 `candidates` 同序的 rank/doc_id/score/decision/reason_codes）、`evaluations`（维度—判断—证据—等级、偏倚领域、总体等级与阈值轨迹）、`evidence_index`（所有证据锚点扁平索引）、`references`（候选参考文献与输入引用图条目的索引及语料内链接结果）、`omissions`、`conflicts`、`query_log`（检索词与查询来源，输入查询日志原样回显）、`tracking`（输入工作流/导入状态回显、`import_scope`、`workflow_executed=false`、`reference_graph_applied=false`、引用图）、`rubric`（量表概览与条目）、`appraisal_dimensions`（每篇四类评价维度）、`review_queue`（人工复核队列）、`scope_limits`（无实时覆盖/查新/编造全文或引用的显式边界声明）、`search_summary`、`eval_counts`、`uncertainty`、`run_meta`、`contract_fill`。

- 原契约的每个字段名都会出现在顶层；能对应到本流程的填入实际内容，不能对应的写 `{"status": "not_produced", "reason": ...}`，不编造。
- 契约可为字符串列表、字段说明字典、含 `fields`/`required_fields`/`output_fields`/`required`/`must_include` 的包装对象、JSON Schema 的 `properties`（或 `schema_fields`）对象，或单键包装（如 `result.json`/`result`/`output` 映射到字段列表或字典），元数据键（`version`、`notes`、`description`、`schema`、`title` 等）不作为契约字段（JSON Schema `properties` 内的键全部保留为字段名）。
- 若隐藏案例的契约字段语义不同，先保留脚本结果，再按 `task.md` 用你自己的推理补充字段，并同步更新 `contract_fill` 与 `uncertainty`；不得删除原字段或改动 `case_id`。
- 状态取值：`complete`、`partial`、`empty_no_candidates`、`failed_input`（脚本对坏输入也写出如实的空壳 `result.json`：空候选/评价/引用、`input_failed` 不确定性、`self_check.ok=false`，并以退出码 2 与 `error/message` 报告；可按 `task.md` 继续补充字段，但不得编造内容或改写 `case_id`）。

## 5. 自查与收尾

1. 运行 `verify`，确认 `ok` 为真：每个引句能在所标文档、页码/章节、块内原文找到；`quote_sha256` 一致；等级与计数可按阈值复算；`candidates` 与 `evaluations` 的 `doc_id` 都来自输入；`ranking` 序号与候选顺序一致；`references` 的 `ref_id` 唯一、来源与解析目标都在输入内、`reference_count` 总和与索引条数相等；`query_log` 与 `tracking` 结构齐全；`scope_limits` 无越界声明、`import_state_applied`/`workflow_executed`/输入引用图 `applied` 均为 `false`；`rubric` 计数一致、`appraisal_dimensions` 覆盖全部评价文档、`review_queue` 条目 ID 唯一且引用文档来自输入。
2. 抽查至少一条低等级、一条弃权和一条排除记录，人工按 `block_id/page/section` 回到原文核对。
3. 复读最终 `/app/output/result.json`，核对 `case_id`、必需字段、JSON 合法性、UTF-8 无 BOM 与计数一致。
4. 在交付说明中区分：已完成、因缺证据弃权、因材料缺失未完成三部分。

## 6. 限制。

- 不联网：不能声称实时覆盖、查新或最新发表状态；排序只基于输入文本的词面匹配，不等价于系统检索。
- 文本为主：PDF 优先标准库结构化最佳努力抽取（支持 FlateDecode、ObjStm、ToUnicode CMap 与页树/页标记；页序与章节标题为启发式，可能误判；并对乱码做质量门控），内置解析不足时才尝试本地 `pdftotext`（若环境存在）与同名伴生文本；加密、无文本层/扫描件、缺少 CMap 的 CID 编码或图表仍会失败并记录，Word 等二进制仍需环境工具转换；扫描件、图表数值、补充材料可能缺失，一律记录为证据缺口。
- 量表为通用检查点集合，不替代同行评审、临床/政策决策或领域专用工具（如 Cochrane RoB 2、GRADE）的正式评分。
- 规则匹配基于词面线索，同义词或复杂表述可能漏检；否定语境只做启发式识别（同分句前置否定词/后置 not used 等），复杂双否定或长距离否定可能误判；`not_reported` 表示在已提供全文里未找到线索，不证明作者未做；有全文时请结合原文判断并修正检查点。中文查询仅用内置双语词表扩展，未收录领域词可能零重叠并转人工复核。输入检查点清单未给关键词时，线索词由条目文本派生（`cue_source: derived`；英文词附词干变体，中文问题/关键词经双语词表展开为英文线索并保留筛选后的中文二元组），仍仅为词面匹配，须人工核对。
- 引用图只链接输入记录里出现的参考文献与输入引用图边（按文档 ID、DOI 或标题），不抓取外部引文数据库，也不验证外部参考文献是否真实存在；输入工作流/迭代/质量流程与 organizer-local 增量导入状态只回显、不执行、不改写状态。
- 本包中 `assets/case_demo.json` 为虚构合成样例，输入中的 `is_fixture`/`synthetic*` 记录仅为输入夹具标注，所有数字只用于自测，不代表任何官方案例或评分。
