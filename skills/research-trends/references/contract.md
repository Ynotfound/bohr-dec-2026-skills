# 输出契约与运行说明

## 运行环境（运行时约定）
- skill 安装在 `/skills/weekly-skill`，只读使用；分析产物写到工作目录或 `/app/output/result.json`。
- 输入 case 默认位于 `/input/case.json`（同目录还可能有 task.md 与补充材料文件）。
- 只依赖 Python 3.10+ 标准库，离线运行，不联网、不调用外部模型、不读取 skill 目录以外的私有文件。

## 输入契约
- `case_id`（或 id/caseId）：必填语义字段，写入结果与报告。
- `research_question`（或 question/title/topic/objective/goal/task）：研究问题，保留原文空白压缩后的文本。
- 记录列表：放在 `records`/`corpus`/`items`/`papers`/`works`/`entries` 等键下，或顶层列表；也支持 `files`/`material_files`/`inputs`/`paths`/`materials` 引用的 .json/.jsonl/.csv 文件。
- `output_contract`：原样保留，并决定需要额外输出哪些字段；`search_protocol`（可选）：写入 scope 与报告。

## 输出契约（result.json）
固定原生字段：
- `schema_version`、`case_id`、`status`（complete / partial / insufficient_input）。
- `research_question`、`summary`、`scope`、`screening`、`evidence_matrix`、`time_trends`、`topic_evolution`、`representative_works`、`research_gaps`、`claims`、`uncertainty`、`change_log`、`verification`、`contract_fields`、`issues`。
- 契约回填：读取 `output_contract` 的字段清单（required_fields / fields / schema 等写法均可），对每个要求的字段：若同名原生字段存在则 resolution=native；若命中 CONTRACT_ALIASES（常见别名、snake/camel 变体、中文题面常见写法）则回填到顶层同名键，resolution=alias；否则写入 `not_computed` 说明，绝不伪造。结果写入 `contract_fields` 列表逐项可查。
- `evidence_matrix` 是唯一事实表：每行含 id、aliases、title、year、year_basis、venue、doi、citations、topics、flags、source（input_index/locator/source_file）、status；其它字段只引用这里的 id 或 gap_id。
- `status` 规则：无纳入记录为 insufficient_input；存在缺年份记录、未分类记录或年份跨度 < 4 时为 partial；否则 complete。问题写入 `issues`（如 records_missing_year:1）。

## 命令与退出码
- `python research_trends.py inspect CASE`：只打印摘要（case_id、记录数、年份口径分布、契约字段）；正常 0，坏输入 2。
- `python research_trends.py run CASE --out result.json [--report report.md]`：分析并写入结果；内嵌 verification 摘要；verify 通过 0，未通过 1，坏输入 2。
- `python research_trends.py verify CASE RESULT`：从输入重算并逐项核对已有结果文件；通过 0，不一致 1，坏输入 2。
- `python research_trends.py baseline CASE [--out naive.json]`：输出朴素基线分析。
- `python research_trends.py compare RESULT --naive NAIVE.json [--out compare.json]`：输出 12 项对照指标与 note。
- `python research_trends.py demo DEST`：DEST 必须是不存在的新目录；写入 result.json、naive.json、compare.json、verify.json、report.md 并打印摘要 JSON（ok=true 表示 verify 通过）。
- 所有命令支持 `--config FILE` 与 `--materials DIR`（可重复）。

## 坏输入与诊断
- 文件不存在、JSON 解析失败、顶层类型非对象/数组、空语料：返回退出码 2（inspect/run/verify）或生成 status=insufficient_input 的完整契约结果（demo 时不会发生）。错误信息包含文件名与行列或原因，不打印整份输入。
- 单条记录缺标题/摘要时进入 excluded 并写明 reason；缺年份、未知关键词、歧义关键词、重复记录都有对应 flags 与 issues，不中断整体分析。

## 自检（verify）
- 21 项检查：rebuild_from_case、case_id_matches、schema_version_matches、counts_conservation、evidence_ids_unique、evidence_rows_match_included、windows_sum_matches_year_records、status/annual/windows/turning_points/fluctuations/basis_turns/topic_states/stages/reps/gaps/claims 一致性、all_references_in_evidence、gaps_meet_min_support、contract_fields_present。
- verify 不信任 result.json 里的派生数字：全部从 case 重新计算后对照；被篡改的结果会给出 failed 列表并以退出码 1 结束。

## 可复现性
- 同一输入与配置下，result.json 与 report.md 字节级一致（排序全部显式：id、label、(-score, -citations, id) 等）；不写入时间戳、主机名、随机数或本地路径。
