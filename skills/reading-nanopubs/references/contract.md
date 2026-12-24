# 运行契约（contract）

## 1. 沙箱路径与命令
- 代码目录：`SKILL_DIR`（官方 `/skills/weekly-skill`）；入口 `python3 -B "$SKILL_DIR/scripts/nanopubs.py" <cmd>`，仅依赖 Python 3.8+ 标准库，任意工作目录可运行。
- 默认输入 `/input/case.json`，默认输出 `/app/output/result.json`；草稿写 `/app/work`；`/input` 只读。零参数调用时若 `/input/case.json` 不存在，按 `/input/input.json`、`/input/data/case.json`、`/input/case/case.json`、`/app/input/case.json`、`case.json`、`/input/*.json` 顺序自动解析默认输入；显式 `--input` 不做替换。容器内若无 `python3` 命令可用 `python`。
- 零参数或仅 `--input/--output` 即 `run`：零参数读默认输入、写默认输出；显式参数且无 `-o` 打印 stdout；`-o PATH` 写文件。写文件失败时回退 stdout。
- 子命令：`inspect`（摘要）、`prepare`（规范化工作单）、`run`（抽取）、`candidates`（输出可编辑的自动候选 claim 列表）、`curate`（绑定策展文件并导出）、`verify`（重算核对）、`compare`（与朴素基线对比）、`demo <空目录>`（虚构样例全套产物）、`benchmark`（20 条断言题集）。
- `candidates [input] [-o FILE]`：stdout/文件输出 `{case_id, status, paragraphs[], claims[], how_to_curate[], fictional?}`；每条候选含 `paragraph_id, char_start, char_end, quote, text, subject, relation, object, negation, evidence_type, qualifiers[{type,text}], split_kind, subject_inherited, confidence`。`claims` 列表可直接保存为策展文件供 `curate` 使用。
- `curate [input] [claims] [-c FILE] [--include-auto] [-o FILE]`：默认输入 `/input/case.json`、默认策展文件 `/app/work/curation.json`、零参数默认写 `/app/output/result.json`；显式参数且无 `-o` 打印 stdout。策展文件为 claim 列表，或 `{claims|assertions|items|edits|curated_claims|statements: [...], include_auto?: bool}`；字段别名与绑定规则见 `references/rules.md` §1.12 与 `references/example.md`。策展文件缺失/非法 JSON/结构错误：stderr 单行 `error:`，回退确定性自动抽取，追加 `CURATION_INPUT_ERROR`(warn)，`run.mode=curation-fallback-auto`，`change_log` 记 `curation_fallback`，status 至少为 `partial`，退出 0。
- 退出语义：所有子命令、未知参数与异常路径一律退出 0；stderr 只打印单行 `error:` 摘要，绝不输出 traceback。`verify` 的结论在 stdout JSON 的 `ok`/`problems`（`ok=false` 仍退出 0）。
- stdout 上限 120KB：超过时把完整结果写 `/app/work/result.json` 并只打印摘要 JSON（`ok=true`、`truncated_stdout=true`、`status`、`claims`、`note`）。

