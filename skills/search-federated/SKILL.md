---
name: search-federated
description: "多数据库联合检索：把多个学术数据库导出的记录归一化、跨库去重、按来源优先级合并并逐字段保留来源与冲突，输出带覆盖缺口与不确定性的结果 JSON；用于科研文献多源检索、字段冲突处理与溯源复核。"
---

# Search Federated · 多数据库联合检索

合并多个学术数据库的离线导出，输出不重复、逐字段溯源、带缺口与不确定性的结果集。纯 Python 3 标准库，离线、确定性；不联网、不编造文献、不做实时覆盖或引文核验声明。输出自带确定性体积预算（默认上限 120000 字节，超限按固定顺序裁剪并记入 `output_budget`）。当前版本 `1.3.0`。

## 唯一主命令（推荐）
```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/fedsearch.py" run /input/case.json --out /app/output
python3 -B "$S/scripts/fedsearch.py" verify /input/case.json /app/output/result.json
```
省略参数自动使用 `/input/case.json` 与 `/app/output`（无 `/app/output` 时用 `out/`）：
```sh
python3 -B "$S/scripts/fedsearch.py" run
python3 -B "$S/scripts/fedsearch.py" verify
```
`inspect` 可选，最多运行一次看摘要；`--no-scan` 关扫描，`--config` 覆盖配置。`run` 写紧凑 `result.json`（坏输入写 `status=failed`，返回 2）；`verify` 默认重算（失败返回 1），`--skip-recompute` 只查内部；`compare`/`demo` 只输出小摘要。

## 节省评测预算（重要）
- 不要用 cat/head/Read 整读 `/input/case.json` 或 `/app/output/result.json`：输入可能是真实多库大响应，输出是压缩 JSON，整读会浪费上下文与评测预算；需要细节时用 Python 只取单个键并截断。
- 主流程只需一次 `run` + 一次 `verify`；`inspect` 最多一次；不要重复运行同一命令。
- 所有命令 stdout 均为 1–2KB 紧凑摘要：`run` 打印 status/summary/unmapped/truncated；`verify` 只报 ok/mode/errors。
- `run` 返回 summary 数字齐全即可直接 `verify`；失败来源、缺口与不确定性如实转述。
- 最终答复只汇报：case_id、status、summary 关键计数、gaps/uncertainty 类型、verify 是否 ok、result.json 路径、是否 truncated；不要粘贴整个 JSON，控制在 20 行以内。

## 处理流程
1. 来源、状态文件与结构发现：容错识别 `sources`/包装文档/嵌套 `response`（Crossref `message.items`、EuropePMC `resultList.result`、PubMed ESummary 以 UID 为键的 `result`、OpenAlex `results`、出版商 `items`）、`{request,response}` 块与列表/字典/叶子记录；记录外层的 `metadata`/`bib`/`bibliographic`/`record`/`work`/`paper`/`item`/`document`/`attributes` 等包装字典会先扁平化再归一；保留失败/空来源与错误文本（响应包装 `ok:false`/`success:false` 记 failed 并保留 error）；跳过答案/评分键与嵌套参引列表，引用追踪候选作为 `reference_chasing`；识别分页报告总数（`reported_total > raw_count` → 截断缺口）与来源/顶层增量导入状态（`organizer_local_incremental`）；扫描同目录 JSON/JSONL/CSV/TSV 附件（上限 24 文件、单文件 500KB，`--no-scan` 关闭）。状态/索引类附件（如 `reference_graph.json`、`import_state.json`、`*workflow*.json`、`*iteration*.json`、`*queries*.json`）标记 `state_file=true`/`role=state_or_index_file`，不当作记录来源，并用于合并外部引用图边（`reference_graph.attached_graph_files`）、补齐导入状态（`import_state.attached_state_files`）、回显工作流与迭代日志。输入 case 内嵌套的 `workflow(s)`、`quality_*`、`import_state`、`reference_graph`、`iteration_log`、`query_log` 等状态区段同样不当作记录（非来源容器任意层级、深度受限）；字典映射记录会注入映射键为 `doc_id`。
2. 字段归一：归一到 16 个规范字段（title/authors/year/journal/doi/pmid/pmcid/arxiv_id/abstract/type/volume/issue/pages/language/url/keywords）；别名映射（含 `uid`→PMID、`PMCxxxx`→PMCID、`abstract_inverted_index` 重建摘要、`authorString`/`authors[].name` 作者解析；出版商 `prism:*`/`dc:*` 字段如 `prism:doi`/`prism:pmid`/`dc:title`/`dc:creator`/`prism:publicationName`/`prism:coverDate`/`prism:pageRange`；`norm_doi` 从 URL/前缀文本提取 DOI，`norm_pmid` 从 PubMed URL/`PMID:`/`medline:` 提取 PMID）；JATS/HTML 标记清理与 mojibake 修复并记入 anomalies/uncertainty；区分 `missing`/`unknown`/`invalid`；无标题且无标识符进 `skipped`。
3. 去重：身份字段按 doi/pmid/pmcid/arxiv_id 优先匹配；任一精确相等即 `exact`（得分 1.0，`via` 为首个匹配原因），同时把其他身份字段冲突记入该链接 `reasons`（多原因时附 `reasons`，如 `pmid_exact`+`doi_conflict`）并在字段冲突中保留候选值；仅当无任何精确匹配且两侧 DOI 不同时判 `distinct`（绝不合并）；模糊分 `0.62*title+0.20*authors+0.13*year+0.05*venue`，`>=0.86` 自动合并，`0.62–0.86` 只进 `evidence.arbitration_queue`；`merge.links` 保留簇内 raw_id 链路，`evidence.dedupe_links_total` 汇总。
4. 合并与冲突：按 `source_priority` 逐字段取值并记 `provenance`（source/raw_id/raw_field，其余来源放 also_sources）；冲突留候选值（≤160 字符）与 chosen_source；任一来源撤稿即置真（safety_any_true）；`merge` 含 confidence/n_records/n_sources/sources/member_raw_ids/anomalies/retraction_signal/retracted/links。
5. 排序与筛选：相关性=查询词在 title(3)/keywords(2)/abstract(1) 的命中率；`rank_score=0.55*relevance+0.25*agreement+0.20*completeness`；低相关标 `exclude_low_relevance`，撤稿默认 `exclude_retracted`（记录保留）。
6. 状态回显、契约与自检：`workflows` 递归回显输入中的工作流/流程描述（含嵌套容器与 `quality_workflow`/`quality_review` 等质量流程键，`executed=false`，离线不执行）；`iterations` 从任意非来源嵌套容器汇总迭代日志（数据库、查询数、返回数、`origin=case_iteration_log`/`attached_iteration_log`）；`import_state` 汇总导入范围（`scope`/`organizer_local`/`global_import`/`by_source`/`attached_state_files`/`by_section`；输入内嵌套导入状态按路径摘录，命中 `organizer-local` 标记或导入状态时提升为 `organizer_local_incremental` 并追加不确定性与限制说明）；`quality_checks` 给出 19 项确定性自检（对账、ID、名次、溯源、契约字段、撤稿、引用图、离线诚实性、工作流/导入范围、quality_appraisals 一致性）；`queries` 递归合并来源查询与嵌套迭代/工作流日志（被实际查询覆盖的派生模板会被移除，剩余模板标 `executed=false`/`not_executed_offline`）。

