# 输出契约与运行说明

## 运行环境（运行时约定）
- skill 安装在 `/skills/weekly-skill`，只读使用；分析产物写到工作目录或 `/app/output/result.json`。
- 输入 case 默认位于 `/input/case.json`（同目录还可能有 task.md 与补充材料文件）；`run`/`verify` 省略位置参数时分别默认使用 `/input/case.json` 与 `/app/output/result.json`，`inspect`/`baseline` 省略 CASE 时默认 `/input/case.json`，`run`/`baseline` 省略 `--out` 时默认 `/app/output/result.json`（`baseline` 为 `naive.json`）。显式传入参数时以参数为准。
- 只依赖 Python 3.10+ 标准库，离线运行，不联网、不调用外部模型、不读取 skill 目录以外的私有文件。PDF 解析按 `pdftotext` → `pypdf`/`PyPDF2`/`fitz` → `pdfminer` → 标准库 zlib+文本算子顺序尽力尝试，前四个为可选加速路径，全部不可用时仍可离线运行。

## 输入契约
- `case_id`（或 id/caseId）：必填语义字段，写入结果与报告。
- `research_question`（或 question/title/topic/objective/goal/task/研究问题/题目/主题/目标/任务）：研究问题，保留原文空白压缩后的文本。
- 记录列表：放在 `records`/`corpus`/`items`/`papers`/`works`/`entries` 等键下，或顶层列表；也支持 `files`/`material_files`/`inputs`/`paths`/`materials` 引用的本地材料：`.json`/`.jsonl`/`.csv`，以及 `.md`/`.markdown`/`.txt`/`.rst`/`.tex` 文本（按 `#` 标题、分隔线、`Source N:` 等分篇）和 `.pdf`（抽取正文）。记录 dict 中的 `path`/`file`/`file_path`/`document_path`/`source_path`/`pdf`/`document` 指向本地文件时展开并合并解析字段。没有任何内联记录且无文件引用时，自动发现 case 同目录的 json/jsonl/csv/md/txt/pdf 材料（跳过 task.md、SKILL.md 等说明文件）。同一显式 id 的多条记录（如元数据行 + 全文文档）合并为一条，保留首条字段并补空缺、合并 keywords/limitations、citations 取最大。
- `output_contract`：原样保留，并决定需要额外输出哪些字段；`search_protocol`/`screening_protocol`/`检索协议` 等别名（可选）：写入 scope 与报告；`constraints`/`约束` 等别名（可选）：写入 `constraints` 并进入 screening criteria 与 proposal。

## 输出契约（result.json）
固定原生字段：
- `schema_version`、`case_id`、`status`（complete / partial / insufficient_input）。
- `research_question`、`summary`、`scope`、`screening`、`evidence_matrix`、`time_trends`、`topic_evolution`、`representative_works`、`research_gaps`、`conflict_evidence`、`research_frontier`、`research_proposal`、`constraints`、`claims`、`uncertainty`、`change_log`、`verification`、`contract_fields`、`issues`。
- 契约回填：读取 `output_contract` 的字段清单（required_fields / fields / schema 等写法均可），对每个要求的字段：若同名原生字段存在则 resolution=native；若命中 CONTRACT_ALIASES（常见英文别名、snake/camel 变体）则回填到顶层同名键，resolution=`alias:<原生字段>`；若字段名含中文并命中 ZH_ALIASES（如 研究前沿→research_frontier、冲突证据→conflict_evidence、研究方案→research_proposal、研究空白→research_gaps、年度产出→time_trends、代表作→representative_works、证据矩阵→evidence_matrix、摘要→summary、不确定性→uncertainty、检索范围→scope）则回填，resolution=`alias_zh:<原生字段>`；否则写入 `not_computed` 说明，绝不伪造。结果写入 `contract_fields` 列表逐项可查。
- `evidence_matrix` 是唯一事实表：每行含 id、aliases、title、year、year_basis、venue、doi、citations、topics、flags、source（input_index/locator/source_file）、status、excerpt/limitations；其它字段只引用这里的 id 或 gap_id/conflict_id。year_basis 可为 stated/print/online/preprint/text（仅在元数据缺失时从文本年份线索回退，并带 flag `year_from_text`）。无关键词记录若由自动短语主题补全则带 flag `topics_auto_derived`，并在 uncertainty.auto_derived_topics 中单列。
- `research_frontier`：由主题状态机推导（仅 emerging/growing 入候选），含 items（rank/topic/state/weight/score/window_counts/share_delta/support_ids/rationale_zh）、candidate_topics、leading_non_frontier、status（identified/no_emerging_signal）与 scope_note（仅语料内相对增长，不宣称全球新颖性）。
- `conflict_evidence`：仅从 type=unresolved_conflict 且 status=gap 的空白簇派生（CF01…），含 statements（原文句、cues、支持记录 id）、status=reported_conflict/none_found，明确不裁决。
- `research_proposal`：限定方案 P01，固定 `bounded=true`、`executed=false`、status=proposed（无前沿且无空白时为 not_proposed）；含 objective/questions/steps（均为 proposed）/constraints_supplied/constraints/default_bounds/basis_ids/basis_gap_ids/basis_frontier_topics/basis_conflict_ids/not_claimed/limits。`constraints` 记录输入提供的约束或默认边界来源。
- `status` 规则：无纳入记录为 insufficient_input；存在缺年份记录、未分类记录或年份跨度 < 4 时为 partial；否则 complete。问题写入 `issues`（如 records_missing_year:1）。