## 2. 输入兼容
- 包装键：case/input/data/workorder/payload/request/case_data/case_info/record/entry/params/submission；`workorder` 输入可直接重放。`case_id/caseId/task_id/case_key`、任务描述、契约与元数据也支持在深层 `meta/metadata/context/task_info/source` 等包装中查找；顶层字符串输入视作单段正文。
- 文本键（优先级见代码 gE 列表）：paragraphs、passages、blocks、materials、pages、page_texts、sections、documents、corpus、chunks、article、article_text、body_text、main_text、text_blocks、abstracts、excerpts、excerpt、source_text、raw_text、paper_text、input_text、texts、content_blocks、reading_material、full_text/text/body/abstract_text/abstract，以及 content、manuscript、fulltext、material_text、materials_text、text_body、body、paper_content、document_text、main_content、article_body、source_text_body。元素可为字符串或 `{id,page,section,text}`；段落文本做空白折叠（`collapse_whitespace`），证据偏移相对规范化后的段落文本。若以上标准键均未命中，会在跳过任务/契约/问题/元数据字段（task、output_contract、questions、answers、paper、notes、instructions 等）后递归收集嵌套对象中的长文本（≥40 字符、最多 40 段、深度 ≤5）作为段落，记 `DEEP_TEXT_FALLBACK`(info) 与 `ingestion.deep_text_fields`；不会把任务说明或预设答案当成正文。
- 问题输入（v3.7.0）：`questions/question_list/question_items/question_set/queries/evaluation_questions/query_list`（字符串或对象数组），或顶层 `question`；缺失时从 `task` 中带疑问线索且长度 6–300 的行提取，记 `questions`（见 schema.md §18）。问题仅用于抽取式检索，不作为证据。
- 页码：`page` 字段、form feed 分页或 `Page N` / `[page N]` / `--- page N ---` 标记。
- 元数据别名：title/paper_title/article_title/paper_name/document_title、authors/author/creators/author_list/author_names/byline（作者可为字符串、字符串数组、`{名: ...}` 或 `{name/full_name/display_name/given+family}` 对象数组）、year/publication_year/pub_year/date/published_year/publication_date/published/year_published/issued、doi、venue/journal/container_title/journal_name/publication_title/booktitle/proceedings/journal_title、version/edition/revision、url/link/source_url、identifier/paper_id/pmid/pmcid/arxiv/arxiv_id；嵌套 `identifiers/ids/external_ids` 会合并到对应字段。
- 外部材料：`files/materials_files/corpus_files/attachments/resources`，条目可为路径字符串、`{path/file/filename}` 对象或 `{名: 内容/路径}` dict；`materials_dir/corpus_dir/input_dir` 可递归加载；相对路径查 case 目录、`environment/`、当前目录；支持 txt/md/rst/tex、html、json、csv/tsv、pdf。若输入未声明任何文本材料，`run`/`candidates`/`curate` 会自动发现 case 所在目录（深度 1）以及 `materials/`、`input/`、`environment/`、`resources/`、`files/`、`data/`、`attachments/`（深度 2，最多 20 个）中的文本/PDF 文件，并扫描 `environment/resources.yaml`（或 `resources.yaml`）中出现的 `.pdf/.txt/.md/.markdown/.rst/.tex/.html/.json/.csv/.tsv` 路径（跳过 case.json、task.md、task.txt、readme.md、resources.yaml、resources.yml、skill.md、license、notice.md 与隐藏文件）；记 `MATERIALS_AUTO_DISCOVERED`(info) 与 `ingestion.discovered_files`。
- PDF 文本层（v3.7.0）：优先使用内置 `scripts/nano_pdf.py` 标准库解析器——扫描对象（含 `/ObjStm`）、Flate/ASCIIHex/ASCII85/RunLength 与预测器、Catalog→Pages→Kids→Page 与 Form XObject、ToUnicode 与 `/Encoding /Differences`/基础编码字体、内容流状态机（Tj/TJ/`'`/`"`/Do）、按几何位置重建行与段落、断词合并、跨页重复页眉页脚去除（≥3 页且 ≥60%），页间以 `\f` 分隔（由 `split_text_blocks` 赋页码）；上限 300 页/3000 流/单流 8MB/总解码 64MB。解析结果为空或质量不足（`pdf_text_clean` 不通过）时回退旧版 500 流/2MB 流扫描；若 PATH 中有 `pdftotext` 且标准库抽取质量不足，则调用 `pdftotext -layout -enc UTF-8` 作为可选后备（25 秒超时）。无文本层记 `NEEDS_TEXT_EXTRACTION`/`pdf_text_unavailable`，跳过记 `ingestion.skipped` 与 uncertainties，不伪造正文。
- 体量护栏：材料文本预算 60,000 字符、最多 4,000 段（超出记 `MATERIAL_TRUNCATED`）；单段超过 8,000 字符按句切分并记 `LONG_PARAGRAPH_SPLIT`；最多 400 条 claim；结果 JSON 上限 1.2MB，超出按二分截断保留前缀并追加 `CLAIM_LIMIT_REACHED`。

