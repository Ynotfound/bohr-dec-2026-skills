# 输出契约与运行说明

## 运行环境（Harbor 运行时约定）
- skill 安装在 `/skills/weekly-skill`，只读使用；普通环境把 `SKILL_DIR`/`S` 指向本 Skill 实际所在目录，脚本不依赖当前工作目录。
- 先读 `/input/task.md` 与 `/input/case.json`；中间文件与临时结果写到 `/app/work`；最终 `result.json` 写到 `/app/output/result.json`，可选报告写到 `/app/output/report.md` 或同目录 `report.md`。`inspect`/`run`/`verify`/`baseline` 省略 CASE 时默认 `/input/case.json`；`run` 省略 `--out` 时默认 `/app/output/result.json`（无 `/app` 时退回当前目录 `result.json`）；`run` 省略 `--report` 时默认在结果同目录写 `report.md`（不主动覆盖已有文件，除非显式指定）。显式传入参数时以参数为准。
- 材料清单：`environment/resources.yaml`（亦查找 `resources.yml`、`environment.yaml`、`environment/environment.yaml` 等），搜索顺序为 case 目录、当前目录 `environment/`、`/input`、`/environment`、`/app`、`/app/input`、`/app/work` 以及 `--materials` 目录；YAML-lite 支持键值、列表、`[a, b]`、注释、`file://` 与材料后缀 URL；相对路径按清单所在目录、父目录、祖父目录、当前目录查找。已存在文件/目录（目录最多扫描 120 个文件）入语料，缺失项写 `scope.skipped_materials`（原因 `resources_yaml_missing`），摘要写入 `scope.resources` 与 `change_log`。
- 只依赖 Python 3 标准库，离线运行，不联网、不调用外部模型、不读取 skill 目录以外的私有文件。PDF 解析按 `pdftotext` → `pypdf`/`PyPDF2`/`fitz` → `pdfminer` → 标准库 zlib+文本算子顺序尽力尝试；HTML 用标准库正则去脚本/样式、按块级标签换行并解码实体；DOCX 用 `zipfile` 读取 `word/document.xml` 段落；前几个 PDF 路径为可选加速，全部不可用时仍可离线运行。

## 输入契约
- `case_id`（或 id/caseId）：必填语义字段，写入结果与报告；保留原值。
- `research_question`（或 question/title/topic/objective/goal/task/研究问题/题目/主题/目标/任务）：研究问题，保留原文空白压缩后的文本。
- 记录列表：放在 `records`/`corpus`/`items`/`papers`/`works`/`entries` 等键下，或顶层列表；也支持 `files`/`material_files`/`inputs`/`paths`/`materials` 引用的本地材料：`.json`/`.jsonl`/`.csv`，以及 `.md`/`.markdown`/`.txt`/`.rst`/`.tex`/`.text` 文本（按 `#`–`###` 标题、分隔线、`Source N:` 等分篇）、`.pdf`（抽取正文）、`.html`/`.htm`、`.docx`。记录 dict 中的 `path`/`file`/`file_path`/`document_path`/`source_path`/`pdf`/`document` 指向本地文件时展开并合并解析字段。没有任何内联记录、无文件引用且无资源清单产出时，自动发现 case 同目录的 json/jsonl/csv/md/txt/rst/tex/pdf/html/docx 材料（跳过 task.md、SKILL.md、README.md、SUBMISSION.md、config.json、resources.yaml/yml、environment.yaml/yml 等说明/配置文件；最多 600 个候选、深度 5、单文件 5MB）。同一显式 id 的多条记录（如元数据行 + 全文文档）合并为一条，保留首条字段并补空缺、合并 keywords/limitations、citations 取最大。
- `output_contract`（或 `output`、`required_output`、`contract`、`output_format`、`output_spec`、`outputs`、`expected_output`、`result_contract`、`required_output_fields`、`输出契约`、`输出要求`、`输出字段`）：原始对象必须原样保留在结果 `output_contract` 中，并读取字段清单（`required_fields`/`fields`/`schema`/`sections_required`/`deliverables`/`输出字段` 等）逐项回填。
- 可选契约输入：`search_protocol`/`screening_protocol`/`retrieval`/`search_criteria`/`检索式`/`检索计划`/`检索协议` 写入 `scope.search_protocol` 并进入 screening criteria；无协议时从 `inclusion_criteria`/`exclusion_criteria` 等字段生成声明筛选条件；`constraints`/`约束` 等别名写入 `constraints` 并进入 screening criteria 与 proposal。`screening.declared_criteria` 记录 case 显式声明的筛选/纳入/排除条件。
- 配置：默认 `assets/config.json` 是通用配置（`aliases`/`lexicon`/`ambiguous_terms`/`gap_themes` 为空，不应用样例专用词表）；`assets/demo-config.json` 仅由 `demo` 命令或显式 `--config` 加载；case 内 `config` 键会覆盖合并。

