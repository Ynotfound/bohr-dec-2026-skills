# 运行契约（contract）

## 1. 沙箱路径与命令
- 代码目录：`SKILL_DIR`（官方 `/skills/weekly-skill`）；入口 `python3 -B "$SKILL_DIR/scripts/nanopubs.py" <cmd>`，仅依赖 Python 3.8+ 标准库，任意工作目录可运行。
- 默认输入 `/input/case.json`，默认输出 `/app/output/result.json`；草稿写 `/app/work`；`/input` 只读。
- 零参数或仅 `--input/--output` 即 `run`：零参数读默认输入、写默认输出；显式参数且无 `-o` 打印 stdout；`-o PATH` 写文件。写文件失败时回退 stdout。
- 子命令：`inspect`（摘要）、`prepare`（规范化工作单）、`run`（抽取）、`candidates`（输出可编辑的自动候选 claim 列表）、`curate`（绑定策展文件并导出）、`verify`（重算核对）、`compare`（与朴素基线对比）、`demo <空目录>`（虚构样例全套产物）、`benchmark`（20 条断言题集）。
- `candidates [input] [-o FILE]`：stdout/文件输出 `{case_id, status, paragraphs[], claims[], how_to_curate[], fictional?}`；每条候选含 `paragraph_id, char_start, char_end, quote, text, subject, relation, object, negation, evidence_type, qualifiers[{type,text}], split_kind, confidence`。
- `curate [input] [claims] [-c FILE] [--include-auto] [-o FILE]`：默认输入 `/input/case.json`、默认策展文件 `/app/work/curation.json`、零参数默认写 `/app/output/result.json`；显式参数且无 `-o` 打印 stdout。策展文件为 claim 列表，或 `{claims|assertions|items|edits|curated_claims|statements: [...], include_auto?: bool}`；字段别名与绑定规则见 `references/rules.md` §1.12 与 `references/example.md`。策展文件缺失/非法 JSON/结构错误：stderr 单行 `error:`，回退确定性自动抽取，追加 `CURATION_INPUT_ERROR`(warn)，`run.mode=curation-fallback-auto`，退出 0。
- 退出语义：所有子命令、未知参数与异常路径一律退出 0；stderr 只打印单行 `error:` 摘要，绝不输出 traceback。`verify` 的结论在 stdout JSON 的 `ok`/`problems`（`ok=false` 仍退出 0）。
- stdout 上限 120KB：超过时把完整结果写 `/app/work/result.json` 并只打印摘要 JSON（`ok=true`、`truncated_stdout=true`、`status`、`claims`、`note`）。

## 2. 输入兼容
- 包装键：case/input/data/workorder；`workorder` 输入可直接重放。
- 文本键（优先级见代码 gE 列表）：paragraphs、passages、blocks、materials、pages、page_texts、sections、documents、corpus、chunks、article、article_text、body_text、main_text、text_blocks、abstracts、full_text/text/body/abstract_text/abstract。元素可为字符串或 `{id,page,section,text}`；段落文本做空白折叠（`collapse_whitespace`），证据偏移相对规范化后的段落文本。
- 页码：`page` 字段、form feed 分页或 `Page N` / `[page N]` / `--- page N ---` 标记。
- 元数据别名：title/paper_title/article_title、authors/author/creators/author_list、year/publication_year/pub_year/date/published_year/publication_date/published、doi、venue/journal/container_title/journal_name/publication_title/booktitle/proceedings、version/edition/revision、url、identifier/paper_id/pmid/pmcid/arxiv。
- 外部材料：`files/materials_files/corpus_files/attachments/resources`，条目可为路径字符串、`{path/file/filename}` 对象或 `{名: 内容/路径}` dict；`materials_dir/corpus_dir/input_dir` 可递归加载；相对路径查 case 目录、`environment/`、当前目录；支持 txt/md/rst/tex、html、json、csv/tsv、pdf。若输入未声明任何文本材料，`run`/`candidates`/`curate` 会自动发现 case 所在目录、`materials/`、`input/` 中的文本/PDF 文件（跳过 case.json、task.md、readme.md、resources.yaml 与隐藏文件，最多 20 个）并记 `MATERIALS_AUTO_DISCOVERED`(info) 与 `ingestion.discovered_files`。PDF 用标准库 zlib 解析内容流，上限 500 流/2MB；若 PATH 中有 `pdftotext` 且标准库抽取质量不足，则调用 `pdftotext -layout -enc UTF-8` 作为可选后备（25 秒超时）。无文本层记 `NEEDS_TEXT_EXTRACTION`/`pdf_text_unavailable`，跳过记 `ingestion.skipped` 与 uncertainties，不伪造正文。
- 体量护栏：材料文本预算 60,000 字符、最多 4,000 段（超出记 `MATERIAL_TRUNCATED`）；单段超过 8,000 字符按句切分并记 `LONG_PARAGRAPH_SPLIT`；最多 400 条 claim；结果 JSON 上限 1.2MB，超出按二分截断保留前缀并追加 `CLAIM_LIMIT_REACHED`。

## 3. 输出契约（`output_contract`）
- 兼容 dict、字符串/对象数组、JSON Schema（properties/required）、标题/列表/`key: 说明` 文本。
- 别名映射 canonical 并回填顶层（见 `references/schema.md` 的契约别名表）；未识别字段置 null/空且 `present=false`。
- `output_contract_fields[name] = {mapped_to, present, note}`；已识别的 canonical 字段始终存在且类型稳定（list/dict/str/int/null 不互换）。
- 输入中不属于已识别 schema 的自定义顶层字段原样保留（如 `fictional`、`note`、`question`）。

## 4. 异常与诚实降级
- 输入缺失、非 UTF-8、非法 JSON、顶层类型错误、抽取异常：stderr 单行 `error:`；仍写完整结果：`status="cannot_determine"`、`claims=[]`、保留可用 `case_id`/`paper`/`task`/`output_contract` 并回填、`uncertainties` 含 `INPUT_ERROR` 或 `INTERNAL_ERROR`、`ingestion.fallback=true`；退出 0。
- 极端情况下最小兜底 `gff` 生成同结构结果（含全部必需键与 `output_contract_fields`）。
- 无可用文本：`NO_TEXT_MATERIAL`，status=`cannot_determine`；缺少必需来源字段（title/authors/year）记 warn、可选字段记 info（`SOURCE_FIELD_MISSING`），status=`partial`；存在 error 级检查时 `failed`。
- 策展：被拒绝的策展项逐条记 `CURATION_CLAIM_REJECTED`(warn) 并写入 `ingestion.curation.rejected_items`，其余项继续；有拒绝项时 status=`partial`；全部被拒绝且无 `--include-auto` 时无 claim → `cannot_determine`。
- `verify` 对 `run.mode` 以 `curated` 开头的结果不要求与规则重算逐条一致，改为校验 curation.quote 与 snippet 的规范化一致性、matched 合法值、`run.curated=true`、以及 claim 内容与 `nanopub_id` 哈希一致（`CURATION_QUOTE_MISMATCH`、`CURATION_FLAG_MISSING`、`NANOPUB_ID_MISMATCH`）；其余结构、偏移、契约、nanopub 与回读检查相同。

## 5. 确定性
- 无时间戳、无随机数、无网络；相同输入逐字节相同输出；`nanopublication.publication_info.created=null`。
- 输出 UTF-8 无 BOM、LF 换行、`ensure_ascii=False`。