## 3. 输出契约（`output_contract`）
- 兼容 dict、字符串/对象数组、JSON Schema（properties/required/$schema/oneOf/anyOf/definitions）、仅 `required` 列表、无 `properties` 的字段表、Markdown 表格、围栏 JSON 代码块文本、标题/列表/`key: 说明` 文本；契约值可为文件路径（如 `contract.json` 或 `{file/path/...}`），会在 case 目录、`environment/`、`input/` 等位置读取并解析；`output_contract` 键支持 output_spec/required_fields/contract/output_contract_file/contract_file/output_spec_file/output_fields/deliverable_fields 别名。
- 别名映射 canonical 并回填顶层（见 `references/schema.md` 的契约别名表）；未识别字段置 null/空且 `present=false`。
- `output_contract_fields[name] = {mapped_to, present, note}`；已识别的 canonical 字段始终存在且类型稳定（list/dict/str/int/null 不互换）。v3.7.0 新增 canonical 字段 questions/answers/confidence_summary/identifiers 及其别名（见 schema.md §15）；带 `_id`/`_ids`/`_count`/`_counts` 或 `_note`/`_label`/`_description`/`_comment`/`_hint` 等后缀的字段不参与回填，保持 null 且 `present=false`。
- 输入中不属于已识别 schema 的自定义顶层字段原样保留（如 `fictional`、`note`、`question`）。
- 配置（v3.7.0）：包根 `config.json` 的 `defaults.max_questions` 与 `defaults.answer_min_coverage` 控制问答条数与覆盖阈值；缺失/非法时回退默认值 40 与 0.5，不影响确定性。

## 4. 异常与诚实降级
- 输入缺失、非 UTF-8、非法 JSON、顶层类型错误、抽取异常：stderr 单行 `error:`；仍写完整结果：`status="cannot_determine"`、`claims=[]`、保留可用 `case_id`/`paper`/`task`/`output_contract` 并回填、`uncertainties` 含 `INPUT_ERROR` 或 `INTERNAL_ERROR`、`ingestion.fallback=true`、`change_log` 记录 fallback 原因与 `honest_empty_result`；退出 0。
- 极端情况下最小兜底 `gff` 生成同结构结果（含全部必需键、`change_log` 与 `output_contract_fields`）。
- 无可用文本：`NO_TEXT_MATERIAL`，status=`cannot_determine`；缺少必需来源字段（title/authors/year）记 warn、可选字段记 info（`SOURCE_FIELD_MISSING`），status=`partial`；存在 error 级检查时 `failed`。
- 策展：被拒绝的策展项逐条记 `CURATION_CLAIM_REJECTED`(warn) 并写入 `ingestion.curation.rejected_items`，其余项继续；有拒绝项时 status=`partial`；全部被拒绝且无 `--include-auto` 时无 claim → `cannot_determine`。
- `verify` 对 `run.mode` 以 `curated` 开头的结果不要求与规则重算逐条一致，改为校验 curation.quote 与 snippet 的规范化一致性（`matched=ellipsis` 时按省略号切分后的各段须按顺序出现在 snippet 中）、matched 合法值（exact/normalized/ellipsis）、`run.curated=true`、以及 claim 内容与 `nanopub_id` 哈希一致（`CURATION_QUOTE_MISMATCH`、`CURATION_FLAG_MISSING`、`NANOPUB_ID_MISMATCH`）；其余结构、偏移、契约、nanopub、`change_log` 形状（`CHANGE_LOG_INVALID`）、`sources[0].source_id` 与 `paper.source_id` 一致（`SOURCE_ID_MISMATCH`）与回读检查相同。v3.7.0 起 `verify` 还核对 questions/answers/confidence_summary/identifiers（`ANSWERS_MISSING`/`ANSWERS_INVALID`/`ANSWER_EVIDENCE_MISSING`/`ANSWER_EVIDENCE_ROUNDTRIP_FAILED`/`ANSWER_TEXT_UNSUPPORTED`/`QUESTIONS_INVALID`/`CONFIDENCE_SUMMARY_*`/`IDENTIFIERS_*`）。fallback 诚实结果同样带空 questions/answers 与零计数的派生字段。

## 5. 确定性
- 无时间戳、无随机数、无网络；相同输入逐字节相同输出；`nanopublication.publication_info.created=null`；`change_log` 按固定流程确定性生成。
- 输出 UTF-8 无 BOM、LF 换行、`ensure_ascii=False`。