## 输出契约（result.json）
固定原生字段：
- `schema_version`、`case_id`、`status`（complete / partial / insufficient_input）、`issues`。
- `research_question`、`summary`、`scope`、`screening`、`evidence_matrix`、`time_trends`、`topic_evolution`、`representative_works`、`research_gaps`、`conflict_evidence`、`research_frontier`、`research_proposal`、`constraints`、`claims`、`uncertainty`、`change_log`、`verification`、`contract_fields`；若 case 提供契约则另有 `output_contract`（原样复制）与 `contract_preserved`（`output_contract_copied`、`n_required_fields`）。
- 契约回填：对每个要求字段生成候选键（原始 `field_key`、去除括号内容后的形式、ASCII 片段，如 `年度产出 (annual_counts)` → `年度产出_(annual_counts)`/`年度产出`/`annual_counts`），按以下顺序解析并记录在 `contract_fields`：① 同名原生字段（含候选键命中，`native` 或 `native:<key>`）；② 英文别名 `CONTRACT_ALIASES`（`alias:<原生字段>`，如 `trends`→`time_trends`、`annual_counts`→`time_trends`、`protocol`/`retrieval`→`scope`、`frontier`/`frontier_candidates`→`research_frontier`、`contradictions`/`reported_conflicts`→`conflict_evidence`、`bounded_proposal`→`research_proposal`、`open_questions`→`research_gaps`、`source_evidence`→`evidence_matrix`、`caseId`→`case_id`）；③ 中文字段别名 `ZH_ALIASES`（`alias_zh:<原生字段>`，如 研究前沿→research_frontier、冲突证据→conflict_evidence、研究方案→research_proposal、研究空白→research_gaps、年度产出→time_trends、代表作→representative_works、证据矩阵→evidence_matrix、摘要→summary、不确定性→uncertainty、检索范围→scope）；④ 从 case 同名键/候选键复制（`copied_from_case`）；⑤ 否则写 `{"status": "not_computed", "reason": ..., "available_fields": [...]}`（`not_computed`），绝不伪造。顶层输出键名使用契约原始字段名。
- `scope`：`research_question`、`search_protocol`、`corpus_sources`、`skipped_materials`（含失败原因与资源缺失）、`corpus_warnings`、`resources`（资源清单名、`n_resolved`、`resolved`、`missing`）、`n_records_input`、`n_unique`、`n_included`、`n_excluded`、`year_range`、约束/口径摘要等。
- `evidence_matrix` 是唯一事实表：每行含 id、aliases、title、year、year_basis、venue、doi、citations、topics、flags、status、excerpt、`quote`、`locator`、`source_file`、`source`（input_index/locator/source_file）、limitations；其它字段只引用这里的 id 或 gap_id/conflict_id。`year_basis` 可为 stated/print/online/preprint/text（仅在元数据缺失时由显式文本年份线索回退，并带 flag `year_from_text`，同时列入 `uncertainty.text_year_ids` 与相关 uncertainty 项）。无关键词记录若由自动短语主题补全则带 flag `topics_auto_derived`，并在 `uncertainty.auto_derived_topics` 中单列。
- `research_gaps`：每项 gap/single_source_lead 的支持证据含 `id`、`field`、`quote`、`locator`、`source_file`；`research_frontier`：两层规则，第一层仅 emerging/growing 入候选（`signal=emerging_growing_state`、`status=identified`），无第一层候选时按近期活跃给出低置信度代理（`state=recent_activity_proxy`、`confidence=low`、`signal=recent_activity_proxy`、`status=no_emerging_signal`），否则 `signal=none`；含 items（rank/topic/state/weight/score/window_counts/share_delta/last_window/last_window_count/support_ids/rationale_zh）、candidate_topics、leading_non_frontier、rule 与 scope_note（仅语料内相对增长/活跃，不宣称全球新颖性）。
- `conflict_evidence`：仅从 type=unresolved_conflict 且 status=gap 的空白簇派生（CF01…），含 statements（记录 id、field、quote、cues、explicit_conflict_cue、locator、source_file、支持记录 id）、status=reported_conflict/none_found，明确不裁决。
- `research_proposal`：限定方案 P01，固定 `bounded=true`、`executed=false`、status=proposed（无前沿且无空白时为 not_proposed）；含 objective/questions/steps（均为 proposed）/constraints_supplied/constraints/default_bounds/basis_ids/basis_gap_ids/basis_frontier_topics/basis_conflict_ids/not_claimed/limits；`confidence` 在存在第一层确认前沿时可 medium，若只有代理信号或依据不足则为 low 并在 `limits` 写明代理限制。`constraints` 记录输入提供的约束或默认边界来源。
- `claims`：每条 claim 带 `claim_id`、`kind`、`statement_zh`、`supports`（证据 id）、`numbers`（含 `proxy_only` 等标记）、`confidence` 与 `evidence_quotes`（最多 12 条，每条含 `id`/`field`/`quote`/`locator`/`source_file`，quote 必须能在对应证据记录文本中追溯）。
- `status` 规则：无纳入记录或内部错误降级为 insufficient_input；存在缺年份/未分类记录、年份跨度 < 4 或文本年份回退时为 partial；否则 complete。问题写入 `issues`（如 `records_missing_year:1`、`year_from_text`、`internal_error`）。