## 输出与限制
`result.json` 为确定性紧凑 JSON（顶层键各占一行，列表元素每项一行，嵌套值单行）。顶层含 case_id/status/status_detail/summary/research_question/queries/sources/coverage/records/candidates/evidence/reference_graph/workflows/iterations/import_state/quality_checks/quality_appraisals/gaps/uncertainty/limitations/retracted_records/input_scan/method/contract_check/change_records/output_budget 及契约映射字段（未知标 `not_directly_mapped`）。`quality_appraisals` 是独立顶层对象（不替代 `quality_checks`）：`source=computed_by_skill`、`scope=per_record_metadata_appraisal`，按固定权重 `identifier 0.25/title 0.15/abstract 0.15/year 0.10/venue 0.10/multi_source 0.10/no_conflict 0.10/not_retracted 0.05` 对前 60 条合并记录做元数据完整度评分，输出 `criteria_weights`/`total_records`/`appraised_records`/`label_counts` 与 `records[]`（`merged_id`/`rank`/`score`/`label`/`missing`；预算极紧时置 `records_compacted=true` 并清空记录列表），标签阈值 high≥0.75、medium≥0.50、low<0.50；`note` 明确这是离线元数据完整度而非同行评审；输入质量键仅列入 `input_quality_keys` 提示，不冒充评审结论。契约在状态回显与 appraisal 后重算，支持嵌套包装、`result.json`/schema `properties`、字符串列表/逗号分隔、字段说明字典等形态并忽略 `version`/`notes` 等元数据；除 case 内契约定外还会读取同目录 `output_contract.json`/`contract.json`/`requirements.json` 等伴生契约文件并记入 `companion_contract_files`。别名：`ranked_literature`→candidates、`references`→reference_graph、`quality_appraisals` 原生对象（不覆盖，记 `already_present`）、`evidence_records`→evidence、`tracking`→workflows/iterations/import_state/reference_graph 的组合回显（含 `workflow_executed=false` 与 `import_scope`）；`workflows`/`iterations`/`import_state` 已存在则记入 `already_present`。可追溯性：`sources[]` 含 input_paths/meta（query/request/reported_total/import）/fields_seen/fields_missing_core/merged_contribution；`queries[]` 含 origin/filters/page/iteration/returned_count 及可选的 `source_file`；`coverage` 含 field_fill（present/missing/unknown/invalid/total）、expected/missing_databases、single_source_by_source、import_scope；`method` 含 version(1.3.0)/identity_fields/dedupe_policy（含 identifier_priority）/trace_chain/verifiability/state_files_consumed/docs；`reference_graph` 支持节点表/边表/邻接映射/单侧引用列表等保留形态，`links` 上限 60。体积控制：abstract≤600 字符、title≤300、冲突值≤160（超出附 ` [truncated]` 与 `content_truncated` 标记）；queries≤60、仲裁队列≤24、跳过明细≤5、reference_graph.links≤60；超 120000 字节时按固定顺序收缩（`trim_long_text`→`slim_details`→`drop_tail_records`→必要时 `minimal_sections`，终态阶段优先压缩 quality_appraisals 明细与契约大别名副本），多次收缩合并 omitted 计数与步骤并去重说明，summary 总量保持真实。`verify` 核对对账/ID/名次/成员/溯源，并检查 `quality_checks`（结构、all_passed、与保存结果重算一致）、`quality_appraisals`（结构、total/appraised 上限 60、标签计数与逐条 id/score/label，允许 `records_compacted` 空表）、`workflows`（executed=false）、`iterations`、`import_state.scope`，全量模式重算摘要/记录/状态/契约；demo 全量 47 项、`--skip-recompute` 35 项检查。详见 `references/databases.md`、`references/field-mapping.md`、`references/rules.md`、`references/contract.md`。限制：仅处理已有离线记录，不联网补检；相关性与模糊匹配为启发式；冲突按优先级裁决；引用图、质量 appraisal 与截止状态只按输入证据保留或离线计算；覆盖仅为所提供导出/组织者本地增量快照。