## 命令与退出码
- `python research_trends.py inspect [CASE]`：只打印摘要（case_id、记录数、年份口径分布、契约字段、字段覆盖）；正常 0，坏输入 2。
- `python research_trends.py run [CASE] [--out result.json] [--report report.md]`：分析并写入结果；内嵌 verification 摘要；verify 通过 0，未通过 1，坏输入 2。
- `python research_trends.py verify [CASE] [RESULT]`：从输入重算并逐项核对已有结果文件；通过 0，不一致 1，坏输入 2。
- `python research_trends.py baseline [CASE] [--out naive.json]`：输出朴素基线分析。
- `python research_trends.py compare RESULT --naive NAIVE.json [--out compare.json]`：输出 12 项对照指标与 note。
- `python research_trends.py demo DEST`：DEST 必须是不存在的新目录；写入 result.json、naive.json、compare.json、verify.json、report.md 并打印摘要 JSON（ok=true 表示 verify 通过）。
- 所有命令支持 `--config FILE` 与 `--materials DIR`（可重复；DIR 中识别 `.json/.jsonl/.csv/.md/.markdown/.txt/.rst/.tex/.pdf`）。

## 坏输入与诊断
- 文件不存在、JSON 解析失败、顶层类型非对象/数组、空语料：返回退出码 2（inspect/run/verify）或生成 status=insufficient_input 的完整契约结果（demo 时不会发生）。错误信息包含文件名与行列或原因，不打印整份输入。
- 单条记录缺标题/摘要时进入 excluded 并写明 reason；缺年份、未知关键词、歧义关键词、重复记录、同 id 合并、PDF 提取失败（skipped_materials）都有对应 flags 与 issues，不中断整体分析。

## 自检（verify）
- 25 项检查：rebuild_from_case、case_id_matches、schema_version_matches、counts_conservation、evidence_ids_unique、evidence_rows_match_included、windows_sum_matches_year_records、status/annual/windows/turning_points/fluctuations/basis_turns/topic_states/stages/reps/gaps/frontier/conflicts/proposal/claims 一致性、all_references_in_evidence（含代表作/空白/前沿/冲突/方案/年度/claims 引用闭包）、gaps_meet_min_support、proposal_bounded_unexecuted、contract_fields_present。
- verify 不信任 result.json 里的派生数字：全部从 case 重新计算后对照；被篡改的结果会给出 failed 列表并以退出码 1 结束。

## 可复现性
- 同一输入与配置下，result.json 与 report.md 字节级一致（排序全部显式：id、label、(-score, -citations, id) 等）；不写入时间戳、主机名、随机数或本地路径。