## 命令与退出码
- `python research_trends.py inspect [CASE] [--config FILE] [--materials DIR]`：只打印摘要（case_id、记录数、年份口径分布、契约字段、字段覆盖、resources 摘要）；正常 0，坏输入 2。
- `python research_trends.py run [CASE] [--out result.json] [--report report.md] [--config FILE] [--materials DIR]`：分析并写入结果；内嵌 verification 摘要；verify 通过 0，未通过 1，坏输入 2；内部异常时仍尝试写出 `error_result` 诚实降级 result.json 并返回 1。
- `python research_trends.py verify [CASE] [RESULT] [--config FILE] [--materials DIR]`：从输入重算并逐项核对已有结果文件；通过 0，不一致 1，坏输入 2。
- `python research_trends.py baseline [CASE] [--out naive.json] [--config FILE] [--materials DIR]`：输出朴素基线分析。
- `python research_trends.py compare RESULT --naive NAIVE.json [--out compare.json]`：输出 12 项对照指标与 note。
- `python research_trends.py demo DEST`：DEST 必须是不存在的新目录；使用 `assets/demo-config.json` 与 `assets/case.json`，写入 result.json、naive.json、compare.json、verify.json、report.md 并打印摘要 JSON（ok=true 表示 verify 通过，`frontier_signal` 记录前沿信号类型）。
- 所有命令支持 `--config FILE` 与 `--materials DIR`（可重复；DIR 中识别 `.json/.jsonl/.csv/.md/.markdown/.txt/.rst/.tex/.text/.pdf/.html/.htm/.docx`）。

## 坏输入与降级
- 文件不存在、JSON 解析失败、顶层类型非对象/数组、空语料：inspect/verify 返回退出码 2 并打印可读 JSON 诊断；`run` 对空语料/不可识别语料仍写出 `status=insufficient_input` 的完整契约结果（不覆盖已有可用结果时除外）；坏 JSON 等无法构造 case 时返回退出码 2。
- 畸形记录容错：记录列表中非对象元素计入 `screening.rejected_non_objects`；缺标题/摘要的记录进入 excluded 并写明 reason；缺年份、文本年份线索、未知关键词、歧义关键词、重复记录、同 id 合并、PDF/HTML/DOCX 提取失败或资源缺失（skipped_materials）都有对应 flags 与 issues，不中断整体分析。
- 顶层与 `run` 内部未预期异常：调用 `error_result` 写出 `schema_version`、原始 `case_id`、`status=insufficient_input`、`issues=['internal_error']`、`error` 信息、原始 `output_contract`（若存在）、`contract_fields`（原生/复制/not_computed）与 `summary`/`uncertainty`/`change_log`，进程返回非零且不打印 Traceback。
- 不写入时间戳、主机名、随机数或本地绝对路径；结果编码 UTF-8 无 BOM。

## 自检（verify）
- 27 项检查：rebuild_from_case、case_id_matches、schema_version_matches、counts_conservation、evidence_ids_unique、evidence_rows_match_included、windows_sum_matches_year_records、status/annual/windows/turning_points/fluctuations/basis_turns/topic_states/stages/reps/gaps/frontier/conflicts/proposal/claims 一致性、all_references_in_evidence（含代表作/空白/前沿/冲突/方案/年度/claims 引用闭包）、gaps_meet_min_support、proposal_bounded_unexecuted、contract_fields_present、output_contract_preserved、evidence_quotes_traceable。
- verify 不信任 result.json 里的派生数字：全部从 case 重新计算后对照；被篡改的结果会给出 failed 列表并以退出码 1 结束。`output_contract_preserved` 核对原始契约对象存在且未被修改；`evidence_quotes_traceable` 核对每条 claim 的 evidence_quotes 引用 id 存在且 quote 是对应记录标题/摘录/局限文本的子串。

## 可复现性
- 同一输入与配置下，result.json 与 report.md 字节级一致（排序全部显式：id、label、(-score, -citations, id) 等）；不写入时间戳、主机名、随机数或本地路径。

## v4 增补：新输出块、状态语义、语义契约与 42 项检查
- 新增顶层块（build_result 总会写入；error_result 提供空占位）：literature_review、fact_inference_unknown、bias_assessment、boundaries、search_protocol、timeline、comparison_fields、references、recommendations、methods、completion、requirements_trace。每个核心块带 note/rule 说明；completion 列出 core_deliverables（27 个核心交付块名）、n_core_present、missing_core_sections、resolved_contract_fields、unresolved_contract_fields、data_limitations、skipped_materials。
- 证据行新增：authors（≤10）、type、excerpt/excerpt_field/excerpt_span、quote_span、inclusion_reason、comparison_fields；claim 的 evidence_quotes 每条新增 char_span（源字段内规范化子串位置，找不到为 null）。
- screening 新增：rationale（每条 include/exclude/merge/reject 决定与理由，按 id 排序）、prospective_protocol。
- scope 新增：case_bounds（case 显式 in_scope/out_of_scope/assumptions）；constraints 块仍保留 supplied/items/default_bounds；顶层 requirements_trace 把 case 要求与契约字段映射到原生块。
- 契约解析新增 semantic 步骤：在中文别名之后、copied_from_case 之前，用字段名与描述匹配 SEMANTIC_ROUTES，解析记为 semantic:<target>；contract_resolutions_valid 检查所有 resolution 仅取 native/alias:/alias_zh:/semantic:/copied_from_case/not_computed，带前缀者的目标键必须存在于结果，not_computed 值必须为对象。
- status 新语义：insufficient_input（无可用记录）；partial（有记录但存在 unresolved_contract_fields 或 no_parseable_years 硬问题）；complete（其余）。缺年份、跨度短、未检出拐点、无主题、跳过材料属于数据限制，写入 issues 与 completion.data_limitations，不降级 status。
- report.md 新增小节：## 文献综述（摘要之后）、## 偏倚评估、## 事实、推断与未知、## 检索与筛选协议、## 边界与适用条件、## 时间线、## 后续建议（proposed，未执行）、## 需求与契约核对（不确定性之后、朴素基线对照之前）；不输出 None 文本。
- verify 42 项 = 原 27 项 + 10 项投影一致（review_match、bias_match、boundaries_match、protocol_match、fact_inference_match、timeline_match、comparison_fields_match、recommendations_match、methods_match、requirements_trace_match）+ 5 项结构检查（contract_resolutions_valid、evidence_rows_have_comparison_fields、evidence_locators_present、screening_rationale_complete、evidence_quotes_spanned）。空语料时 screening_rationale_complete 在无 include/exclude 需求时通过。

## v5 增补：工作目录输入、CLI 选项、解析顺序与新增输出块

- CLI 通用选项（inspect/run/verify/baseline 均可）：--workdir（默认 /app/work）、--digest、--overrides、--answer-file、--config。省略时 run 默认读 /input/case.json，写 /app/output/result.json、report.md 与 answer.md（无 /app 权限时退回当前目录）。
- 工作文件（均可缺失，不需要预先创建）：
  - config.json：与 assets/config.json 同结构，浅合并覆盖默认配置（记 work_config）；显式 --config 优先并完全替代默认与工作配置（explicit）。
  - corpus_digest.json：根为记录数组，或 {"schema":"research-trends-digest/1","records":[...],"config":{...},"contract_fields":{...},"notes":"..."}（也接受 source_records）。records 为补充/整理记录，与 case 记录一起规范化、去重；config 记入配置来源 digest_config；contract_fields 作为契约字段来源（override:agent）。
  - contract_overrides.json：扁平对象 {字段名: 值}，优先级高于 digest.contract_fields，空值忽略；解析记为 override:agent，verify 检查该字段在结果中非空。
  - answer.md：agent 撰写的综述，写入 result.answer_synthesis.text，复制到输出目录 answer.md，并在 report.md 增加“## 研究者综述（agent_synthesis）”小节。
  - 坏 JSON/非对象只记入 result.agent_inputs.warnings（digest_invalid_json、overrides_invalid_json、work_config_invalid_json、digest_unreadable、overrides_unreadable、work_config_not_object、overrides_not_object、digest_not_object_or_list、answer_unreadable，以及显式路径缺失的 *_missing），不中断运行。
- 契约字段解析顺序更新：override:agent（contract_overrides 优先于 digest.contract_fields）→ 原生键 → 英文别名 → 中文字段别名 → 语义路由 semantic:<target> → copied_from_case → not_computed。contract_resolutions_valid 允许 override: 前缀，且对应结果值不得为 None 或空字符串。
- 新增顶层块：
  - agent_inputs：config_source、work_config_loaded、digest_loaded、n_digest_records、override_fields_supplied、override_fields_applied、answer_loaded、warnings、note；仅在有工作输入或 warnings 时出现。
  - answer_synthesis：status=agent_authored、source_file、n_chars、sha256_16、note、text。
- inspect 输出新增 work_inputs 摘要：work_dir_present、config_found、digest_found、n_digest_records、override_fields、answer_found、warnings。
- verify：按相同的 --workdir/--digest/--overrides/--answer-file 读取工作输入并重建期望值；若工作目录缺少上次使用的输入，agent_inputs/answer_synthesis/override 字段与重算不一致而失败（如实反映不可复现）。42 项检查名称与数量不变。
- 确定性：结果仅依赖输入文件内容，无时间戳、无随机数；两次运行字节级一致。
